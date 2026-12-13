"""Adaption (adaptionlabs.ai) dataset optimization for the intent / handoff classifier.

Uses the official `adaption` SDK (docs.adaptionlabs.ai). Steps, each safe to re-run:

  python ml/train_adaption.py                 upload ONLY the synthetic TRAIN split + request a credit ESTIMATE (spends nothing)
  python ml/train_adaption.py --run           actually run the adaptation (spends the estimated credits), wait, download,
                                              then check every rewritten row against the original label
  python ml/train_adaption.py --dataset-id X  reuse an already-uploaded dataset instead of uploading again
  python ml/train_adaption.py --resume --dataset-id X   a run was already started: only wait for it and download (spends nothing more)

What Adaption does here: `datasets.adapt` improves the prompt/completion pairs already in the dataset without changing
the row count. We then train our own small model (ml/train_lora.py) on the optimized data and on the original data,
and ml/evaluate.py compares them on the held-out test set, which is never uploaded.

NOT used: Adaption AutoScientist (model training). Its docs recommend >= 20,000 domain rows (we have ~1,600) and do not say
how to serve a downloaded checkpoint. The "custom model" is our own LoRA fine-tune. See README / TODO_VERIFY.md.
The data is SYNTHETIC (ml/generate_synthetic.py); the optimized copy is still synthetic.
"""
import argparse
import csv
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.config import get_settings  # noqa: E402

DATA = Path(__file__).resolve().parent / "data"
RESULTS = Path(__file__).resolve().parent / "results"
LABEL_KEYS = ("intent", "should_handoff")


def label_json(row: dict) -> str:
    return json.dumps({"intent": row["intent"], "should_handoff": bool(row["should_handoff"])}, ensure_ascii=False)


def build_upload_csv(split: str = "train") -> Path:
    """Only the training split is ever sent to Adaption. Never val or test."""
    rows = [json.loads(line) for line in (DATA / f"{split}.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    path = DATA / f"adaption_{split}.csv"
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["row_id", "utterance", "label", "language"])
        for i, r in enumerate(rows):
            w.writerow([f"{split}-{i}", r["text"], label_json(r), r["language"]])
    return path


def parse_label(text: str) -> dict | None:
    """Pull our {"intent":..., "should_handoff":...} JSON out of a (possibly rewritten) completion."""
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        obj = json.loads(text[start:end + 1])
    except ValueError:
        return None
    return obj if isinstance(obj, dict) and all(k in obj for k in LABEL_KEYS) else None


def check_adapted(adapted_rows: list[dict], original: list[dict]) -> tuple[list[dict], dict]:
    """Validate what Adaption returned and build the training rows from it.

    Observed (see TODO_VERIFY.md): Adaption treats the data as an instruction dataset. It returns `enhanced_completion`
    (free-text assistant replies) and `enhanced_prompt` (empty here), keeps our `label` column untouched and may return
    fewer rows. A rewritten completion is only usable if it still carries our label JSON; otherwise we train on OUR
    utterance and OUR label for the rows Adaption kept (its row selection is the only thing used), and say so.
    Rows whose label column no longer matches the original are dropped.
    """
    by_id = {f"train-{i}": r for i, r in enumerate(original)}
    kept, stats = [], {"rows_returned": len(adapted_rows), "rows_original": len(original), "kept": 0, "unknown_row": 0, "label_changed": 0,
                       "completion_carries_label": 0, "completion_not_a_label": 0, "prompt_rewritten": 0}
    for row in adapted_rows:
        src = by_id.get(str(row.get("row_id")))
        if src is None:
            stats["unknown_row"] += 1
            continue
        given = parse_label(str(row.get("label", ""))) or {}
        if given.get("intent") != src["intent"] or bool(given.get("should_handoff")) != bool(src["should_handoff"]):
            stats["label_changed"] += 1
            continue
        from_completion = parse_label(str(row.get("completion", "")))
        if from_completion and from_completion.get("intent") == src["intent"] and bool(from_completion.get("should_handoff")) == bool(src["should_handoff"]):
            stats["completion_carries_label"] += 1
        else:
            stats["completion_not_a_label"] += 1
        text = str(row.get("prompt") or "").strip()
        if text and text.lower() not in ("none", "null") and text != src["text"].strip():
            stats["prompt_rewritten"] += 1
        else:
            text = src["text"]
        kept.append({**src, "text": text, "source": "adaption"})
        stats["kept"] += 1
    pairs = {(r["text"], r["intent"], bool(r["should_handoff"])) for r in original}
    stats["unique_pairs_original"] = len(pairs)
    stats["unique_pairs_kept"] = len({(by_id[str(r["row_id"])]["text"], by_id[str(r["row_id"])]["intent"], bool(by_id[str(r["row_id"])]["should_handoff"]))
                                      for r in adapted_rows if str(r.get("row_id")) in by_id})
    return kept, stats


def process_download(original: list[dict], dataset_id: str, credits) -> dict:
    """Turn ml/data/adaption_download.jsonl into ml/data/adapted_train.jsonl + ml/results/adaption_run.json (no API calls)."""
    raw = [json.loads(line) for line in (DATA / "adaption_download.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    if not raw:
        sys.exit("The Adaption download is empty.")
    sample = raw[0]
    # The export names the rewritten fields enhanced_prompt / enhanced_completion; our original columns come back as utterance / label.
    ik = next((k for k in sample if "row_id" in k), None)
    pk = "enhanced_prompt" if "enhanced_prompt" in sample else next((k for k in ("prompt", "instruction") if k in sample), None)
    ck = "enhanced_completion" if "enhanced_completion" in sample else next((k for k in ("completion", "response", "output") if k in sample), None)
    if not (ik and ck and "label" in sample):
        sys.exit(f"Unexpected Adaption export columns {sorted(sample)}; inspect {DATA / 'adaption_download.jsonl'}.")
    adapted = [{"row_id": r[ik], "prompt": r.get(pk) if pk else None, "completion": r[ck], "label": r["label"]} for r in raw]
    kept, stats = check_adapted(adapted, original)
    lines = [json.dumps(r, ensure_ascii=False) for r in kept]
    (DATA / "adapted_train.jsonl").write_text(chr(10).join(lines) + chr(10), encoding="utf-8")
    report = {"dataset_id": dataset_id, "credits_estimate": credits, "export_columns": sorted(sample), "checks": stats,
              "note": ("Adaption's rewritten completions are free-text assistant replies, not our label format, so they were NOT used. "
                       "Training uses our own utterance and label for the rows Adaption kept (its row selection only).")}
    (RESULTS / "adaption_run.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    return report


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", action="store_true", help="really run the adaptation (spends credits)")
    ap.add_argument("--dataset-id", help="reuse an uploaded dataset")
    ap.add_argument("--resume", action="store_true", help="do NOT start a run; wait for the one already running and download it")
    ap.add_argument("--timeout", type=int, default=1800)
    ap.add_argument("--process-only", action="store_true", help="no API calls: re-process the already downloaded ml/data/adaption_download.jsonl")
    args = ap.parse_args()

    if args.process_only:
        original = [json.loads(line) for line in (DATA / "train.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
        est = json.loads((RESULTS / "adaption_estimate.json").read_text(encoding="utf-8"))
        print(json.dumps(process_download(original, est["dataset_id"], est["estimated_credits_consumed"]), indent=1))
        return
    key = get_settings().adaption_api_key
    if not key:
        sys.exit("ADAPTION_API_KEY is not set (put it in .env).")
    from adaption import Adaption

    client = Adaption(api_key=key)
    RESULTS.mkdir(exist_ok=True)
    original = [json.loads(line) for line in (DATA / "train.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]

    dataset_id = args.dataset_id
    if not dataset_id:
        path = build_upload_csv()
        print(f"Uploading {path.name} ({len(original)} synthetic TRAIN rows; val/test are never uploaded)")
        dataset_id = client.datasets.upload_file(path, name="hellodesk-intent-train-synthetic").dataset_id
        print("dataset_id:", dataset_id)
    for _ in range(60):  # ingestion is asynchronous
        status = client.datasets.get_status(dataset_id)
        if getattr(status, "row_count", None):
            break
        time.sleep(2)
    print("ingested rows:", getattr(status, "row_count", "?"), "| status:", getattr(status, "status", "?"))

    column_mapping = {"prompt": "utterance", "completion": "label", "context": ["language"]}
    if args.resume:  # a run is already in flight: asking for another estimate would conflict ("already launching")
        quote = json.loads((RESULTS / "adaption_estimate.json").read_text(encoding="utf-8"))
        estimate = None
    else:
        estimate = client.datasets.adapt(dataset_id, column_mapping=column_mapping, estimate=True)
    if estimate is not None:
        quote = {"dataset_id": dataset_id, "estimated_credits_consumed": getattr(estimate, "estimated_credits_consumed", None),
                 "raw": json.loads(estimate.model_dump_json()) if hasattr(estimate, "model_dump_json") else str(estimate)}
        (RESULTS / "adaption_estimate.json").write_text(json.dumps(quote, indent=1, ensure_ascii=False), encoding="utf-8")
    print("estimated credits:", quote["estimated_credits_consumed"])
    if not (args.run or args.resume):
        print("Estimate only. Nothing was spent. Re-run with --run --dataset-id", dataset_id, "to run the adaptation.")
        return

    if args.resume:
        print("resuming: not starting a new run (no additional credits)")
    else:
        run = client.datasets.adapt(dataset_id, column_mapping=column_mapping)
        print("adaptation run started:", getattr(run, "run_id", run))
    final = client.datasets.wait_for_completion(dataset_id, timeout=args.timeout)
    print("finished:", getattr(final, "status", final))
    out = DATA / "adaption_download.jsonl"
    client.datasets.download(dataset_id, file_format="jsonl").write_to_file(out)
    print(json.dumps(process_download(original, dataset_id, quote["estimated_credits_consumed"]), indent=1))


if __name__ == "__main__":
    main()
