"""Evaluate classifiers on the HELD-OUT synthetic test set and write ml/results/<timestamp>.json + latest.json.

Compared (each is the real production code path, nothing is mocked):
  Rules baseline        the deterministic rule-based understanding used in mock mode
  Generic LLM           the production generic classifier: Gemini with the agent's understanding prompt (needs LLM_API_KEY)
  Adapted (...)         each trained LoRA variant found in ml/models/ ("adapted" is the one served by CLASSIFIER=adapted)

Headline numbers are over REQUEST turns (turns where the classifier runs at idle; slot answers like a phone number are
excluded). Also reported: only unseen phrasings, only noisy turns, all turns. Numbers are reported as measured,
including when the adapted model loses. The data is SYNTHETIC and small: treat differences of a few points as noise.

    python ml/evaluate.py                 # all models (generic is cached per test set + model; --refresh-generic to re-run)
    python ml/evaluate.py --skip-generic
"""
import argparse
import asyncio
import hashlib
import json
import os
import sys
import time
from collections import Counter
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.agent import nlu  # noqa: E402
from backend.agent.llm import GeminiLLM, LLMError  # noqa: E402
from backend.config import get_settings  # noqa: E402
from ml.model import INTENTS, MODELS_DIR  # noqa: E402

DATA = Path(__file__).resolve().parent / "data"
RESULTS = Path(__file__).resolve().parent / "results"
THRESHOLD = 0.6  # the production handoff confidence threshold
TODAY = date(2026, 12, 14)


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def to_label(u: nlu.Understanding) -> tuple[str, bool]:
    """Map the agent's Understanding onto the dataset labels exactly as the dialog graph treats it."""
    handoff = u.wants_human or bool(u.out_of_scope) or u.frustrated or u.intent == "handoff" or u.confidence < THRESHOLD
    intent = "handoff" if (u.wants_human or u.out_of_scope or u.frustrated) else u.intent
    return intent, handoff


def metrics(rows: list[dict], preds: list, latencies: list[float]) -> dict:
    failed = sum(p is None for p in preds)  # API calls that failed after retries are excluded, never replaced by a guess
    keep = [i for i, p in enumerate(preds) if p is not None]
    rows, preds, latencies = [rows[i] for i in keep], [preds[i] for i in keep], [latencies[i] for i in keep]
    n = len(rows)
    if not n:
        return {"n": 0, "failed": failed}
    acc = sum(p[0] == r["intent"] for r, p in zip(rows, preds)) / n
    tp = sum(p[1] and r["should_handoff"] for r, p in zip(rows, preds))
    fp = sum(p[1] and not r["should_handoff"] for r, p in zip(rows, preds))
    fn = sum((not p[1]) and r["should_handoff"] for r, p in zip(rows, preds))
    f1s = []
    for intent in INTENTS:
        t = sum(p[0] == intent and r["intent"] == intent for r, p in zip(rows, preds))
        fp_i = sum(p[0] == intent and r["intent"] != intent for r, p in zip(rows, preds))
        fn_i = sum(p[0] != intent and r["intent"] == intent for r, p in zip(rows, preds))
        if t + fp_i + fn_i:
            f1s.append(2 * t / (2 * t + fp_i + fn_i))
    return {"n": n, "failed": failed, "intent_accuracy": acc, "intent_macro_f1": sum(f1s) / len(f1s) if f1s else None,
            "handoff_precision": tp / (tp + fp) if tp + fp else None, "handoff_recall": tp / (tp + fn) if tp + fn else None,
            "handoff_positives": tp + fn,
            "avg_latency_ms": sum(latencies) / len(latencies) if latencies else None}


def subsets(rows: list[dict]) -> dict[str, list[int]]:
    return {"requests": [i for i, r in enumerate(rows) if not r["awaiting_answer"]],
            "unseen_phrasing": [i for i, r in enumerate(rows) if r["pool"] == "unseen"],
            "noisy": [i for i, r in enumerate(rows) if r["noisy"] and not r["awaiting_answer"]],
            "all_turns": list(range(len(rows)))}


def run_rules(rows):
    out, lat = [], []
    for r in rows:
        t = time.perf_counter()
        out.append(to_label(nlu.understand(r["text"], TODAY, None)))
        lat.append((time.perf_counter() - t) * 1000)
    return out, lat, {}


async def run_generic(rows, llm: GeminiLLM, concurrency: int = 2):
    """Strict: a failed call is retried with backoff and, if it still fails, left as None (excluded from the metrics)."""
    sem, out, lat = asyncio.Semaphore(concurrency), [None] * len(rows), [0.0] * len(rows)

    async def one(i, r):
        async with sem:
            for attempt in range(1, 5):
                t = time.perf_counter()
                try:
                    u = await llm.understand(r["text"], today=TODAY, awaiting=None, language=r["language"])
                except LLMError:
                    await asyncio.sleep(2 * attempt)
                    continue
                lat[i] = (time.perf_counter() - t) * 1000
                out[i] = to_label(u)
                return

    await asyncio.gather(*(one(i, r) for i, r in enumerate(rows)))
    return out, lat, {"tokens_in": llm.tokens_in, "tokens_out": llm.tokens_out}


def run_adapted(rows, model_dir: Path):
    from ml.predict import Predictor
    p = Predictor(model_dir)
    p("warm up")
    out, lat = [], []
    for r in rows:
        t = time.perf_counter()
        intent, conf, handoff = p(r["text"])
        lat.append((time.perf_counter() - t) * 1000)
        out.append((intent, handoff or conf < THRESHOLD))
    return out, lat, {"config": p.config}


def label_for(model_dir: Path) -> str:
    cfg = json.loads((model_dir / "config.json").read_text(encoding="utf-8"))
    src = cfg.get("source", "")
    kind = "Adaption-curated data" if "Adaption" in src else "deduplicated data" if "duplicates" in src else "synthetic data"
    if "corrections" in src:
        kind += " + owner corrections"
    return f"Adapted ({kind})" if model_dir.name != "adapted" else f"Adapted: served ({kind})"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-generic", action="store_true")
    ap.add_argument("--refresh-generic", action="store_true")
    ap.add_argument("--tag", default="")
    args = ap.parse_args()
    rows = read_jsonl(DATA / "test.jsonl")
    idx = subsets(rows)
    test_hash = hashlib.sha256(json.dumps([r["text"] for r in rows], ensure_ascii=False).encode()).hexdigest()[:12]
    RESULTS.mkdir(exist_ok=True)
    runs: dict[str, tuple] = {"Rules baseline": run_rules(rows)}

    s = get_settings()
    generic_name = f"Generic LLM ({s.llm_model})" if s.llm_model else "Generic LLM"
    cache_path = RESULTS / "generic_cache.json"
    if not args.skip_generic:
        cached = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {}
        key = f"{test_hash}:{s.llm_model}"
        if key in cached and not args.refresh_generic:
            print("generic LLM: using cached predictions for this test set and model")
            c = cached[key]
            preds, lat, extra = [tuple(p) if p is not None else None for p in c["preds"]], c["lat"], c["extra"]
            missing = [i for i, p in enumerate(preds) if p is None]
            if missing and s.llm_api_key:  # earlier calls failed (rate limit): retry just those, one at a time
                print(f"generic LLM: retrying {len(missing)} calls that failed earlier")
                llm = GeminiLLM(s.llm_api_key, s.llm_model, strict=True)
                redo = asyncio.run(run_generic([rows[i] for i in missing], llm, concurrency=1))
                for j, i in enumerate(missing):
                    preds[i], lat[i] = redo[0][j], redo[1][j]
                extra = {"tokens_in": extra["tokens_in"] + redo[2]["tokens_in"], "tokens_out": extra["tokens_out"] + redo[2]["tokens_out"]}
                cached[key] = {"preds": preds, "lat": lat, "extra": extra}
                cache_path.write_text(json.dumps(cached), encoding="utf-8")
            runs[generic_name] = (preds, lat, extra)
        elif s.llm_provider == "gemini" and s.llm_api_key and s.llm_model:
            print(f"generic LLM: calling {s.llm_model} for {len(rows)} test turns")
            llm = GeminiLLM(s.llm_api_key, s.llm_model, strict=True)
            preds, lat, extra = asyncio.run(run_generic(rows, llm))
            runs[generic_name] = (preds, lat, extra)
            if sum(p is None for p in preds) > len(rows) // 4:
                sys.exit("More than 25% of generic LLM calls failed even after retries: not caching, not publishing. Check the API key / quota.")
            cached[key] = {"preds": preds, "lat": lat, "extra": extra}
            cache_path.write_text(json.dumps(cached), encoding="utf-8")
        else:
            print("generic LLM skipped: LLM_PROVIDER/LLM_API_KEY/LLM_MODEL not configured")
    for d in sorted(p for p in MODELS_DIR.glob("*") if (p / "config.json").is_file() and not p.name.startswith("_")):
        print("evaluating", d.name)
        runs[label_for(d)] = run_adapted(rows, d)

    in_price, out_price = os.environ.get("GENERIC_PRICE_IN_PER_1M"), os.environ.get("GENERIC_PRICE_OUT_PER_1M")
    models, by_subset, errors, notes = {}, {k: {} for k in idx if k != "requests"}, {}, []
    for name, (preds, lat, extra) in runs.items():
        sel = idx["requests"]
        m = metrics([rows[i] for i in sel], [preds[i] for i in sel], [lat[i] for i in sel])
        if "tokens_in" in extra:  # API model: cost per 1,000 classifications from measured tokens
            n = len(rows) - sum(p is None for p in preds)
            m["tokens_per_1k"] = round((extra["tokens_in"] + extra["tokens_out"]) / n * 1000)
            m["cost_per_1k_usd"] = round((extra["tokens_in"] * float(in_price) + extra["tokens_out"] * float(out_price)) / 1e6 / n * 1000, 4) if in_price and out_price else None
            if m["cost_per_1k_usd"] is None:
                notes.append("Generic LLM cost is n/a: set GENERIC_PRICE_IN_PER_1M and GENERIC_PRICE_OUT_PER_1M (USD per 1M tokens) to compute it; token counts are measured.")
        else:
            m["cost_per_1k_usd"] = 0.0  # runs locally: no API charge (hardware and electricity not counted)
        if "config" in extra:
            m["trained_on"] = extra["config"]["source"]
            m["train_rows"] = extra["config"]["train_rows"]
        models[name] = m
        for sub in by_subset:
            by_subset[sub][name] = metrics([rows[i] for i in idx[sub]], [preds[i] for i in idx[sub]], [lat[i] for i in idx[sub]])
        errors[name] = [{"text": rows[i]["text"], "truth": rows[i]["intent"], "predicted": preds[i][0], "truth_handoff": rows[i]["should_handoff"],
                         "predicted_handoff": preds[i][1]} for i in idx["requests"] if preds[i] is not None and (preds[i][0] != rows[i]["intent"] or preds[i][1] != rows[i]["should_handoff"])][:25]

    meta = json.loads((DATA / "metadata.json").read_text(encoding="utf-8"))
    served = MODELS_DIR / "adapted" / "config.json"
    previous = sorted(RESULTS.glob("2*.json"))
    result = {
        "generated_at": datetime.utcnow().isoformat() + "Z", "tag": args.tag, "generation": len(previous) + 1,
        "dataset": {"name": "hellodesk-synthetic-v1", "synthetic": True, "test_size": models[next(iter(models))]["n"],
                    "test_conversations": len({r["conversation_id"] for r in rows}),
                    "note": "SYNTHETIC test conversations generated from templates (not real calls). Headline numbers use request turns; half the test conversations use phrasing never seen in training."},
        "path": "Local LoRA fine-tune of google/muril-base-cased" + (f"; served model: {json.loads(served.read_text())['source']}" if served.exists() else ""),
        "models": models, "subsets": by_subset, "errors": errors, "intent_labels": INTENTS,
        "note": " ".join(dict.fromkeys(notes)) or None,
    }
    stamp = datetime.utcnow().strftime("%Y%m%dT%H%M%S")
    (RESULTS / f"{stamp}.json").write_text(json.dumps(result, indent=1, ensure_ascii=False), encoding="utf-8")
    (RESULTS / "latest.json").write_text(json.dumps(result, indent=1, ensure_ascii=False), encoding="utf-8")
    pct = lambda v: "n/a" if v is None else f"{v * 100:5.1f}%"  # noqa: E731
    print(f"\nrequest turns: {models[next(iter(models))]['n']}  | handoff positives: {models[next(iter(models))]['handoff_positives']}")
    print(f"{'model':58} {'intent acc':>10} {'macro-F1':>9} {'hand P':>8} {'hand R':>8} {'ms':>7} {'failed':>7}")
    for name, m in models.items():
        print(f"{name:58} {pct(m['intent_accuracy']):>10} {pct(m['intent_macro_f1']):>9} {pct(m['handoff_precision']):>8} {pct(m['handoff_recall']):>8} {m['avg_latency_ms'] or 0:7.1f} {m.get('failed', 0):>7}")
    for sub, per in by_subset.items():
        if sub != "all_turns":
            print(f"  [{sub}] " + " | ".join(f"{n.split(' (')[0]}: {pct(m.get('intent_accuracy'))} (n={m.get('n')})" for n, m in per.items()))


if __name__ == "__main__":
    main()
