"""Train the small adapted model (LoRA on MuRIL + intent/handoff heads) on SYNTHETIC call utterances.

    python ml/train_lora.py --data original                 train on ml/data/train.jsonl -> ml/models/adapted (the model served by CLASSIFIER=adapted)
    python ml/train_lora.py --data adaption --out ml/models/adaption   train on the rows Adaption kept (ml/data/adapted_train.jsonl)
    python ml/train_lora.py --data dedupe --out ml/models/dedupe       control: same data with exact duplicates removed
    python ml/train_lora.py --data original --extra ml/data/corrections.jsonl --out ml/models/adapted   (used by retrain.py)

The training path is recorded in <out>/config.json ("source") and flows into ml/results/*.json, so the dashboard and
README always say which data produced a model. Test data is never read here. Model selection uses the val split only.
"""
import argparse
import json
import random
import sys
import time
from pathlib import Path

import numpy as np
import torch
from torch import nn

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ml.model import BASE_MODEL, INTENTS, MAX_LEN, MODELS_DIR, build_model  # noqa: E402

DATA = Path(__file__).resolve().parent / "data"


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def encode(tokenizer, rows: list[dict], device):
    enc = tokenizer([r["text"] for r in rows], padding=True, truncation=True, max_length=MAX_LEN, return_tensors="pt")
    y_intent = torch.tensor([INTENTS.index(r["intent"]) for r in rows])
    y_handoff = torch.tensor([float(r["should_handoff"]) for r in rows])
    return {k: v.to(device) for k, v in enc.items()}, y_intent.to(device), y_handoff.to(device)


@torch.no_grad()
def evaluate(model, tokenizer, rows, device) -> dict:
    model.eval()
    correct = hand_ok = 0
    for i in range(0, len(rows), 64):
        batch = rows[i:i + 64]
        enc, yi, yh = encode(tokenizer, batch, device)
        li, lh = model(**enc)
        correct += (li.argmax(-1) == yi).sum().item()
        hand_ok += ((lh > 0).float() == yh).sum().item()
    return {"intent_accuracy": correct / len(rows), "handoff_accuracy": hand_ok / len(rows)}


def train(rows: list[dict], val: list[dict], out: Path, epochs: int, seed: int, source: str, lr: float = 5e-4, batch: int = 16,
          init_from: Path | None = None) -> dict:
    random.seed(seed); np.random.seed(seed); torch.manual_seed(seed)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model, tokenizer = build_model(lora=True) if init_from is None else build_model(adapter_dir=init_from, trainable=True)
    if init_from is not None:  # warm start: continue from the served model's adapter and heads
        model.load_state_dict(torch.load(init_from / "heads.pt", map_location="cpu"), strict=False)
    model.to(device)
    maj = max(set(r["intent"] for r in val), key=[r["intent"] for r in val].count)
    print(f"majority-class baseline on val: intent {sum(r['intent'] == maj for r in val) / len(val):.3f} (always '{maj}'), handoff {1 - sum(r['should_handoff'] for r in val) / len(val):.3f}")
    # Freshly initialised heads need a much larger step than the LoRA weights to leave the majority-class plateau.
    head_params = [p for n, p in model.named_parameters() if p.requires_grad and not n.startswith("encoder.")]
    lora_params = [p for n, p in model.named_parameters() if p.requires_grad and n.startswith("encoder.")]
    opt = torch.optim.AdamW([{"params": lora_params, "lr": lr}, {"params": head_params, "lr": lr * 5}], weight_decay=0.01)
    steps = epochs * ((len(rows) + batch - 1) // batch)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=[lr, lr * 5], total_steps=steps, pct_start=0.15)
    scaler = torch.amp.GradScaler(enabled=device.type == "cuda")
    counts = np.array([max(1, sum(r['intent'] == i for r in rows)) for i in INTENTS], dtype=float)
    weights = torch.tensor((counts.sum() / (len(INTENTS) * counts)) ** 0.5, dtype=torch.float32, device=device)  # soften imbalance
    ce, bce = nn.CrossEntropyLoss(weight=weights), nn.BCEWithLogitsLoss(pos_weight=torch.tensor(2.0, device=device))
    best, best_state, started = -1.0, None, time.time()
    for epoch in range(epochs):
        model.train()
        random.shuffle(rows)
        total = 0.0
        for i in range(0, len(rows), batch):
            enc, yi, yh = encode(tokenizer, rows[i:i + batch], device)
            with torch.autocast(device_type=device.type, dtype=torch.float16, enabled=device.type == "cuda"):
                li, lh = model(**enc)
                loss = ce(li.float(), yi) + bce(lh.float(), yh)
            opt.zero_grad()
            scaler.scale(loss).backward()
            scaler.step(opt); scaler.update(); sched.step()
            total += loss.item() * len(enc["input_ids"])
        m = evaluate(model, tokenizer, val, device)
        score = m["intent_accuracy"] + m["handoff_accuracy"]
        print(f"epoch {epoch + 1}/{epochs} loss {total / len(rows):.3f} val intent {m['intent_accuracy']:.3f} handoff {m['handoff_accuracy']:.3f}")
        if score > best:
            best = score
            best_state = {"adapter": {k: v.detach().cpu().clone() for k, v in model.encoder.state_dict().items()},
                          "heads": {k: v.detach().cpu().clone() for k, v in model.state_dict().items() if not k.startswith("encoder.")}, "metrics": m, "epoch": epoch + 1}
    # restore the best epoch (chosen on val only) and save
    model.encoder.load_state_dict(best_state["adapter"])
    model.load_state_dict({**model.state_dict(), **best_state["heads"]})
    out.mkdir(parents=True, exist_ok=True)
    model.encoder.save_pretrained(out)  # LoRA adapter only (small)
    torch.save({k: v for k, v in model.state_dict().items() if not k.startswith("encoder.")}, out / "heads.pt")
    config = {"base_model": BASE_MODEL, "method": "LoRA (r=16) + intent/handoff heads", "source": source, "train_rows": len(rows),
              "val_metrics": best_state["metrics"], "best_epoch": best_state["epoch"], "epochs": epochs, "seed": seed,
              "trained_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "train_seconds": round(time.time() - started),
              "device": device.type, "synthetic_data": True, "intents": INTENTS}
    (out / "config.json").write_text(json.dumps(config, indent=1), encoding="utf-8")
    return config


def request_focus(rows: list[dict], keep_answers: float, seed: int) -> list[dict]:
    """The adapted model only runs on the first utterance of a request (not on slot answers like a phone number), so
    train mostly on those turns and keep just a sample of answers so it still learns they are 'other'."""
    rng = random.Random(seed)
    return [r for r in rows if not r.get("awaiting_answer", False) or rng.random() < keep_answers]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", choices=["original", "adaption", "dedupe"], default="original")
    ap.add_argument("--extra", type=Path, help="extra training rows (jsonl), e.g. owner corrections")
    ap.add_argument("--out", type=Path, default=MODELS_DIR / "adapted")
    ap.add_argument("--epochs", type=int, default=25)
    ap.add_argument("--init-from", type=Path, help="warm start from an existing model dir (continuous learning)")
    ap.add_argument("--lr", type=float, default=5e-4)
    ap.add_argument("--repeat-extra", type=int, default=1, help="repeat the --extra rows this many times (corrections are rare, so oversample them)")
    ap.add_argument("--keep-answers", type=float, default=0.2, help="share of slot-answer turns kept in training")
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()
    train_rows = read_jsonl(DATA / ("adapted_train.jsonl" if args.data == "adaption" else "train.jsonl"))
    source = {"original": "synthetic data", "adaption": "synthetic data curated by Adaption (row selection only)",
              "dedupe": "synthetic data, exact duplicates removed"}[args.data]
    if args.data == "dedupe":  # control: is Adaption's selection better than just removing identical rows?
        seen, unique = set(), []
        for r in train_rows:
            key = (r["text"], r["intent"], bool(r["should_handoff"]))
            if key not in seen:
                seen.add(key)
                unique.append(r)
        train_rows = unique
    if args.extra and args.extra.exists():
        extra = read_jsonl(args.extra)
        train_rows += extra * args.repeat_extra
        source += f" + {len(extra)} owner corrections" + (" (warm start)" if args.init_from else "")
    train_rows = request_focus(train_rows, args.keep_answers, args.seed)
    val_rows = [r for r in read_jsonl(DATA / "val.jsonl") if not r["awaiting_answer"]]
    print(f"training on {len(train_rows)} rows ({source}); validating on {len(val_rows)} val request turns only")
    config = train(train_rows, val_rows, args.out, args.epochs, args.seed, source, lr=args.lr, init_from=args.init_from)
    print(json.dumps(config, indent=1))


if __name__ == "__main__":
    main()
