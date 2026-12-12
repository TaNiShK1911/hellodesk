"""Intent / handoff classifier behind a switch: CLASSIFIER=generic|adapted.

generic: the general LLM (Gemini, or rules in mock mode) decides intent and confidence.
adapted: a small model trained from call transcripts (ml/, Task 6). It replaces the intent, confidence and
         handoff decision; slot extraction still comes from the generic path. Until a trained model is
         available the adapted classifier reports itself unavailable and falls back to generic.
"""
import asyncio
import logging
from datetime import date

from backend.agent.llm import LLM
from backend.agent.nlu import Understanding

log = logging.getLogger("hellodesk.classifier")


class Classifier:
    name = "generic"

    def __init__(self, llm: LLM):
        self.llm = llm

    async def classify(self, text: str, *, today: date, awaiting: str | None, language: str) -> Understanding:
        return await self.llm.understand(text, today=today, awaiting=awaiting, language=language)


class AdaptedClassifier(Classifier):
    name = "adapted"

    def __init__(self, llm: LLM, predictor=None):
        super().__init__(llm)
        self.predictor = predictor  # callable(text) -> (intent, confidence, should_handoff)

    async def classify(self, text, *, today, awaiting, language) -> Understanding:
        u = await self.llm.understand(text, today=today, awaiting=awaiting, language=language)
        if awaiting is None:  # the small model is trained on first utterances, not mid-flow answers
            intent, confidence, handoff = await asyncio.to_thread(self.predictor, text)
            u.intent, u.confidence = intent, confidence
            u.model_handoff = handoff
        return u


def adapted_model_available() -> bool:
    """Cheap check (no torch import): is there a trained model on disk?"""
    from backend.config import REPO_ROOT
    return (REPO_ROOT / "ml" / "models" / "adapted" / "config.json").is_file()


def load_adapted_predictor():
    """Returns a predictor from ml/ if a trained model exists, else None (wired up in Task 6)."""
    try:
        from ml.predict import load_predictor  # type: ignore[import-not-found]
    except ImportError:  # ml extras (torch, peft) not installed
        return None
    try:
        return load_predictor()
    except Exception as exc:  # missing weights etc.
        log.warning("adapted model could not be loaded", extra={"error": str(exc)[:100]})
        return None


def get_classifier(name: str, llm: LLM) -> Classifier:
    if name == "adapted":
        predictor = load_adapted_predictor()
        if predictor:
            return AdaptedClassifier(llm, predictor)
        log.warning("CLASSIFIER=adapted but no trained model is available; falling back to generic")
    return Classifier(llm)
