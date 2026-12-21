"use client";

import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  Bot,
  Boxes,
  Cpu,
  FolderKanban,
  Globe,
  HardDrive,
  Home,
  KeyRound,
  Layers,
  ListChecks,
  LogOut,
  MemoryStick,
  RefreshCw,
  Settings,
  Shield,
  Terminal,
  BookOpen,
  BarChart3,
  MessageSquare,
} from "lucide-react";
import {
  API_BASE_URL,
  ApiError,
  api,
  type AuditLogData,
  type HealthData,
  type ReadinessData,
  type SystemResourcesData,
  type UserData,
  type WorkspaceData,
} from "@/lib/api";
import { EnginePanels } from "@/components/EnginePanels";
import { NAV_SECTIONS } from "@/lib/nav";

const ICON_MAP: Record<string, React.ComponentType<{ className?: string }>> = {
  home: Home,
  workspace: MessageSquare,
  models: Cpu,
  agents: Bot,
  tasks: ListChecks,
  browser: Globe,
  terminal: Terminal,
  projects: FolderKanban,
  knowledge: BookOpen,
  integrations: Boxes,
  analytics: BarChart3,
  settings: Settings,
  administration: Shield,
};

function StatusBadge({ ok, label }: { ok: boolean; label: string }) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium ${
        ok
          ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
          : "border-rose-500/30 bg-rose-500/10 text-rose-300"
      }`}
    >
      <span className={`h-1.5 w-1.5 rounded-full ${ok ? "bg-emerald-400" : "bg-rose-400"}`} />
      {label}
    </span>
  );
}

function MeterCard({
  title,
  value,
  subtitle,
  percent,
  icon: Icon,
}: {
  title: string;
  value: string;
  subtitle: string;
  percent: number;
  icon: React.ComponentType<{ className?: string }>;
}) {
  const clamped = Math.max(0, Math.min(100, percent));
  const barColor =
    clamped >= 85 ? "bg-rose-500" : clamped >= 70 ? "bg-amber-400" : "bg-sky-400";
  return (
    <div className="rounded-xl border border-border bg-surface p-4">
      <div className="flex items-center justify-between text-xs text-gray-400">
        <span>{title}</span>
        <Icon className="h-4 w-4 text-gray-500" />
      </div>
      <div className="mt-2 text-xl font-semibold text-gray-100">{value}</div>
      <div className="mt-0.5 text-xs text-gray-400">{subtitle}</div>
      <div className="mt-3 h-1.5 w-full overflow-hidden rounded-full bg-panel">
        <div className={`h-full transition-all ${barColor}`} style={{ width: `${clamped}%` }} />
      </div>
    </div>
  );
}

export default function AIHarvestShell() {
  const [activeTab, setActiveTab] = useState<string>("home");

  // Live backend status (real API calls only)
  const [health, setHealth] = useState<HealthData | null>(null);
  const [readiness, setReadiness] = useState<ReadinessData | null>(null);
  const [resources, setResources] = useState<SystemResourcesData | null>(null);
  const [statusError, setStatusError] = useState<string | null>(null);
  const [loadingStatus, setLoadingStatus] = useState<boolean>(true);

  // Auth & workspace state
  const [token, setToken] = useState<string | null>(null);
  const [user, setUser] = useState<UserData | null>(null);
  const [workspaces, setWorkspaces] = useState<WorkspaceData[]>([]);
  const [selectedWsId, setSelectedWsId] = useState<string | null>(null);
  const [wsConnected, setWsConnected] = useState<boolean>(false);
  const [wsEventsCount, setWsEventsCount] = useState<number>(0);
  const [auditLogs, setAuditLogs] = useState<AuditLogData[]>([]);
  const [authMode, setAuthMode] = useState<"login" | "register">("login");
  const [authError, setAuthError] = useState<string | null>(null);
  const [authBusy, setAuthBusy] = useState<boolean>(false);

  // Form states
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [orgName, setOrgName] = useState("Personal Workspace");
  const [rememberMe, setRememberMe] = useState(true);
  const [newWsName, setNewWsName] = useState("");
  const [actionMsg, setActionMsg] = useState<string | null>(null);

  const refreshSystemStatus = useCallback(async () => {
    setLoadingStatus(true);
    try {
      const [h, r, res] = await Promise.all([
        api.getHealth(),
        api.getReadiness(),
        api.getResources(),
      ]);
      setHealth(h);
      setReadiness(r);
      setResources(res);
      setStatusError(null);
    } catch (err) {
      setStatusError(err instanceof Error ? err.message : "Backend unreachable.");
    } finally {
      setLoadingStatus(false);
    }
  }, []);

  const refreshAuthenticatedData = useCallback(async (activeToken: string, preferredWs?: string) => {
    const [me, wsList] = await Promise.all([api.me(activeToken), api.listWorkspaces(activeToken)]);
    setUser(me);
    setWorkspaces(wsList);
    const chosen =
      (preferredWs && wsList.some((w) => w.id === preferredWs) ? preferredWs : wsList[0]?.id) ??
      null;
    setSelectedWsId(chosen);
    if (chosen) {
      const logs = await api.listAuditLogs(activeToken, chosen).catch(() => []);
      setAuditLogs(logs);
    } else {
      setAuditLogs([]);
    }
  }, []);

  useEffect(() => {
    void refreshSystemStatus();
    if (typeof window === "undefined") return;
    const savedEmail = window.localStorage.getItem("ai_harvest_last_email");
    if (savedEmail) setEmail(savedEmail);
    const saved = window.localStorage.getItem("ai_harvest_jwt");
    if (!saved) return;
    setToken(saved);
    void (async () => {
      try {
        await refreshAuthenticatedData(saved);
        // Slide the session token forward on startup when remember-me is active
        const refreshed = await api.refresh(saved).catch(() => null);
        if (refreshed?.access_token) {
          window.localStorage.setItem("ai_harvest_jwt", refreshed.access_token);
          setToken(refreshed.access_token);
        }
      } catch (err) {
        // Only clear saved session on a genuine 401 Unauthorized response;
        // never wipe credentials on transient network/backend startup errors.
        if (err instanceof ApiError && err.status === 401) {
          window.localStorage.removeItem("ai_harvest_jwt");
          setToken(null);
          setUser(null);
        }
      }
    })();
  }, [refreshSystemStatus, refreshAuthenticatedData]);

  // Live authenticated WebSocket event stream (/ws/v1/events)
  useEffect(() => {
    if (!token || !selectedWsId) {
      setWsConnected(false);
      return;
    }
    const wsBase =
      process.env.NEXT_PUBLIC_WS_BASE_URL?.replace(/\/$/, "") ??
      API_BASE_URL.replace(/^http/, "ws").replace(/\/api\/v1$/, "/ws/v1");
    const ws = new WebSocket(
      `${wsBase}/events?workspace_id=${encodeURIComponent(selectedWsId)}&token=${encodeURIComponent(token)}&last_event_seq=0`,
    );
    ws.onopen = () => setWsConnected(true);
    ws.onclose = () => setWsConnected(false);
    ws.onerror = () => setWsConnected(false);
    ws.onmessage = (evt) => {
      try {
        const msg = JSON.parse(evt.data);
        if (msg?.event_type && msg.event_type !== "ping") {
          setWsEventsCount((n) => n + 1);
        }
      } catch {
        // Ignore malformed frame
      }
    };
    return () => {
      ws.close();
    };
  }, [token, selectedWsId]);

  const handleAuthSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setAuthError(null);
    setAuthBusy(true);
    try {
      const res =
        authMode === "register"
          ? await api.register({
              email,
              display_name: displayName,
              password,
              organization_name: orgName,
              remember_me: rememberMe,
            })
          : await api.login({ email, password, remember_me: rememberMe });
      window.localStorage.setItem("ai_harvest_jwt", res.access_token);
      window.localStorage.setItem("ai_harvest_last_email", res.user.email);
      setToken(res.access_token);
      setPassword("");
      await refreshAuthenticatedData(res.access_token, res.default_workspace?.id);
      setActionMsg(`Authenticated as ${res.user.email}`);
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : "Authentication failed.");
    } finally {
      setAuthBusy(false);
    }
  };

  const handleLogout = async () => {
    if (token) {
      await api.logout(token).catch(() => undefined);
    }
    window.localStorage.removeItem("ai_harvest_jwt");
    setToken(null);
    setUser(null);
    setWorkspaces([]);
    setSelectedWsId(null);
    setAuditLogs([]);
    setActionMsg("Signed out and token revoked.");
  };

  const handleCreateWorkspace = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token || !newWsName.trim()) return;
    setActionMsg(null);
    try {
      const created = await api.createWorkspace(token, {
        name: newWsName.trim(),
        execution_mode: "approval_required",
        routing_mode: "auto",
        privacy_policy: "cloud_allowed",
      });
      setNewWsName("");
      await refreshAuthenticatedData(token, created.id);
      setActionMsg(`Created workspace "${created.name}".`);
    } catch (err) {
      setActionMsg(err instanceof Error ? err.message : "Failed to create workspace.");
    }
  };

  const handlePolicyUpdate = async (
    wsId: string,
    patch: { execution_mode?: string; routing_mode?: string; privacy_policy?: string },
  ) => {
    if (!token) return;
    try {
      await api.updatePolicy(token, wsId, patch);
      await refreshAuthenticatedData(token, wsId);
      setActionMsg("Workspace policy updated and recorded in audit log.");
    } catch (err) {
      setActionMsg(err instanceof Error ? err.message : "Policy update failed.");
    }
  };

  const activeSection = NAV_SECTIONS.find((s) => s.id === activeTab) ?? NAV_SECTIONS[0];
  const selectedWs = workspaces.find((w) => w.id === selectedWsId) ?? null;

  return (
    <div className="flex min-h-screen bg-obsidian text-gray-100">
      {/* Sidebar */}
      <aside className="flex w-64 shrink-0 flex-col border-r border-border bg-surface">
        <div className="flex items-center gap-3 border-b border-border px-5 py-4">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-sky-500/40 bg-sky-500/10 text-sky-300">
            <Layers className="h-4 w-4" />
          </div>
          <div>
            <div className="text-sm font-semibold tracking-wide text-white">AI HARVEST</div>
            <div className="text-[11px] text-gray-400">
              {health ? `v${health.version} · ${health.profile}` : "Connecting…"}
            </div>
          </div>
        </div>

        <nav className="flex-1 space-y-0.5 overflow-y-auto px-3 py-3">
          {NAV_SECTIONS.map((section) => {
            const Icon = ICON_MAP[section.id] ?? Activity;
            const isActive = section.id === activeTab;
            return (
              <button
                key={section.id}
                onClick={() => setActiveTab(section.id)}
                className={`flex w-full items-center justify-between rounded-lg px-3 py-2 text-left text-sm transition-colors ${
                  isActive
                    ? "bg-panel text-white"
                    : "text-gray-400 hover:bg-panel/60 hover:text-gray-200"
                }`}
              >
                <span className="flex items-center gap-2.5">
                  <Icon className="h-4 w-4 shrink-0" />
                  <span>{section.label}</span>
                </span>
              </button>
            );
          })}
        </nav>

        <div className="border-t border-border p-3 text-xs text-gray-400">
          {user ? (
            <div className="flex items-center justify-between gap-2">
              <div className="min-w-0">
                <div className="truncate font-medium text-gray-200">{user.display_name}</div>
                <div className="truncate text-[11px] text-gray-500">{user.email}</div>
              </div>
              <button
                onClick={handleLogout}
                title="Sign out"
                className="rounded-lg border border-border p-1.5 text-gray-400 hover:bg-panel hover:text-white"
              >
                <LogOut className="h-3.5 w-3.5" />
              </button>
            </div>
          ) : (
            <button
              onClick={() => setActiveTab("administration")}
              className="flex w-full items-center justify-center gap-2 rounded-lg border border-border bg-panel px-3 py-2 text-xs font-medium text-gray-200 hover:border-sky-500/50"
            >
              <KeyRound className="h-3.5 w-3.5" />
              Sign In / Bootstrap
            </button>
          )}
        </div>
      </aside>

      {/* Main Content */}
      <main className="flex-1 overflow-y-auto px-8 py-6">
        <header className="mb-6 flex flex-wrap items-center justify-between gap-4 border-b border-border pb-4">
          <div>
            <div className="flex items-center gap-3">
              <h1 className="text-xl font-semibold text-white">{activeSection.label}</h1>
              <span className="rounded-full border border-sky-500/40 bg-sky-500/10 px-2 py-0.5 text-[10px] font-medium uppercase tracking-wider text-sky-300">
                LIVE
              </span>
            </div>
            <p className="mt-1 text-sm text-gray-400">{activeSection.description}</p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {token && selectedWs && (
              <>
                <label className="flex items-center gap-1.5 rounded-lg border border-border bg-surface px-2 py-1 text-[11px] text-gray-400">
                  <span>Mode</span>
                  <select
                    aria-label="Execution Mode"
                    title="Controls autonomy & approval behavior (destructive/privileged actions always require approval)"
                    value={selectedWs.execution_mode}
                    onChange={(e) =>
                      void handlePolicyUpdate(selectedWs.id, { execution_mode: e.target.value })
                    }
                    className="bg-transparent font-medium text-sky-300 outline-none"
                  >
                    <option value="read_only" className="bg-panel text-white">Read Only</option>
                    <option value="approval_required" className="bg-panel text-white">Approval Required</option>
                    <option value="developer" className="bg-panel text-white">Developer</option>
                    <option value="local_only" className="bg-panel text-white">Local Only</option>
                    <option value="cloud_enabled" className="bg-panel text-white">Cloud Enabled</option>
                    <option value="auto" className="bg-panel text-white">Auto</option>
                    <option value="autonomous" className="bg-panel text-white">Autonomous</option>
                  </select>
                </label>
                <label className="flex items-center gap-1.5 rounded-lg border border-border bg-surface px-2 py-1 text-[11px] text-gray-400">
                  <span>Route</span>
                  <select
                    aria-label="Routing Mode"
                    title="Controls how AI HARVEST chooses models across providers"
                    value={selectedWs.routing_mode}
                    onChange={(e) =>
                      void handlePolicyUpdate(selectedWs.id, { routing_mode: e.target.value })
                    }
                    className="bg-transparent font-medium text-emerald-300 outline-none"
                  >
                    <option value="auto" className="bg-panel text-white">Auto</option>
                    <option value="manual" className="bg-panel text-white">Manual</option>
                    <option value="cost_optimised" className="bg-panel text-white">Cost Optimised</option>
                    <option value="performance_optimised" className="bg-panel text-white">Performance</option>
                    <option value="privacy_first" className="bg-panel text-white">Privacy First</option>
                    <option value="local_first" className="bg-panel text-white">Local First</option>
                    <option value="multi_model_collaboration" className="bg-panel text-white">Multi-Model Collab</option>
                  </select>
                </label>
                <label
                  className={`flex items-center gap-1.5 rounded-lg border px-2 py-1 text-[11px] ${
                    selectedWs.privacy_policy === "cloud_allowed"
                      ? "border-border bg-surface text-gray-400"
                      : "border-amber-500/60 bg-amber-500/10 text-amber-200"
                  }`}
                >
                  <span>Privacy</span>
                  <select
                    aria-label="Privacy Policy"
                    title="local_only and strict_no_external hard-block all cloud AI providers"
                    value={selectedWs.privacy_policy}
                    onChange={(e) =>
                      void handlePolicyUpdate(selectedWs.id, { privacy_policy: e.target.value })
                    }
                    className={`bg-transparent font-medium outline-none ${
                      selectedWs.privacy_policy === "cloud_allowed"
                        ? "text-gray-200"
                        : "text-amber-300"
                    }`}
                  >
                    <option value="cloud_allowed" className="bg-panel text-white">Cloud Allowed</option>
                    <option value="local_only" className="bg-panel text-white">Local Only</option>
                    <option value="strict_no_external" className="bg-panel text-white">Strict Local</option>
                  </select>
                </label>
              </>
            )}
            {token && selectedWsId && (
              <StatusBadge
                ok={wsConnected}
                label={wsConnected ? `WS Live (${wsEventsCount})` : "WS Offline"}
              />
            )}
            <StatusBadge
              ok={!statusError && health?.status === "ok"}
              label={statusError ? "Backend Offline" : health ? "API Online" : "Checking"}
            />
            <button
              onClick={() => void refreshSystemStatus()}
              disabled={loadingStatus}
              className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-surface px-3 py-1.5 text-xs text-gray-200 hover:bg-panel disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loadingStatus ? "animate-spin" : ""}`} />
              Refresh
            </button>
          </div>
        </header>

        {actionMsg && (
          <div className="mb-4 rounded-lg border border-sky-500/30 bg-sky-500/10 px-4 py-2.5 text-xs text-sky-200">
            {actionMsg}
          </div>
        )}

        {/* HOME VIEW — Live Telemetry & Readiness */}
        {activeTab === "home" && (
          <div className="space-y-6">
            {statusError && (
              <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 p-4 text-sm text-rose-200">
                Cannot reach FastAPI backend at <code>{API_BASE_URL}</code>: {statusError}
              </div>
            )}

            {resources && (
              <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
                <MeterCard
                  title="CPU Usage"
                  value={`${resources.cpu.usage_percent.toFixed(0)}%`}
                  subtitle={`${resources.cpu.physical_cores}C / ${resources.cpu.logical_cores}T · ${resources.os.machine}`}
                  percent={resources.cpu.usage_percent}
                  icon={Cpu}
                />
                <MeterCard
                  title="RAM Available"
                  value={`${(resources.memory.available_mib / 1024).toFixed(2)} GiB`}
                  subtitle={`${(resources.memory.used_mib / 1024).toFixed(2)} / ${(resources.memory.total_mib / 1024).toFixed(2)} GiB used`}
                  percent={resources.memory.usage_percent}
                  icon={MemoryStick}
                />
                <MeterCard
                  title="Swap Usage"
                  value={`${resources.swap.used_mib.toFixed(0)} MiB`}
                  subtitle={`${resources.swap.total_mib.toFixed(0)} MiB total swap`}
                  percent={resources.swap.usage_percent}
                  icon={Activity}
                />
                <MeterCard
                  title="Root Disk Free"
                  value={`${resources.disk.free_gib.toFixed(1)} GiB`}
                  subtitle={`${resources.disk.used_gib.toFixed(1)} / ${resources.disk.total_gib.toFixed(1)} GiB used`}
                  percent={resources.disk.usage_percent}
                  icon={HardDrive}
                />
              </div>
            )}

            <div className="grid gap-4 lg:grid-cols-2">
              <div className="rounded-xl border border-border bg-surface p-5">
                <h2 className="text-sm font-semibold text-white">Service Readiness Probes</h2>
                <div className="mt-4 space-y-3 text-sm">
                  <div className="flex items-center justify-between border-b border-border pb-2.5">
                    <span className="text-gray-300">Database ({readiness?.checks.database.dialect ?? "—"})</span>
                    <StatusBadge
                      ok={Boolean(readiness?.checks.database.ok)}
                      label={readiness?.checks.database.ok ? "Connected" : "Unavailable"}
                    />
                  </div>
                  <div className="flex items-center justify-between border-b border-border pb-2.5">
                    <span className="text-gray-300">Configured AI Providers</span>
                    <span className="text-xs text-gray-300">
                      {readiness?.checks.providers.configured_count ?? 0} enabled
                    </span>
                  </div>
                  <div className="flex items-center justify-between border-b border-border pb-2.5">
                    <span className="text-gray-300">Browser RAM Guard</span>
                    <StatusBadge
                      ok={Boolean(resources?.guards.can_launch_browser)}
                      label={
                        resources?.guards.can_launch_browser ? "Allowed" : "Low RAM — Blocked"
                      }
                    />
                  </div>
                  <div className="flex items-center justify-between">
                    <span className="text-gray-300">Local Model RAM Guard</span>
                    <StatusBadge
                      ok={Boolean(resources?.guards.can_launch_local_model)}
                      label={
                        resources?.guards.can_launch_local_model ? "Allowed" : "Low RAM — Blocked"
                      }
                    />
                  </div>
                </div>
              </div>

              <div className="rounded-xl border border-border bg-surface p-5">
                <h2 className="text-sm font-semibold text-white">Host Capabilities (Live Probe)</h2>
                <div className="mt-4 grid grid-cols-2 gap-2 text-xs">
                  {resources ? (
                    <>
                      <div className="rounded-lg bg-panel px-3 py-2 text-gray-300">
                        GPU Mode: <span className="font-mono text-white">{resources.gpu.mode}</span>
                      </div>
                      <div className="rounded-lg bg-panel px-3 py-2 text-gray-300">
                        Python: <span className="font-mono text-white">{resources.os.python_version}</span>
                      </div>
                      {Object.entries(resources.tools).map(([tool, present]) => (
                        <div
                          key={tool}
                          className="flex items-center justify-between rounded-lg bg-panel px-3 py-2 text-gray-300"
                        >
                          <span className="font-mono">{tool}</span>
                          <span className={present ? "text-emerald-400" : "text-gray-500"}>
                            {present ? "present" : "missing"}
                          </span>
                        </div>
                      ))}
                    </>
                  ) : (
                    <div className="col-span-2 text-gray-500">Waiting for live backend telemetry…</div>
                  )}
                </div>
              </div>
            </div>
          </div>
        )}

        {/* SETTINGS & ADMINISTRATION — Real Auth, Workspaces, Policies, Audit */}
        {(activeTab === "settings" || activeTab === "administration") && (
          <div className="space-y-6">
            {!user ? (
              <div className="max-w-md rounded-xl border border-border bg-surface p-6">
                <div className="mb-4 flex gap-2">
                  <button
                    onClick={() => setAuthMode("login")}
                    className={`rounded-lg px-3 py-1.5 text-xs font-medium ${
                      authMode === "login" ? "bg-sky-500/20 text-sky-300" : "bg-panel text-gray-400"
                    }`}
                  >
                    Sign In
                  </button>
                  <button
                    onClick={() => setAuthMode("register")}
                    className={`rounded-lg px-3 py-1.5 text-xs font-medium ${
                      authMode === "register"
                        ? "bg-sky-500/20 text-sky-300"
                        : "bg-panel text-gray-400"
                    }`}
                  >
                    Register Account
                  </button>
                </div>

                <form method="post" onSubmit={handleAuthSubmit} className="space-y-3">
                  {authMode === "register" && (
                    <>
                      <input
                        required
                        name="display_name"
                        autoComplete="name"
                        value={displayName}
                        onChange={(e) => setDisplayName(e.target.value)}
                        placeholder="Display Name"
                        className="w-full rounded-lg border border-border bg-panel px-3 py-2 text-sm text-white placeholder-gray-500"
                      />
                      <input
                        required
                        name="organization"
                        autoComplete="organization"
                        value={orgName}
                        onChange={(e) => setOrgName(e.target.value)}
                        placeholder="Organization Name"
                        className="w-full rounded-lg border border-border bg-panel px-3 py-2 text-sm text-white placeholder-gray-500"
                      />
                    </>
                  )}
                  <input
                    required
                    name="email"
                    type="email"
                    autoComplete="username email"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="Email address"
                    className="w-full rounded-lg border border-border bg-panel px-3 py-2 text-sm text-white placeholder-gray-500"
                  />
                  <input
                    required
                    name="password"
                    type="password"
                    autoComplete={authMode === "register" ? "new-password" : "current-password"}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="Password (min 8 chars for register)"
                    className="w-full rounded-lg border border-border bg-panel px-3 py-2 text-sm text-white placeholder-gray-500"
                  />
                  <label className="flex items-center gap-2 text-xs text-gray-400">
                    <input
                      type="checkbox"
                      checked={rememberMe}
                      onChange={(e) => setRememberMe(e.target.checked)}
                    />
                    Keep me signed in across sessions (30 days)
                  </label>
                  {authError && <p className="text-xs text-rose-400">{authError}</p>}
                  <button
                    type="submit"
                    disabled={authBusy}
                    className="w-full rounded-lg bg-sky-500 px-4 py-2 text-sm font-medium text-obsidian hover:bg-sky-400 disabled:opacity-50"
                  >
                    {authBusy ? "Processing…" : authMode === "register" ? "Create Account" : "Sign In"}
                  </button>
                </form>
              </div>
            ) : (
              <div className="grid gap-6 lg:grid-cols-2">
                <div className="space-y-4 rounded-xl border border-border bg-surface p-5">
                  <h2 className="text-sm font-semibold text-white">Isolated Workspaces</h2>
                  <div className="space-y-2">
                    {workspaces.map((ws) => (
                      <button
                        key={ws.id}
                        onClick={async () => {
                          setSelectedWsId(ws.id);
                          if (token) {
                            const logs = await api.listAuditLogs(token, ws.id).catch(() => []);
                            setAuditLogs(logs);
                          }
                        }}
                        className={`w-full rounded-lg border p-3 text-left text-xs transition-colors ${
                          ws.id === selectedWsId
                            ? "border-sky-500/50 bg-sky-500/10"
                            : "border-border bg-panel hover:border-gray-600"
                        }`}
                      >
                        <div className="flex items-center justify-between">
                          <span className="font-medium text-white">{ws.name}</span>
                          <span className="text-gray-400">{ws.role}</span>
                        </div>
                        <div className="mt-1 text-gray-400">
                          {ws.execution_mode} · {ws.routing_mode} · {ws.privacy_policy}
                        </div>
                      </button>
                    ))}
                  </div>

                  <form onSubmit={handleCreateWorkspace} className="flex gap-2 pt-2">
                    <input
                      value={newWsName}
                      onChange={(e) => setNewWsName(e.target.value)}
                      placeholder="New workspace name"
                      className="flex-1 rounded-lg border border-border bg-panel px-3 py-1.5 text-xs text-white placeholder-gray-500"
                    />
                    <button
                      type="submit"
                      className="rounded-lg border border-sky-500/40 bg-sky-500/15 px-3 py-1.5 text-xs font-medium text-sky-300 hover:bg-sky-500/25"
                    >
                      Create
                    </button>
                  </form>
                </div>

                {selectedWs && (
                  <div className="space-y-4 rounded-xl border border-border bg-surface p-5">
                    <h2 className="text-sm font-semibold text-white">
                      Policy Controls — {selectedWs.name}
                    </h2>
                    <div className="space-y-3 text-xs">
                      <label className="block">
                        <span className="mb-1 block text-gray-400">Execution Mode</span>
                        <select
                          value={selectedWs.execution_mode}
                          onChange={(e) =>
                            void handlePolicyUpdate(selectedWs.id, {
                              execution_mode: e.target.value,
                            })
                          }
                          className="w-full rounded-lg border border-border bg-panel px-3 py-2 text-white"
                        >
                          <option value="read_only">read_only</option>
                          <option value="approval_required">approval_required</option>
                          <option value="developer">developer</option>
                          <option value="local_only">local_only</option>
                          <option value="cloud_enabled">cloud_enabled</option>
                          <option value="auto">auto</option>
                          <option value="autonomous">autonomous</option>
                        </select>
                      </label>
                      <label className="block">
                        <span className="mb-1 block text-gray-400">Routing Mode</span>
                        <select
                          value={selectedWs.routing_mode}
                          onChange={(e) =>
                            void handlePolicyUpdate(selectedWs.id, { routing_mode: e.target.value })
                          }
                          className="w-full rounded-lg border border-border bg-panel px-3 py-2 text-white"
                        >
                          <option value="auto">auto</option>
                          <option value="manual">manual</option>
                          <option value="cost_optimised">cost_optimised</option>
                          <option value="performance_optimised">performance_optimised</option>
                          <option value="privacy_first">privacy_first</option>
                          <option value="local_first">local_first</option>
                          <option value="multi_model_collaboration">multi_model_collaboration</option>
                        </select>
                      </label>
                      <label className="block">
                        <span className="mb-1 block text-gray-400">Privacy Policy</span>
                        <select
                          value={selectedWs.privacy_policy}
                          onChange={(e) =>
                            void handlePolicyUpdate(selectedWs.id, {
                              privacy_policy: e.target.value,
                            })
                          }
                          className="w-full rounded-lg border border-border bg-panel px-3 py-2 text-white"
                        >
                          <option value="cloud_allowed">cloud_allowed</option>
                          <option value="local_only">local_only</option>
                          <option value="strict_no_external">strict_no_external</option>
                        </select>
                      </label>
                    </div>
                  </div>
                )}

                <div className="rounded-xl border border-border bg-surface p-5 lg:col-span-2">
                  <h2 className="mb-3 text-sm font-semibold text-white">
                    Immutable Audit Log ({auditLogs.length})
                  </h2>
                  <div className="overflow-x-auto">
                    <table className="w-full text-left text-xs">
                      <thead className="border-b border-border text-gray-400">
                        <tr>
                          <th className="py-2 pr-3">ID</th>
                          <th className="py-2 pr-3">Action</th>
                          <th className="py-2 pr-3">Decision</th>
                          <th className="py-2 pr-3">Risk</th>
                          <th className="py-2 pr-3">Status</th>
                          <th className="py-2">Timestamp</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-border/60 text-gray-300">
                        {auditLogs.length === 0 ? (
                          <tr>
                            <td colSpan={6} className="py-4 text-gray-500">
                              No audit events recorded for this workspace yet.
                            </td>
                          </tr>
                        ) : (
                          auditLogs.map((log) => (
                            <tr key={log.id}>
                              <td className="py-2 pr-3 font-mono text-gray-500">#{log.id}</td>
                              <td className="py-2 pr-3 font-mono text-white">{log.action}</td>
                              <td className="py-2 pr-3">{log.decision}</td>
                              <td className="py-2 pr-3">{log.risk_level}</td>
                              <td className="py-2 pr-3">{log.result_status}</td>
                              <td className="py-2 text-gray-400">
                                {new Date(log.created_at).toLocaleString()}
                              </td>
                            </tr>
                          ))
                        )}
                      </tbody>
                    </table>
                  </div>
                </div>
              </div>
            )}
          </div>
        )}

        {/* LIVE ENGINE PANELS (all 10 engine tabs wired to real FastAPI routes) */}
        {!["home", "settings", "administration"].includes(activeTab) && (
          <EnginePanels
            tab={activeTab}
            token={token}
            workspaceId={selectedWsId}
            executionMode={selectedWs?.execution_mode}
            routingMode={selectedWs?.routing_mode}
            privacyPolicy={selectedWs?.privacy_policy}
            onAllowCloud={
              selectedWs
                ? () => void handlePolicyUpdate(selectedWs.id, { privacy_policy: "cloud_allowed" })
                : undefined
            }
            onNotify={setActionMsg}
            onNavigateTab={setActiveTab}
          />
        )}
      </main>
    </div>
  );
}
