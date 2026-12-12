"""Small lexical retriever (BM25-style) over knowledge_chunks. No embeddings, no network, deterministic.

Hindi/Hinglish queries are bridged to the English document with a small query-expansion table.
"""
import math
import re
from collections import Counter

from sqlalchemy import select

from backend.db.models import KnowledgeChunk, KnowledgeDoc
from backend.db.session import session_scope

_STOP = {"the", "a", "an", "is", "are", "do", "you", "your", "i", "my", "what", "how", "can", "to", "of", "and", "in",
         "for", "at", "me", "it", "on", "have", "there", "kya", "hai", "ka", "ki", "ke", "se", "mein", "में", "है", "क्या"}
_EXPAND = {
    "kitna": "cost price", "kitne": "cost price", "kimat": "price", "keemat": "price", "कितना": "cost price",
    "कितने": "cost price", "कीमत": "price", "दाम": "price", "फीस": "price fee", "खर्च": "cost price",
    "kahan": "address located", "kahaan": "address", "पता": "address", "कहाँ": "address", "कहां": "address",
    "khula": "hours open", "खुला": "hours open", "खुलता": "hours open", "kab": "hours open", "समय": "hours",
    "टाइमिंग": "hours", "बंद": "closed hours", "पार्किंग": "parking", "gaadi": "parking", "गाड़ी": "parking",
    "सफाई": "cleaning", "फिलिंग": "filling", "व्हाइटनिंग": "whitening", "चेकअप": "check-up",
    "रद्द": "cancellation policy", "कैंसिल": "cancellation policy", "पॉलिसी": "cancellation policy",
}


def _tokens(text: str) -> list[str]:
    return [t for t in re.findall(r"[\wऀ-ॿ\-]+", text.lower()) if t not in _STOP]


TOPIC_HINTS = {"hours": "hours open closed", "price": "services prices cost", "address": "address landmark located",
               "parking": "parking", "policy": "cancellation policy", "services": "services"}


def retrieve(business_id: int, query: str, k: int = 2, topic: str | None = None) -> list[tuple[float, str]]:
    """Top-k (score, chunk) pairs. Empty if nothing overlaps with the query."""
    q = Counter()
    for tok in _tokens(f"{query} {TOPIC_HINTS.get(topic or '', '')}"):
        q[tok] += 1
        for extra in _EXPAND.get(tok, "").split():
            q[extra] += 1
    with session_scope() as s:
        chunks = s.scalars(select(KnowledgeChunk.content).join(KnowledgeDoc, KnowledgeDoc.id == KnowledgeChunk.doc_id)
                           .where(KnowledgeDoc.business_id == business_id)).all()
    if not chunks or not q:
        return []
    docs = [Counter(_tokens(c)) for c in chunks]
    avg = sum(sum(d.values()) for d in docs) / len(docs)
    scored = []
    for chunk, d in zip(chunks, docs):
        score = 0.0
        for term, qf in q.items():
            tf = d.get(term, 0)
            if not tf:
                continue
            df = sum(1 for x in docs if term in x)
            idf = math.log(1 + (len(docs) - df + 0.5) / (df + 0.5))
            score += qf * idf * tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * sum(d.values()) / avg))
        if score > 0:
            scored.append((score, chunk))
    return sorted(scored, reverse=True)[:k]
