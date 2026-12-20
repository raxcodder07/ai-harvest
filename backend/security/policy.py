"""Central Security & Permission Engine policy gate (enforced outside all AI models)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from sqlalchemy.ext.asyncio import AsyncSession

from backend.models import ApprovalRequest
from backend.monitoring.logging import redact_data
from backend.security.audit import write_audit_log

PolicyOutcome = Literal["allow", "deny", "require_approval"]
RiskLevel = Literal["low", "medium", "high", "critical"]

NON_OVERRIDABLE_ACTIONS = frozenset(
    {
        "fs.destructive_delete",
        "system.privileged",
        "security.policy_change",
        "security.secret_access",
        "financial.transaction",
        "external.send_communication",
        "db.drop",
    }
)


@dataclass(frozen=True)
class PolicyDecision:
    outcome: PolicyOutcome
    risk_level: RiskLevel
    policy_rule: str
    reason: str
    approval_id: str | None = None


class PolicyEngine:
    """Evaluates whether an actor may perform a guarded action under workspace policy."""

    def evaluate(
        self,
        *,
        execution_mode: str,
        privacy_policy: str,
        action: str,
        risk_level: RiskLevel,
        side_effect_class: str,
        is_external_egress: bool = False,
    ) -> PolicyDecision:
        # 1. Hard privacy firewall for external cloud AI / network egress
        if is_external_egress and (
            privacy_policy in {"local_only", "strict_no_external"} or execution_mode == "local_only"
        ):
            return PolicyDecision(
                outcome="deny",
                risk_level="high",
                policy_rule="privacy.no_external_egress",
                reason="Workspace policy blocks outbound external provider requests.",
            )

        # 2. Always require explicit approval for critical / non-overridable actions
        if action in NON_OVERRIDABLE_ACTIONS or risk_level == "critical":
            return PolicyDecision(
                outcome="require_approval",
                risk_level="critical",
                policy_rule="approval.non_overridable",
                reason=f"Action '{action}' requires explicit human approval.",
            )

        # 3. Read-only mode hard-denies mutations
        if execution_mode == "read_only" and side_effect_class != "read_only":
            return PolicyDecision(
                outcome="deny",
                risk_level=risk_level,
                policy_rule="mode.read_only",
                reason="Workspace is in read_only mode.",
            )

        # 4. Safe read-only actions execute cleanly
        if side_effect_class == "read_only" and risk_level == "low":
            return PolicyDecision(
                outcome="allow",
                risk_level="low",
                policy_rule="safe.read_only",
                reason="Low-risk read-only operation.",
            )

        # 5. Mode-specific approval rules
        if execution_mode == "approval_required":
            return PolicyDecision(
                outcome="require_approval",
                risk_level=risk_level,
                policy_rule="mode.approval_required",
                reason="Workspace requires approval for side-effecting operations.",
            )

        if execution_mode == "developer":
            if risk_level in {"high"}:
                return PolicyDecision(
                    outcome="require_approval",
                    risk_level=risk_level,
                    policy_rule="mode.developer_high_risk",
                    reason="High-risk action requires approval even in developer mode.",
                )
            return PolicyDecision(
                outcome="allow",
                risk_level=risk_level,
                policy_rule="mode.developer",
                reason="Authorized within workspace developer scope.",
            )

        if execution_mode in {"auto", "autonomous", "cloud_enabled"}:
            if risk_level == "high":
                return PolicyDecision(
                    outcome="require_approval",
                    risk_level=risk_level,
                    policy_rule="mode.high_risk_gate",
                    reason="High-risk operation paused for human confirmation.",
                )
            return PolicyDecision(
                outcome="allow",
                risk_level=risk_level,
                policy_rule=f"mode.{execution_mode}",
                reason="Authorized under workspace autonomy mode.",
            )

        return PolicyDecision(
            outcome="require_approval",
            risk_level=risk_level,
            policy_rule="fallback.safe_default",
            reason="Default safe policy requires approval.",
        )

    async def check_and_record(
        self,
        db: AsyncSession,
        *,
        workspace_id: str,
        actor_type: str,
        actor_id: str,
        execution_mode: str,
        privacy_policy: str,
        action: str,
        resource: str,
        risk_level: RiskLevel,
        side_effect_class: str,
        params: dict[str, Any] | None = None,
        task_id: str | None = None,
        step_id: str | None = None,
        is_external_egress: bool = False,
    ) -> PolicyDecision:
        decision = self.evaluate(
            execution_mode=execution_mode,
            privacy_policy=privacy_policy,
            action=action,
            risk_level=risk_level,
            side_effect_class=side_effect_class,
            is_external_egress=is_external_egress,
        )
        approval_id: str | None = None
        if decision.outcome == "require_approval":
            req = ApprovalRequest(
                workspace_id=workspace_id,
                task_id=task_id,
                step_id=step_id,
                requested_by=actor_id,
                action=action,
                resource=resource[:512],
                risk_level=decision.risk_level,
                redacted_params=redact_data(params or {}),
                status="pending",
            )
            db.add(req)
            await db.flush()
            approval_id = req.id

        await write_audit_log(
            db,
            workspace_id=workspace_id,
            actor_type=actor_type,
            actor_id=actor_id,
            action=action,
            resource=resource[:255],
            decision=decision.outcome,
            risk_level=decision.risk_level,
            params=params,
            result_status=decision.policy_rule,
        )
        return PolicyDecision(
            outcome=decision.outcome,
            risk_level=decision.risk_level,
            policy_rule=decision.policy_rule,
            reason=decision.reason,
            approval_id=approval_id,
        )
