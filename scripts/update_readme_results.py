"""Regenerate the results block of README.md from ml/results/latest.json (and retrain_latest.json / adaption_run.json).

    python scripts/update_readme_results.py

Nothing in the block is typed by hand: every number is read from the files the ML scripts wrote.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
README = ROOT / "README.md"
START, END = "<!-- results:start -->", "<!-- results:end -->"


def pct(v):
    return "n/a" if v is None else f"{v * 100:.1f}%"


def read(name):
    path = ROOT / "ml" / "results" / name
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def block() -> str:
    ev = read("latest.json")
    if not ev:
        return "_No evaluation results yet. Run `python ml/evaluate.py` (see \"ML pipeline\")._"
    ds = ev["dataset"]
    lines = [f"Evaluated {ev['generated_at'][:10]} on **{ds['test_size']} held-out request turns** from {ds['test_conversations']} "
             f"**synthetic** test conversations (half use phrasing never seen in training). {ev.get('path', '')}.", "",
             "| Model | Intent accuracy | Macro-F1 | Handoff precision | Handoff recall | Latency / classification | Cost per 1k |", "|---|---|---|---|---|---|---|"]
    for name, m in ev["models"].items():
        cost = m.get("cost_per_1k_usd")
        cost_text = "n/a (price not configured)" if cost is None else "$0 (runs locally)" if cost == 0 else f"${cost:.3f}"
        lat = m.get("avg_latency_ms")
        lines.append(f"| {name} | {pct(m['intent_accuracy'])} | {pct(m.get('intent_macro_f1'))} | {pct(m.get('handoff_precision'))} | "
                     f"{pct(m.get('handoff_recall'))} | {'n/a' if lat is None else f'{lat:.0f} ms'} | {cost_text} |")
    unseen = ev.get("subsets", {}).get("unseen_phrasing")
    if unseen:
        lines += ["", "Intent accuracy on **phrasing never seen in training** (n=" + str(next(iter(unseen.values())).get("n")) + "): " +
                  "; ".join(f"{k}: {pct(v.get('intent_accuracy'))}" for k, v in unseen.items()) + "."]
    ad = read("adaption_run.json")
    if ad:
        c = ad["checks"]
        lines += ["", f"Adaption dataset optimization: {c['rows_returned']} of {c['rows_original']} rows returned "
                  f"({c['unique_pairs_kept']} of {c['unique_pairs_original']} unique utterance/label pairs kept); "
                  f"{c['completion_carries_label']} of {c['rows_returned']} rewritten completions carried a usable label, so only the row selection was used."]
    rt = read("retrain_latest.json")
    if rt:
        lines += ["", f"Last continuous-learning run: {rt['corrections_used']} correction(s), fixed {rt['fixed']}, broke {rt['broken']}, test intent accuracy "
                  f"{pct(rt['test_intent_accuracy']['old'])} -> {pct(rt['test_intent_accuracy']['new'])}, promoted: {rt['promoted']}."]
    if ev.get("note"):
        lines += ["", f"Note: {ev['note']}"]
    return "\n".join(lines)


if __name__ == "__main__":
    text = README.read_text(encoding="utf-8")
    if START not in text:
        sys.exit("README.md has no results markers")
    new = re.sub(re.escape(START) + r".*?" + re.escape(END), START + "\n" + block() + "\n" + END, text, flags=re.S)
    README.write_text(new, encoding="utf-8")
    print("README results block updated")
