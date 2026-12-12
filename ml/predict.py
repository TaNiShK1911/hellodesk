"""Inference for the adapted model. backend/agent/classifier.py calls load_predictor() when CLASSIFIER=adapted."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ml.model import INTENTS, MAX_LEN, MODELS_DIR, build_model  # noqa: E402


class Predictor:
    """Callable: text -> (intent, confidence, should_handoff). Confidence is the intent softmax maximum."""

    def __init__(self, model_dir: Path):
        import torch

        self.torch = torch
        self.dir = model_dir
        self.config = json.loads((model_dir / "config.json").read_text(encoding="utf-8"))
        self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        self.model, self.tokenizer = build_model(adapter_dir=model_dir)
        self.model.load_state_dict(torch.load(model_dir / "heads.pt", map_location="cpu"), strict=False)
        self.model.to(self.device).eval()

    def predict_batch(self, texts: list[str]) -> list[tuple[str, float, bool]]:
        torch = self.torch
        enc = self.tokenizer(texts, padding=True, truncation=True, max_length=MAX_LEN, return_tensors="pt").to(self.device)
        with torch.no_grad():
            li, lh = self.model(**enc)
        probs, handoff = li.softmax(-1).cpu(), (lh > 0).cpu()
        return [(INTENTS[int(p.argmax())], float(p.max()), bool(h)) for p, h in zip(probs, handoff)]

    def __call__(self, text: str) -> tuple[str, float, bool]:
        return self.predict_batch([text])[0]


_cache: dict[Path, Predictor] = {}


def load_predictor(model_dir: Path | None = None) -> Predictor:
    """Raises FileNotFoundError if no trained model exists (the classifier then falls back to generic)."""
    model_dir = Path(model_dir or MODELS_DIR / "adapted")
    if not (model_dir / "config.json").is_file():
        raise FileNotFoundError(f"no trained model in {model_dir}")
    if model_dir not in _cache:
        _cache[model_dir] = Predictor(model_dir)
    return _cache[model_dir]


def reload() -> None:
    """Drop cached models so a retrained model is picked up without restarting the backend."""
    _cache.clear()
