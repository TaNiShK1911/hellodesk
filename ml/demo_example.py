"""Show, for the demo, examples the previous model got wrong and the retrained model gets right.

    python ml/demo_example.py

Reads ml/results/retrain_latest.json (written by ml/retrain.py). Run a retrain first (dashboard: Insights -> Retrain).
Caveat printed with the output: the corrected phrases are part of the retraining data, so "fixed" proves the loop works;
whether the model generalised is shown by the held-out test accuracy in the same file.
"""
import json
import sys
from pathlib import Path

path = Path(__file__).resolve().parent / "results" / "retrain_latest.json"
if not path.exists():
    sys.exit("No retrain has run yet. Make a call, mark a wrong intent in its transcript, then press Retrain on the Insights page.")
d = json.loads(path.read_text(encoding="utf-8"))
fixed = [e for e in d["examples"] if e["fixed"]]
print(f"Retrain finished {d['finished_at']}: promoted={d['promoted']}, corrections used={d['corrections_used']}, took {d['seconds']}s")
print(f"Held-out test intent accuracy: {d['test_intent_accuracy']['old']:.1%} -> {d['test_intent_accuracy']['new']:.1%} (must not drop more than {d['max_allowed_test_regression']:.0%})")
if not fixed:
    print("No corrected example flipped from wrong to right in this run.")
for e in fixed[:3]:
    print(f'\n  "{e["text"]}"\n     old model: {e["old"]}   ->   retrained model: {e["new"]}   (owner said: {e["correct"]})')
if d["broken"]:
    print(f"\nWarning: {d['broken']} previously-correct corrected example(s) broke.")
print("\n" + d["note"])
