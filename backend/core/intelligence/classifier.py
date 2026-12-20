"""Task intent classification (A–H), capability inference, and execution planning."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal

TaskClass = Literal["A", "B", "C", "D", "E", "F", "G", "H"]
Complexity = Literal["simple", "moderate", "complex"]


@dataclass(frozen=True)
class PlannedStep:
    step_order: int
    agent_role: str
    title: str
    side_effect_class: str
    depends_on: list[int] = field(default_factory=list)


@dataclass(frozen=True)
class ClassificationResult:
    task_class: TaskClass
    complexity: Complexity
    needs_tools: bool
    requires_coding: bool
    requires_reasoning: bool
    requires_vision: bool
    requires_research: bool
    estimated_min_context: int
    reason: str
    plan: list[PlannedStep]


_PATTERNS: list[tuple[TaskClass, re.Pattern[str], str]] = [
    (
        "D",
        re.compile(
            r"\b(build|create|develop|implement|refactor|debug|fix|code|api|"
            r"website|app|fastapi|nextjs|python|typescript|unit test|repo|git)\b",
            re.IGNORECASE,
        ),
        "Software engineering or codebase modification request",
    ),
    (
        "F",
        re.compile(
            r"\b(run command|terminal|shell|bash|execute|install|pytest|"
            r"ls |pwd|git status|process|server|logs?)\b",
            re.IGNORECASE,
        ),
        "Terminal / command execution request",
    ),
    (
        "E",
        re.compile(
            r"\b(browse|open url|website page|screenshot|click|fill form|"
            r"scrape|playwright|chromium|https?://)\b",
            re.IGNORECASE,
        ),
        "Browser automation or webpage interaction request",
    ),
    (
        "B",
        re.compile(
            r"\b(research|investigate|find|search|compare|verify facts?|"
            r"business premises|address|company|sources?|citations?)\b",
            re.IGNORECASE,
        ),
        "External research and source verification request",
    ),
    (
        "C",
        re.compile(
            r"\b(create file|write file|read file|modify file|rename|"
            r"delete file|directory|folder|pdf|document|report)\b",
            re.IGNORECASE,
        ),
        "File or document operation request",
    ),
    (
        "H",
        re.compile(
            r"\b(github|email|send mail|calendar|slack|discord|notion|"
            r"stripe|deploy|cloud storage)\b",
            re.IGNORECASE,
        ),
        "External service integration request",
    ),
    (
        "G",
        re.compile(
            r"\b(multi-agent|collaborate|team of agents|end to end|"
            r"complete system|full pipeline|workflow)\b",
            re.IGNORECASE,
        ),
        "Multi-agent coordinated workflow request",
    ),
]


def _build_plan(task_class: TaskClass, complexity: Complexity) -> list[PlannedStep]:
    if task_class == "A":
        return [
            PlannedStep(1, "master_orchestrator", "Answer question directly", "read_only"),
        ]
    if task_class == "B":
        return [
            PlannedStep(1, "planner", "Define research questions and sources", "read_only"),
            PlannedStep(2, "research", "Gather evidence and record citations", "read_only", [1]),
            PlannedStep(
                3, "knowledge", "Compare claims and assess confidence", "idempotent_write", [2]
            ),
            PlannedStep(
                4, "verification", "Verify source evidence and uncertainty labels", "read_only", [3]
            ),
        ]
    if task_class == "C":
        return [
            PlannedStep(1, "planner", "Validate file paths and scope", "read_only"),
            PlannedStep(
                2, "document", "Perform authorized file operation", "idempotent_write", [1]
            ),
            PlannedStep(3, "verification", "Verify file state and integrity", "read_only", [2]),
        ]
    if task_class == "D":
        steps = [
            PlannedStep(1, "planner", "Analyze requirements and inspect project", "read_only"),
            PlannedStep(2, "developer", "Implement requested code changes", "non_idempotent", [1]),
            PlannedStep(3, "code_review", "Review diffs for correctness", "read_only", [2]),
            PlannedStep(
                4, "testing", "Execute automated tests and check exit code", "read_only", [2]
            ),
        ]
        if complexity == "complex":
            steps.append(
                PlannedStep(5, "security", "Scan changes for security risks", "read_only", [2])
            )
            steps.append(
                PlannedStep(
                    6,
                    "verification",
                    "Verify build, tests, and acceptance criteria",
                    "read_only",
                    [3, 4, 5],
                )
            )
        else:
            steps.append(
                PlannedStep(
                    5,
                    "verification",
                    "Verify build, tests, and acceptance criteria",
                    "read_only",
                    [3, 4],
                )
            )
        return steps
    if task_class == "E":
        return [
            PlannedStep(1, "planner", "Validate target origin and browser scope", "read_only"),
            PlannedStep(2, "browser", "Execute isolated browser workflow", "non_idempotent", [1]),
            PlannedStep(3, "verification", "Verify page state and artifacts", "read_only", [2]),
        ]
    if task_class == "F":
        return [
            PlannedStep(1, "planner", "Classify command risk and workspace cwd", "read_only"),
            PlannedStep(
                2, "terminal", "Execute authorized terminal command", "non_idempotent", [1]
            ),
            PlannedStep(3, "verification", "Check exit code and captured output", "read_only", [2]),
        ]
    if task_class == "H":
        return [
            PlannedStep(1, "planner", "Confirm connector credentials and permissions", "read_only"),
            PlannedStep(
                2, "business", "Execute authorized integration action", "non_idempotent", [1]
            ),
            PlannedStep(3, "verification", "Confirm external action result", "read_only", [2]),
        ]
    # Multi-agent G
    return [
        PlannedStep(1, "planner", "Decompose objective into parallel DAG", "read_only"),
        PlannedStep(2, "research", "Investigate background evidence", "read_only", [1]),
        PlannedStep(3, "developer", "Produce technical artifacts", "non_idempotent", [1]),
        PlannedStep(4, "code_review", "Independent quality evaluation", "read_only", [2, 3]),
        PlannedStep(5, "security", "Evaluate security posture", "read_only", [3]),
        PlannedStep(
            6, "verification", "Verify all deliverables independently", "read_only", [4, 5]
        ),
    ]


def classify_instruction(text: str) -> ClassificationResult:
    """Classify natural-language instruction into task class A–H with explicit plan."""
    cleaned = text.strip()
    lower = cleaned.lower()

    # Check direct question heuristic first when no action verbs match strongly
    matched_class: TaskClass = "A"
    reason = "Conversational or direct knowledge question (no unnecessary tool calls)"

    # Explicit multi-agent trigger overrides narrower labels
    if _PATTERNS[6][1].search(cleaned):
        matched_class = "G"
        reason = _PATTERNS[6][2]
    else:
        for tclass, regex, desc in _PATTERNS[:-1]:
            if regex.search(cleaned):
                matched_class = tclass
                reason = desc
                break

    # Distinguish pure explanatory coding questions ("what is python?") from dev tasks
    if (
        matched_class == "D"
        and re.match(
            r"^(what|who|when|where|why|how does|explain|define|difference between)\b", lower
        )
        and not re.search(r"\b(build|create|implement|fix|debug|write|refactor)\b", lower)
    ):
        matched_class = "A"
        reason = "Explanatory technical question (no tool execution needed)"

    word_count = len(cleaned.split())
    requires_vision = bool(
        re.search(r"\b(image|photo|picture|diagram|screenshot|vision|ocr)\b", lower)
    )
    requires_reasoning = bool(
        matched_class in {"D", "G"}
        or re.search(r"\b(architect|reason|prove|analyze|analyse|design|compare|strategy)\b", lower)
    )
    requires_coding = matched_class == "D" or bool(
        re.search(r"\b(code|python|typescript|sql|function|script|algorithm)\b", lower)
    )
    requires_research = matched_class in {"B", "G"}

    if word_count > 45 or matched_class in {"G"} or (requires_coding and requires_research):
        complexity: Complexity = "complex"
    elif word_count > 14 or matched_class in {"B", "D", "E", "F", "H"}:
        complexity = "moderate"
    else:
        complexity = "simple"

    min_context = 16000 if complexity == "complex" else (8192 if complexity == "moderate" else 4096)
    if word_count > 300:
        min_context = 32768

    return ClassificationResult(
        task_class=matched_class,
        complexity=complexity,
        needs_tools=matched_class != "A",
        requires_coding=requires_coding,
        requires_reasoning=requires_reasoning,
        requires_vision=requires_vision,
        requires_research=requires_research,
        estimated_min_context=min_context,
        reason=reason,
        plan=_build_plan(matched_class, complexity),
    )
