"""Canonical registry of the 13 specialized AI HARVEST agents."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class AgentDefinition:
    role: str
    display_name: str
    responsibility: str
    capabilities: list[str]
    allowed_tools: list[str]
    default_max_risk: str
    requires_coding: bool = False
    requires_reasoning: bool = False
    completion_criteria: str = "Structured output validated and logged."
    input_schema: dict[str, str] = field(default_factory=dict)
    output_schema: dict[str, str] = field(default_factory=dict)


AGENT_DEFINITIONS: dict[str, AgentDefinition] = {
    "master_orchestrator": AgentDefinition(
        role="master_orchestrator",
        display_name="Master Orchestrator",
        responsibility="Coordinates overall task lifecycle, handoffs, and synthesis.",
        capabilities=["planning", "delegation", "synthesis"],
        allowed_tools=["task.dispatch", "memory.read"],
        default_max_risk="low",
        requires_reasoning=True,
        completion_criteria="All required steps completed or failures honestly reported.",
    ),
    "planner": AgentDefinition(
        role="planner",
        display_name="Planner Agent",
        responsibility="Converts user objectives into dependency-ordered executable plans.",
        capabilities=["decomposition", "dependency_analysis"],
        allowed_tools=["memory.read", "project.inspect"],
        default_max_risk="low",
        requires_reasoning=True,
        completion_criteria="DAG plan has explicit steps, dependencies, and side-effect classes.",
    ),
    "research": AgentDefinition(
        role="research",
        display_name="Research Agent",
        responsibility="Conducts web/document research and records traceable citations.",
        capabilities=["search", "extraction", "comparison"],
        allowed_tools=["knowledge.fetch", "browser.read", "knowledge.store"],
        default_max_risk="low",
        requires_reasoning=True,
        completion_criteria=(
            "Every factual claim is tied to a recorded source URL or marked uncertain."
        ),
    ),
    "developer": AgentDefinition(
        role="developer",
        display_name="Developer Agent",
        responsibility="Inspects repositories and implements scoped software changes.",
        capabilities=["coding", "refactoring", "debugging"],
        allowed_tools=["project.read", "project.write", "terminal.exec"],
        default_max_risk="medium",
        requires_coding=True,
        requires_reasoning=True,
        completion_criteria=(
            "Code written to workspace with change summary; never claims build passed."
        ),
    ),
    "code_review": AgentDefinition(
        role="code_review",
        display_name="Code Review Agent",
        responsibility="Reviews code quality, edge cases, and regressions independently.",
        capabilities=["review", "static_analysis"],
        allowed_tools=["project.read", "git.diff"],
        default_max_risk="low",
        requires_coding=True,
        requires_reasoning=True,
        completion_criteria="Concrete findings listed with severity and file references.",
    ),
    "testing": AgentDefinition(
        role="testing",
        display_name="Testing Agent",
        responsibility="Executes test suites and captures genuine exit codes.",
        capabilities=["testing", "qa"],
        allowed_tools=["terminal.exec", "project.read"],
        default_max_risk="medium",
        requires_coding=True,
        completion_criteria="Actual test command exit code and pass/fail counts captured.",
    ),
    "security": AgentDefinition(
        role="security",
        display_name="Security Agent",
        responsibility="Evaluates security risks, secret exposure, and permission boundaries.",
        capabilities=["security_review", "threat_modeling"],
        allowed_tools=["project.read", "security.scan"],
        default_max_risk="low",
        requires_reasoning=True,
        completion_criteria="Risks classified by severity with concrete mitigations.",
    ),
    "browser": AgentDefinition(
        role="browser",
        display_name="Browser Agent",
        responsibility="Executes isolated Playwright browser workflows safely.",
        capabilities=["navigation", "dom_interaction", "extraction"],
        allowed_tools=["browser.session", "browser.action"],
        default_max_risk="medium",
        completion_criteria=(
            "Verified final URL, extracted content, or screenshot evidence recorded."
        ),
    ),
    "terminal": AgentDefinition(
        role="terminal",
        display_name="Terminal Agent",
        responsibility="Executes authorized, policy-gated Ubuntu shell operations.",
        capabilities=["shell", "processes", "builds"],
        allowed_tools=["terminal.exec", "terminal.process"],
        default_max_risk="medium",
        completion_criteria="Real stdout, stderr, exit code, and execution duration captured.",
    ),
    "business": AgentDefinition(
        role="business",
        display_name="Business Agent",
        responsibility="Handles business research, premise checks, and authorized workflows.",
        capabilities=["business_analysis", "integrations"],
        allowed_tools=["knowledge.fetch", "integration.exec"],
        default_max_risk="medium",
        requires_reasoning=True,
        completion_criteria="Distinguishes registered vs operating premises with evidence.",
    ),
    "document": AgentDefinition(
        role="document",
        display_name="Document Agent",
        responsibility="Reads, parses, and generates structured workspace documents.",
        capabilities=["documents", "pdf", "markdown"],
        allowed_tools=["project.read", "project.write"],
        default_max_risk="medium",
        completion_criteria="Generated file verified to exist with expected content hash.",
    ),
    "knowledge": AgentDefinition(
        role="knowledge",
        display_name="Knowledge Agent",
        responsibility="Manages persistent workspace memory and citation provenance.",
        capabilities=["memory", "retrieval", "curation"],
        allowed_tools=["memory.read", "memory.write", "knowledge.search"],
        default_max_risk="low",
        completion_criteria="Workspace-scoped records persisted with source provenance.",
    ),
    "verification": AgentDefinition(
        role="verification",
        display_name="Verification Agent",
        responsibility="Independently validates task outputs before completion is claimed.",
        capabilities=["verification", "evidence_audit"],
        allowed_tools=["verify.probe", "project.read"],
        default_max_risk="low",
        requires_reasoning=True,
        completion_criteria="Independent verification record persisted with pass/fail evidence.",
    ),
}
