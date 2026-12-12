"""Continuous learning loop: owner corrections -> retrain -> re-evaluate -> promote only if it does not regress.

    python ml/retrain.py            # run the loop once (also what the dashboard's Retrain button starts)

1. Collect corrections the owner made in the dashboard (table `corrections`, not yet used in training) and merge them
   with earlier ones into ml/data/corrections.jsonl (one row per corrected caller turn).
2. Train a candidate model on (original training data + ALL corrections) into ml/models/_candidate.
3. Evaluate old and candidate on the held-out synthetic test set (request turns) and on the corrected examples.
4. Promote the candidate to ml/models/adapted ONLY if its test intent accuracy is not more than 2 points below the old
   model's (so fixing the owner's cases cannot quietly break everything else). Otherwise keep the old model and say so.
5. Mark the corrections as used, write ml/results/retrain_<ts>.json and refresh ml/results/latest.json.

Progress for the dashboard is written to ml/results/retrain_status.json.
"""
import json
import shutil
import subprocess
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import select  # noqa: E402

from backend.db.models import CallTurn, Correction  # noqa: E402
from backend.db.session import session_scope  # noqa: E402
from ml.model import MODELS_DIR  # noqa: E402

ML = Path(__file__).resolve().parent
DATA, RESULTS = ML / "data", ML / "results"
STATUS = RESULTS / "retrain_status.json"
MAX_REGRESSION = 0.02


def status(state: str, message: str, **extra) -> None:
    RESULTS.mkdir(exist_ok=True)
    STATUS.write_text(json.dumps({"state": state, "message": message, "updated_at": datetime.utcnow().isoformat() + "Z", **extra}), encoding="utf-8")
    print(f"[{state}] {message}", flush=True)


def collect_corrections() -> tuple[list[dict], list[int]]:
    """Pending corrections merged into the cumulative file. Returns (all correction rows, ids of newly used corrections)."""
    path = DATA / "corrections.jsonl"
    known = {r["turn_id"]: r for r in (json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip())} if path.exists() else {}
    used: list[int] = []
    with session_scope() as s:
        pending = s.execute(select(Correction, CallTurn).join(CallTurn, CallTurn.id == Correction.call_turn_id)
                            .where(Correction.used_in_training_at.is_(None)).order_by(Correction.id)).all()
        for corr, turn in pending:
            row = known.get(turn.id) or {"turn_id": turn.id, "text": turn.text, "language": turn.language or "en",
                                         "intent": turn.predicted_intent or "other", "should_handoff": bool(turn.predicted_handoff),
                                         "old_prediction": turn.predicted_intent, "noisy": False, "pool": "owner_correction",
                                         "awaiting_answer": False, "synthetic": False, "source": "owner_correction"}
            if corr.kind == "intent":
                row["intent"] = corr.corrected_intent
                row.setdefault("handoff_explicit", False)
                if not row.get("handoff_explicit"):
                    row["should_handoff"] = corr.corrected_intent == "handoff"
            else:
                row["should_handoff"], row["handoff_explicit"] = bool(corr.should_handoff), True
            known[turn.id] = row
            used.append(corr.id)
    DATA.mkdir(exist_ok=True)
    path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in known.values()) + ("\n" if known else ""), encoding="utf-8")
    return list(known.values()), used


def mark_used(ids: list[int]) -> None:
    with session_scope() as s:
        for corr in s.scalars(select(Correction).where(Correction.id.in_(ids))):
            corr.used_in_training_at = datetime.utcnow()


def main() -> int:
    started = time.time()
    try:
        status("running", "Collecting corrections")
        corrections, used_ids = collect_corrections()
        if not used_ids and not (RESULTS / "latest.json").exists():
            status("failed", "Nothing to do: no new corrections and no baseline evaluation yet.")
            return 1
        if not used_ids:
            status("finished", "No new corrections since the last retrain. Nothing to do.", changed=False)
            return 0
        from ml import evaluate as ev
        from ml.predict import Predictor, reload

        served = MODELS_DIR / "adapted"
        data_kind = "adaption" if served.exists() and "Adaption" in json.loads((served / "config.json").read_text())["source"] else "original"
        candidate = MODELS_DIR / "_candidate"
        shutil.rmtree(candidate, ignore_errors=True)
        status("running", f"Fine-tuning the current model on {len(corrections)} corrected examples plus a replay of the original data")
        # Warm start from the served model: the original rows act as a replay buffer, corrections are oversampled.
        cmd = [sys.executable, str(ML / "train_lora.py"), "--data", data_kind, "--extra", str(DATA / "corrections.jsonl"), "--out", str(candidate),
               "--init-from", str(served), "--epochs", "6", "--lr", "1e-4", "--repeat-extra", "6"]
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if proc.returncode != 0:
            raise RuntimeError("training failed: " + proc.stderr[-400:])

        status("running", "Evaluating old and new model on the held-out test set")
        rows = ev.read_jsonl(DATA / "test.jsonl")
        req = [r for r in rows if not r["awaiting_answer"]]
        results = {}
        for name, d in (("old", served), ("new", candidate)):
            if not (d / "config.json").exists():
                results[name] = None
                continue
            preds, lat, _ = ev.run_adapted(req, d)
            results[name] = ev.metrics(req, preds, lat)
        old_m, new_m = results["old"], results["new"]

        # Per corrected example: what each model predicts now.
        texts = [c["text"] for c in corrections]
        old_p = Predictor(served).predict_batch(texts) if (served / "config.json").exists() else [("n/a", 0, False)] * len(texts)
        new_p = Predictor(candidate).predict_batch(texts)
        examples = [{"text": c["text"], "correct": c["intent"], "old": o[0], "new": n[0], "fixed": o[0] != c["intent"] and n[0] == c["intent"],
                     "broken": o[0] == c["intent"] and n[0] != c["intent"]} for c, o, n in zip(corrections, old_p, new_p)]
        regress = (old_m["intent_accuracy"] - new_m["intent_accuracy"]) if old_m else 0.0
        promote = regress <= MAX_REGRESSION
        if promote:
            if served.exists():
                shutil.rmtree(MODELS_DIR / "_previous", ignore_errors=True)
                shutil.move(str(served), str(MODELS_DIR / "_previous"))
            shutil.move(str(candidate), str(served))
            mark_used(used_ids)
            reload()
        summary = {"finished_at": datetime.utcnow().isoformat() + "Z", "corrections_used": len(used_ids), "corrections_total": len(corrections),
                   "promoted": promote, "max_allowed_test_regression": MAX_REGRESSION,
                   "test_intent_accuracy": {"old": old_m and old_m["intent_accuracy"], "new": new_m["intent_accuracy"]},
                   "test_handoff_recall": {"old": old_m and old_m["handoff_recall"], "new": new_m["handoff_recall"]},
                   "examples": examples, "fixed": sum(e["fixed"] for e in examples), "broken": sum(e["broken"] for e in examples),
                   "seconds": round(time.time() - started),
                   "note": "Corrected examples are in the training set, so 'fixed' shows the loop works, not generalisation. Test-set numbers are the generalisation check."}
        (RESULTS / f"retrain_{datetime.utcnow():%Y%m%dT%H%M%S}.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False), encoding="utf-8")
        (RESULTS / "retrain_latest.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False), encoding="utf-8")
        if promote:
            status("running", "Refreshing the evaluation results")
            subprocess.run([sys.executable, str(ML / "evaluate.py"), "--tag", f"after-retrain ({len(used_ids)} corrections)"], capture_output=True)
            status("finished", f"Retrained and promoted. Fixed {summary['fixed']} of your corrected examples; test accuracy "
                   f"{summary['test_intent_accuracy']['old']:.1%} -> {summary['test_intent_accuracy']['new']:.1%}.", changed=True, summary="retrain_latest.json")
        else:
            shutil.rmtree(candidate, ignore_errors=True)
            status("finished", f"Not promoted: test accuracy would drop {regress:.1%} (limit {MAX_REGRESSION:.0%}). Kept the current model; your corrections are kept for the next run.",
                   changed=False, summary="retrain_latest.json")
        return 0
    except Exception as exc:
        traceback.print_exc()
        status("failed", f"Retraining failed: {type(exc).__name__}: {str(exc)[:200]}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
