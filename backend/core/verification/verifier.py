"""Independent evidence-based verification probes (never trusts agent self-claims)."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models import VerificationRecord


@dataclass(frozen=True)
class CheckResult:
    check_type: str
    target: str
    passed: bool
    evidence: list[dict[str, Any]] = field(default_factory=list)
    failure_reason: str | None = None


def verify_file_exists(path: str, *, expected_substring: str | None = None) -> CheckResult:
    target = Path(path)
    now = datetime.now(UTC).isoformat()
    if not target.exists() or not target.is_file():
        return CheckResult(
            check_type="file_exists",
            target=path,
            passed=False,
            evidence=[{"kind": "stat", "exists": False, "observed_at": now}],
            failure_reason="Target file does not exist.",
        )
    data = target.read_bytes()
    sha256 = hashlib.sha256(data).hexdigest()
    evidence: list[dict[str, Any]] = [
        {
            "kind": "stat",
            "exists": True,
            "size_bytes": len(data),
            "sha256": sha256,
            "observed_at": now,
        }
    ]
    if expected_substring is not None:
        text_content = data.decode("utf-8", errors="replace")
        found = expected_substring in text_content
        evidence.append({"kind": "content_check", "matched": found, "observed_at": now})
        if not found:
            return CheckResult(
                check_type="file_exists",
                target=path,
                passed=False,
                evidence=evidence,
                failure_reason="Expected content substring not found in file.",
            )
    return CheckResult(check_type="file_exists", target=path, passed=True, evidence=evidence)


def verify_exit_zero(command: str, exit_code: int, stdout_tail: str = "") -> CheckResult:
    now = datetime.now(UTC).isoformat()
    passed = exit_code == 0
    return CheckResult(
        check_type="command_exit_zero",
        target=command[:200],
        passed=passed,
        evidence=[
            {
                "kind": "process_exit",
                "exit_code": exit_code,
                "stdout_tail": stdout_tail[-300:],
                "observed_at": now,
            }
        ],
        failure_reason=None if passed else f"Process exited with non-zero status {exit_code}.",
    )


async def verify_http_health(url: str, *, timeout_s: float = 5.0) -> CheckResult:
    now = datetime.now(UTC).isoformat()
    try:
        async with httpx.AsyncClient(timeout=timeout_s) as client:
            resp = await client.get(url)
        passed = resp.status_code == 200
        return CheckResult(
            check_type="http_health_200",
            target=url,
            passed=passed,
            evidence=[
                {
                    "kind": "http_response",
                    "status_code": resp.status_code,
                    "content_length": len(resp.content),
                    "observed_at": now,
                }
            ],
            failure_reason=None if passed else f"Expected HTTP 200, got {resp.status_code}.",
        )
    except Exception as exc:
        return CheckResult(
            check_type="http_health_200",
            target=url,
            passed=False,
            evidence=[{"kind": "http_error", "error": str(exc)[:300], "observed_at": now}],
            failure_reason=f"HTTP health check failed: {exc}",
        )


def verify_citations(sources: list[dict[str, Any]]) -> CheckResult:
    now = datetime.now(UTC).isoformat()
    valid = [
        s
        for s in sources
        if isinstance(s.get("url"), str) and s["url"].startswith(("http://", "https://"))
    ]
    passed = len(valid) > 0
    return CheckResult(
        check_type="source_citation_check",
        target="research_sources",
        passed=passed,
        evidence=[
            {
                "kind": "citations",
                "total_sources": len(sources),
                "valid_url_sources": len(valid),
                "observed_at": now,
            }
        ],
        failure_reason=None if passed else "No verifiable HTTP(S) citation sources provided.",
    )


async def verify_db_ping(db: AsyncSession) -> CheckResult:
    now = datetime.now(UTC).isoformat()
    try:
        await db.execute(text("SELECT 1"))
        return CheckResult(
            check_type="db_row_exists",
            target="SELECT 1",
            passed=True,
            evidence=[{"kind": "db_query", "ok": True, "observed_at": now}],
        )
    except Exception as exc:
        return CheckResult(
            check_type="db_row_exists",
            target="SELECT 1",
            passed=False,
            evidence=[{"kind": "db_error", "error": str(exc)[:200], "observed_at": now}],
            failure_reason=str(exc),
        )


async def persist_verification(
    db: AsyncSession,
    *,
    workspace_id: str,
    result: CheckResult,
    task_id: str | None = None,
    step_id: str | None = None,
) -> VerificationRecord:
    rec = VerificationRecord(
        workspace_id=workspace_id,
        task_id=task_id,
        step_id=step_id,
        check_type=result.check_type,
        target=result.target[:512],
        passed=result.passed,
        evidence_json=result.evidence,
        failure_reason=result.failure_reason,
    )
    db.add(rec)
    await db.flush()
    return rec
