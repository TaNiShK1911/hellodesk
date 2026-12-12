"""RAG store. Docs are chunked by markdown section and kept in knowledge_chunks.

Retrieval is added in the agent task; this module owns (re)indexing so that edits made
from the dashboard or the seed script always refresh the chunks.
"""
import re

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from backend.db.models import KnowledgeChunk, KnowledgeDoc


def chunk_markdown(content: str) -> list[str]:
    """Split on level-2 headings; keep each heading with its body. Oversized sections split on blank lines."""
    parts = re.split(r"(?m)^(?=## )", content)
    chunks: list[str] = []
    for part in parts:
        part = part.strip()
        if not part:
            continue
        if len(part) <= 800:
            chunks.append(part)
            continue
        buf = ""
        for para in re.split(r"\n\s*\n", part):
            if buf and len(buf) + len(para) > 800:
                chunks.append(buf.strip())
                buf = ""
            buf += para + "\n\n"
        if buf.strip():
            chunks.append(buf.strip())
    return chunks


def reindex_doc(session: Session, doc: KnowledgeDoc) -> int:
    session.execute(delete(KnowledgeChunk).where(KnowledgeChunk.doc_id == doc.id))
    chunks = chunk_markdown(doc.content)
    for i, text in enumerate(chunks):
        session.add(KnowledgeChunk(doc_id=doc.id, idx=i, content=text))
    session.flush()
    return len(chunks)


def chunk_count(session: Session, business_id: int) -> int:
    return len(session.scalars(
        select(KnowledgeChunk.id).join(KnowledgeDoc, KnowledgeDoc.id == KnowledgeChunk.doc_id)
        .where(KnowledgeDoc.business_id == business_id)).all())
