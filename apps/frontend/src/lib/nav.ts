export interface NavSection {
  id: string;
  label: string;
  status: "ACTIVE";
  description: string;
}

export const NAV_SECTIONS: NavSection[] = [
  { id: "home", label: "Home", status: "ACTIVE", description: "Live backend health, readiness checks, host hardware telemetry, and RAM guards." },
  { id: "workspace", label: "AI Workspace", status: "ACTIVE", description: "Unified routed conversations with transparent model selection and task classification." },
  { id: "models", label: "Models", status: "ACTIVE", description: "Cloud, local, and custom provider registry with encrypted vault keys, live probes, and discovery." },
  { id: "agents", label: "Agents", status: "ACTIVE", description: "All 13 specialized autonomous agents, their capabilities, allowed tools, and risk boundaries." },
  { id: "tasks", label: "Tasks", status: "ACTIVE", description: "Persistent task DAGs, execution, cancellation, and human-in-the-loop approval queue." },
  { id: "browser", label: "Browser", status: "ACTIVE", description: "Live Chromium/Playwright readiness probe, RAM guard status, and desktop Wayland capabilities." },
  { id: "terminal", label: "Terminal", status: "ACTIVE", description: "Workspace-jailed Ubuntu execution with risk classification, timeouts, and exit verification." },
  { id: "projects", label: "Projects", status: "ACTIVE", description: "Workspace-isolated project manifests and checkpointed file writes with automatic backups." },
  { id: "knowledge", label: "Knowledge", status: "ACTIVE", description: "7-type workspace-scoped memory search and SSRF-protected URL citation ingestion." },
  { id: "integrations", label: "Integrations", status: "ACTIVE", description: "External connectors backed by encrypted vault credentials and honest connection status." },
  { id: "analytics", label: "Analytics", status: "ACTIVE", description: "Real SQL-aggregated LLM usage, tokens, latency, tasks by state, and audit counts." },
  { id: "settings", label: "Settings", status: "ACTIVE", description: "Workspace autonomy, model routing mode, and privacy egress policies." },
  { id: "administration", label: "Administration", status: "ACTIVE", description: "Account session, workspaces, team invites, and immutable security audit log." },
];
