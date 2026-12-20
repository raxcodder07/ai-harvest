"""Persistent Memory Engine (7 types, workspace-scoped, hybrid lexical/vector retrieval)."""

from __future__ import annotations

import math
import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models import MemoryRecord

VALID_MEMORY_TYPES = frozenset(
    {
        "conversation",
        "user_preference",
        "project",
        "task",
        "knowledge",
        "execution_history",
        "agent_context",
    }
)


def _tokenize(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9_]{2,}", text.lower())}


def _cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


async def search_memories(
    db: AsyncSession,
    *,
    workspace_id: str,
    query: str,
    memory_type: str | None = None,
    project_id: str | None = None,
    query_embedding: list[float] | None = None,
    top_k: int = 8,
    max_tokens: int = 1200,
) -> list[dict[str, Any]]:
    """Retrieve only relevant workspace-scoped memories within a strict token budget."""
    stmt = (
        select(MemoryRecord)
        .where(MemoryRecord.workspace_id == workspace_id)
        .order_by(MemoryRecord.updated_at.desc())
        .limit(200)
    )
    if memory_type:
        stmt = stmt.where(MemoryRecord.memory_type == memory_type)
    if project_id:
        stmt = stmt.where(MemoryRecord.project_id == project_id)

    res = await db.execute(stmt)
    rows = res.scalars().all()
    q_tokens = _tokenize(query)

    scored: list[tuple[float, MemoryRecord]] = []
    for row in rows:
        c_tokens = _tokenize(row.content)
        lexical = (len(q_tokens & c_tokens) / max(1, len(q_tokens))) if q_tokens else 0.0
        vec = (
            _cosine(query_embedding, list(row.embedding_json))
            if (query_embedding and row.embedding_json)
            else 0.0
        )
        score = (0.55 * vec + 0.35 * lexical + 0.10 * row.importance) * max(0.1, row.confidence)
        if not q_tokens or lexical > 0 or vec > 0.25 or row.importance >= 0.8:
            scored.append((score, row))

    scored.sort(key=lambda item: item[0], reverse=True)

    selected: list[dict[str, Any]] = []
    approx_tokens = 0
    for score, row in scored:
        est = max(1, len(row.content) // 4)
        if selected and (approx_tokens + est) > max_tokens:
            break
        selected.append(
            {
                "id": row.id,
                "memory_type": row.memory_type,
                "project_id": row.project_id,
                "content": row.content,
                "source_type": row.source_type,
                "source_ref": row.source_ref,
                "confidence": row.confidence,
                "importance": row.importance,
                "relevance_score": round(score, 4),
                "updated_at": row.updated_at.isoformat(),
            }
        )
        approx_tokens += est
        if len(selected) >= max(1, min(top_k, 30)):
            break
    return selected
