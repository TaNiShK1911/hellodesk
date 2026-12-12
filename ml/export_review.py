"""Export a seeded sample of synthetic conversations to CSV so a human can check the labels by hand.

    python ml/export_review.py [N]      # default 40 turns -> ml/data/review_sample.csv
Fill in the `reviewer_ok` column (y/n) and `reviewer_note`; labels are correct by construction, but this verifies it.
"""
import csv
import json
import random
import sys
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"
n = int(sys.argv[1]) if len(sys.argv) > 1 else 40
rows = [json.loads(line) for line in (DATA / "train.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
sample = random.Random(1).sample([r for r in rows if not r["awaiting_answer"]], n)
with (DATA / "review_sample.csv").open("w", encoding="utf-8-sig", newline="") as f:  # utf-8-sig so Excel shows Devanagari
    w = csv.writer(f)
    w.writerow(["conversation_id", "turn", "language", "text", "intent", "should_handoff", "noisy", "synthetic", "reviewer_ok", "reviewer_note"])
    for r in sample:
        w.writerow([r["conversation_id"], r["turn"], r["language"], r["text"], r["intent"], r["should_handoff"], r["noisy"], True, "", ""])
print(f"wrote {n} rows to {DATA / 'review_sample.csv'}")
