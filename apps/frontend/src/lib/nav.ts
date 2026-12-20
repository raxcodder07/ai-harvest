export interface NavSection {
  id: string;
  label: string;
  phase: string;
  status: "ACTIVE" | "PLANNED";
  description: string;
}

export const NAV_SECTIONS: NavSection[] = [
  {
    id: "home",
    label: "Home",
    phase: "Phase 1",
    status: "ACTIVE",
    description: "Live backend health, readiness checks, host hardware telemetry, and RAM guard status.",
  },
  {
    id: "workspace",
    label: "AI Workspace",
    phase: "Phase 2",
    status: "PLANNED",
    description: "Unified conversation, live plan preview, model routing trace, agent execution, and approval requests.",
  },
  {
    id: "models",
    label: "Models",
    phase: "Phase 3–4",
    status: "PLANNED",
    description: "Cloud, local (Ollama / llama.cpp), and custom endpoint registry with live connection testing and routing policies.",
  },
  {
    id: "agents",
    label: "Agents",
    phase: "Phase 5",
    status: "PLANNED",
    description: "Configuration and live status for the 13 specialized autonomous agents and their tool permission boundaries.",
  },
  {
    id: "tasks",
    label: "Tasks",
    phase: "Phase 2",
    status: "PLANNED",
    description: "Persistent task state machine, checkpoints, crash recovery, cancellation, and independent verification evidence.",
  },
  {
    id: "browser",
    label: "Browser",
    phase: "Phase 6",
    status: "PLANNED",
    description: "Isolated Playwright/Chromium automation console with SSRF guards and idle TTL memory cleanup.",
  },
  {
    id: "terminal",
    label: "Terminal",
    phase: "Phase 7",
    status: "PLANNED",
    description: "Workspace-jailed Ubuntu execution console with risk classification, timeouts, and approval gates.",
  },
  {
    id: "projects",
    label: "Projects",
    phase: "Phase 10",
    status: "PLANNED",
    description: "Software development manifests, git checkpoints, diff review, build/test/security pipelines.",
  },
  {
    id: "knowledge",
    label: "Knowledge",
    phase: "Phase 8–9",
    status: "PLANNED",
    description: "7-type persistent memory, hybrid vector/keyword search, PDF/web ingestion, and citation verification.",
  },
  {
    id: "integrations",
    label: "Integrations",
    phase: "Phase 13",
    status: "PLANNED",
    description: "Real external adapters (GitHub, email, calendar, cloud storage) with encrypted vault credentials.",
  },
  {
    id: "analytics",
    label: "Analytics",
    phase: "Phase 13",
    status: "PLANNED",
    description: "Token consumption, latency, estimated cost, error rates, and model routing distribution.",
  },
  {
    id: "settings",
    label: "Settings",
    phase: "Phase 1",
    status: "ACTIVE",
    description: "Isolated workspace policy controls: execution autonomy, routing mode, and privacy boundaries.",
  },
  {
    id: "administration",
    label: "Administration",
    phase: "Phase 1",
    status: "ACTIVE",
    description: "Authenticated account session, workspace creation, and immutable security audit log viewer.",
  },
];
