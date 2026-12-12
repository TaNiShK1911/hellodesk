"""The small adapted model: a multilingual encoder (MuRIL: English, Hindi and transliterated Hinglish) with LoRA
adapters, plus two heads: intent (6 classes) and should_handoff (binary). Shared by training and inference."""
from pathlib import Path

import torch
from torch import nn

INTENTS = ["book", "reschedule", "cancel", "faq", "handoff", "other"]
BASE_MODEL = "google/muril-base-cased"
MAX_LEN = 48
MODELS_DIR = Path(__file__).resolve().parent / "models"


class IntentHandoffModel(nn.Module):
    def __init__(self, encoder: nn.Module, hidden: int):
        super().__init__()
        self.encoder = encoder
        self.drop = nn.Dropout(0.1)
        self.intent_head = nn.Linear(hidden, len(INTENTS))
        self.handoff_head = nn.Linear(hidden, 1)

    def forward(self, input_ids, attention_mask, token_type_ids=None):
        out = self.encoder(input_ids=input_ids, attention_mask=attention_mask, token_type_ids=token_type_ids)
        pooled = self.drop(out.last_hidden_state[:, 0])
        return self.intent_head(pooled), self.handoff_head(pooled).squeeze(-1)


def build_model(lora: bool = True, adapter_dir: Path | None = None, trainable: bool = False) -> tuple[IntentHandoffModel, object]:
    from peft import LoraConfig, PeftModel, get_peft_model
    from transformers import AutoModel, AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(BASE_MODEL)
    encoder = AutoModel.from_pretrained(BASE_MODEL)
    hidden = encoder.config.hidden_size
    if adapter_dir is not None:
        encoder = PeftModel.from_pretrained(encoder, adapter_dir, is_trainable=trainable)
    elif lora:
        encoder = get_peft_model(encoder, LoraConfig(r=16, lora_alpha=32, lora_dropout=0.1, target_modules=["query", "value"],
                                                     bias="none"))
    return IntentHandoffModel(encoder, hidden), tokenizer
