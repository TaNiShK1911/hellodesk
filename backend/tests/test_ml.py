"""ML tooling tests. No torch, no network: generator guarantees, Adaption output validation, metrics, corrections."""
import json
import random

from backend.agent.nlu import Understanding
from backend.db.models import Call, CallTurn, Correction
from backend.db.session import session_scope
from ml import evaluate as ev
from ml import generate_synthetic as gen
from ml import retrain
from ml.train_adaption import check_adapted, label_json, parse_label


def rows_for(convs):
    return [t for c in convs for t in c["turns"]]


def test_generator_is_seeded_and_labels_are_valid():
    def make():
        rng = random.Random(gen.SEED)
        return gen.build(40, "core", rng, 0), gen.build(10, "unseen", rng, 1000)

    a, b = make(), make()
    assert a == b  # deterministic
    for t in rows_for(a[0]) + rows_for(a[1]):
        assert t["intent"] in ("book", "reschedule", "cancel", "faq", "handoff", "other")
        assert isinstance(t["should_handoff"], bool) and t["text"].strip()
        if t["intent"] == "handoff":
            assert t["should_handoff"]  # every handoff-intent turn is a handoff


def test_unseen_phrasing_pool_never_appears_in_training_pool():
    for intent, by_lang in gen.T.items():
        for lang, pools in by_lang.items():
            assert not set(pools["core"]) & set(pools["unseen"]), (intent, lang)


def test_written_dataset_split_and_no_test_leakage():
    train, val, test = (ev.read_jsonl(ev.DATA / f"{n}.jsonl") for n in ("train", "val", "test"))
    meta = json.loads((ev.DATA / "metadata.json").read_text(encoding="utf-8"))
    assert meta["synthetic"] is True and all(r["synthetic"] for r in train + val + test)
    assert [meta["stats"][s]["conversations"] for s in ("train", "val", "test")] == [400, 50, 50]
    assert {r["conversation_id"] for r in train}.isdisjoint({r["conversation_id"] for r in test})
    train_texts = {r["text"].lower() for r in train + val}
    unseen = [r for r in test if r["pool"] == "unseen"]
    assert len(unseen) >= 40 and not any(r["text"].lower() in train_texts for r in unseen)
    langs = {r["language"] for r in train}
    assert langs == {"en", "hi", "hg"}  # English, Hindi, Hinglish all present
    assert any(r["noisy"] for r in train) and any(r["awaiting_answer"] for r in train)


def test_adaption_output_is_validated_against_original_labels():
    original = [{"text": "I want to cancel", "intent": "cancel", "should_handoff": False},
                {"text": "hello", "intent": "other", "should_handoff": False},
                {"text": "talk to a human", "intent": "handoff", "should_handoff": True},
                {"text": "price?", "intent": "faq", "should_handoff": False}]
    ok = label_json(original[0])
    adapted = [
        {"row_id": "train-0", "prompt": "I would like to cancel my visit.", "completion": f"Sure: {ok}"},  # kept, prompt rewritten
        {"row_id": "train-1", "prompt": "hello", "completion": '{"intent": "book", "should_handoff": false}'},  # label changed
        {"row_id": "train-2", "prompt": "talk to a human", "completion": "I cannot decide."},  # unparseable
        {"row_id": "train-9", "prompt": "x", "completion": ok},  # unknown row
        {"row_id": "train-3", "prompt": "price?", "completion": label_json(original[3])},  # kept unchanged
    ]
    kept, stats = check_adapted(adapted, original)
    assert [k["intent"] for k in kept] == ["cancel", "faq"] and kept[0]["text"] == "I would like to cancel my visit."
    assert kept[0]["source"] == "adaption"
    assert stats == {"rows": 5, "kept": 2, "label_unparseable": 1, "label_changed": 1, "unknown_row": 1, "prompt_changed": 1}
    assert parse_label("nothing here") is None and parse_label('{"intent": "faq"}') is None


def test_label_mapping_matches_the_dialog_graph():
    assert ev.to_label(Understanding(intent="other", confidence=0.9, frustrated=True)) == ("handoff", True)
    assert ev.to_label(Understanding(intent="book", confidence=0.9)) == ("book", False)
    assert ev.to_label(Understanding(intent="book", confidence=0.5)) == ("book", True)  # below the 0.6 threshold
    assert ev.to_label(Understanding(intent="faq", confidence=0.8, out_of_scope="medical")) == ("handoff", True)


def test_metrics_math_and_failed_calls_are_excluded_not_guessed():
    rows = [{"intent": "book", "should_handoff": False}, {"intent": "cancel", "should_handoff": False},
            {"intent": "handoff", "should_handoff": True}, {"intent": "other", "should_handoff": True}, {"intent": "faq", "should_handoff": False}]
    preds = [("book", False), ("book", False), ("handoff", True), ("other", False), None]
    m = ev.metrics(rows, preds, [1.0, 2.0, 3.0, 4.0, 0.0])
    assert (m["n"], m["failed"]) == (4, 1)
    assert m["intent_accuracy"] == 0.75
    assert (m["handoff_precision"], m["handoff_recall"], m["handoff_positives"]) == (1.0, 0.5, 2)
    assert m["avg_latency_ms"] == 2.5
    assert ev.metrics(rows[:1], [None], [0.0]) == {"n": 0, "failed": 1}


def test_collect_corrections_merges_intent_and_handoff_and_is_cumulative(db, tmp_path, monkeypatch):
    monkeypatch.setattr(retrain, "DATA", tmp_path)
    with session_scope() as s:
        call = Call(business_id=db)
        s.add(call); s.flush()
        t1 = CallTurn(call_id=call.id, idx=0, role="caller", text="free up my slot", language="en", predicted_intent="book", predicted_handoff=False)
        t2 = CallTurn(call_id=call.id, idx=1, role="caller", text="this is slow", language="en", predicted_intent="other", predicted_handoff=False)
        s.add_all([t1, t2]); s.flush()
        s.add_all([Correction(call_turn_id=t1.id, kind="intent", corrected_intent="cancel"),
                   Correction(call_turn_id=t2.id, kind="handoff", should_handoff=True)])
    rows, used = retrain.collect_corrections()
    by_text = {r["text"]: r for r in rows}
    assert len(used) == 2
    assert (by_text["free up my slot"]["intent"], by_text["free up my slot"]["should_handoff"]) == ("cancel", False)
    assert (by_text["this is slow"]["intent"], by_text["this is slow"]["should_handoff"]) == ("other", True)  # intent kept, handoff corrected
    assert by_text["free up my slot"]["old_prediction"] == "book" and by_text["free up my slot"]["synthetic"] is False
    retrain.mark_used(used)
    again, used2 = retrain.collect_corrections()
    assert used2 == [] and len(again) == 2  # nothing new, but earlier corrections stay in the training file
