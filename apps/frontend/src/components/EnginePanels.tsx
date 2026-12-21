"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  AgentSessionsAndCliPanel,
  DesktopScreenshotPanel,
  InteractivePtyTerminal,
} from "@/components/Part32Panels";
import { requestJson } from "@/lib/api";

/* eslint-disable @typescript-eslint/no-explicit-any */

export function EnginePanels({
  tab,
  token,
  workspaceId,
  executionMode,
  routingMode,
  privacyPolicy,
  onAllowCloud,
  onNotify,
  onNavigateTab,
}: {
  tab: string;
  token: string | null;
  workspaceId: string | null;
  executionMode?: string;
  routingMode?: string;
  privacyPolicy?: string;
  onAllowCloud?: () => void;
  onNotify: (msg: string) => void;
  onNavigateTab?: (tabId: string) => void;
}) {
  const [data, setData] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [sending, setSending] = useState(false);
  const [elapsedSec, setElapsedSec] = useState(0);
  const [chatError, setChatError] = useState<string | null>(null);
  const chatScrollRef = useRef<HTMLDivElement | null>(null);

  // Inputs
  const [provName, setProvName] = useState("");
  const [provType, setProvType] = useState("nvidia_nim");
  const [provUrl, setProvUrl] = useState("");
  const [provKey, setProvKey] = useState("");

  const [convId, setConvId] = useState<string | null>(null);
  const [messages, setMessages] = useState<any[]>([]);
  const [chatInput, setChatInput] = useState("");
  const [enableTools, setEnableTools] = useState(true);

  const [taskObjective, setTaskObjective] = useState("");
  const [termCmd, setTermCmd] = useState("echo AI_HARVEST_OK");
  const [termResult, setTermResult] = useState<any>(null);

  const [memQuery, setMemQuery] = useState("");
  const [memContent, setMemContent] = useState("");
  const [memType, setMemType] = useState("knowledge");
  const [ingestUrl, setIngestUrl] = useState("");

  const [projName, setProjName] = useState("");
  const [selectedProjId, setSelectedProjId] = useState<string | null>(null);
  const [projInspect, setProjInspect] = useState<any>(null);
  const [projFilePath, setProjFilePath] = useState("README.md");
  const [projFileContent, setProjFileContent] = useState("");
  const [projDiff, setProjDiff] = useState<string | null>(null);

  const [browserUrl, setBrowserUrl] = useState("https://example.com");
  const [browserShot, setBrowserShot] = useState(false);
  const [browserResult, setBrowserResult] = useState<any>(null);
  const [visualSnap, setVisualSnap] = useState<any>(null);
  const [clipText, setClipText] = useState("");

  const [selectedModelKey, setSelectedModelKey] = useState<string>("");
  const [availableModels, setAvailableModels] = useState<any[]>([]);
  const [collabSecondModel, setCollabSecondModel] = useState<string>("");
  const [collabMode, setCollabMode] = useState<"parallel" | "sequential_review">("parallel");
  const [collabResult, setCollabResult] = useState<any>(null);

  const [routePrompt, setRoutePrompt] = useState("");
  const [routeResult, setRouteResult] = useState<any>(null);

  const [integProvider, setIntegProvider] = useState("github");
  const [integDisplay, setIntegDisplay] = useState("GitHub");
  const [integToken, setIntegToken] = useState("");

  const load = useCallback(async () => {
    if (!token || !workspaceId) return;
    setBusy(true);
    try {
      if (tab === "models") {
        const [providers, models] = await Promise.all([
          requestJson(`/providers?workspace_id=${workspaceId}`, {}, token),
          requestJson(`/models?workspace_id=${workspaceId}`, {}, token),
        ]);
        setData({ providers, models });
      } else if (tab === "agents") {
        const [agents, cliAgents, tools] = await Promise.all([
          requestJson(`/agents?workspace_id=${workspaceId}`, {}, token),
          requestJson("/cli-agents", {}, token),
          requestJson("/tools", {}, token),
        ]);
        setData({ agents, cliAgents, tools });
      } else if (tab === "tasks") {
        const [tasks, approvals] = await Promise.all([
          requestJson(`/tasks?workspace_id=${workspaceId}`, {}, token),
          requestJson(`/approvals?workspace_id=${workspaceId}`, {}, token),
        ]);
        setData({ tasks, approvals });
      } else if (tab === "browser") {
        const [browser, desktop] = await Promise.all([
          requestJson("/browser/status", {}, token),
          requestJson("/desktop/capabilities", {}, token),
        ]);
        setData({ browser, desktop });
      } else if (tab === "projects") {
        setData(await requestJson(`/projects?workspace_id=${workspaceId}`, {}, token));
      } else if (tab === "knowledge") {
        const [memories, sources] = await Promise.all([
          requestJson(`/memory/search?workspace_id=${workspaceId}&q=${encodeURIComponent(memQuery)}`, {}, token),
          requestJson(`/knowledge/sources?workspace_id=${workspaceId}`, {}, token),
        ]);
        setData({ memories, sources });
      } else if (tab === "integrations") {
        setData(await requestJson(`/integrations?workspace_id=${workspaceId}`, {}, token));
      } else if (tab === "analytics") {
        setData(await requestJson(`/analytics/summary?workspace_id=${workspaceId}`, {}, token));
      } else if (tab === "workspace") {
        const [convs, models] = await Promise.all([
          requestJson<any[]>(`/conversations?workspace_id=${workspaceId}`, {}, token),
          requestJson<any[]>(`/models?workspace_id=${workspaceId}`, {}, token),
        ]);
        setAvailableModels(models);
        setData({ convs });
        const chosen = convId && convs.some((c) => c.id === convId) ? convId : convs[0]?.id ?? null;
        if (chosen) {
          setConvId(chosen);
          setMessages(await requestJson(`/conversations/${chosen}/messages`, {}, token));
        }
      }
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Failed to load panel data.");
    } finally {
      setBusy(false);
    }
  }, [tab, token, workspaceId, memQuery, convId, onNotify]);

  useEffect(() => {
    setData(null);
    void load();
  }, [load]);

  // Live elapsed timer & smooth auto-scroll during chat/tool execution
  useEffect(() => {
    if (!sending) {
      setElapsedSec(0);
      return;
    }
    const start = Date.now();
    const id = window.setInterval(() => {
      setElapsedSec((Date.now() - start) / 1000);
    }, 200);
    return () => window.clearInterval(id);
  }, [sending]);

  useEffect(() => {
    if (tab === "workspace" && chatScrollRef.current) {
      chatScrollRef.current.scrollTop = chatScrollRef.current.scrollHeight;
    }
  }, [messages, sending, tab]);

  if (!token || !workspaceId) {
    return (
      <div className="rounded-xl border border-border bg-surface p-6 text-sm text-gray-300">
        Sign in under <strong>Administration</strong> to access live workspace engines.
      </div>
    );
  }

  if (tab === "workspace") {
    return (
      <div className="space-y-4">
        <div className="flex flex-wrap items-center gap-3">
          <button
            onClick={async () => {
              const c: any = await requestJson(
                "/conversations",
                { method: "POST", body: JSON.stringify({ workspace_id: workspaceId, title: "Workspace Session" }) },
                token,
              );
              setConvId(c.id);
              setMessages([]);
              await load();
            }}
            className="rounded-lg border border-sky-500/40 bg-sky-500/15 px-3 py-1.5 text-xs text-sky-300"
          >
            New Conversation
          </button>
          <label className="flex items-center gap-1.5 text-xs text-gray-300">
            <input
              type="checkbox"
              checked={enableTools}
              onChange={(e) => setEnableTools(e.target.checked)}
            />
            Agent tools (Terminal &amp; Browser)
          </label>
          <select
            value={selectedModelKey}
            onChange={(e) => setSelectedModelKey(e.target.value)}
            className="rounded-lg border border-border bg-panel px-2.5 py-1.5 text-xs text-gray-200"
          >
            <option value="">Auto Router</option>
            {availableModels.map((m) => (
              <option key={m.id} value={m.model_key}>
                {m.model_key}
              </option>
            ))}
          </select>
          <select
            value={collabSecondModel}
            onChange={(e) => setCollabSecondModel(e.target.value)}
            className="rounded-lg border border-border bg-panel px-2.5 py-1.5 text-xs text-gray-200"
          >
            <option value="">Single Model</option>
            {availableModels.map((m) => (
              <option key={m.id} value={m.model_key}>
                + Compare: {m.model_key}
              </option>
            ))}
          </select>
          {collabSecondModel && (
            <select
              value={collabMode}
              onChange={(e) => setCollabMode(e.target.value as "parallel" | "sequential_review")}
              className="rounded-lg border border-border bg-panel px-2 py-1.5 text-xs text-gray-200"
            >
              <option value="parallel">Parallel</option>
              <option value="sequential_review">Sequential Review</option>
            </select>
          )}
          <span className="text-xs text-gray-500">
            Active: {convId ? convId.slice(0, 8) : "none"}
            {executionMode ? ` · ${executionMode}` : ""}
            {routingMode ? ` · ${routingMode}` : ""}
          </span>
        </div>

        {privacyPolicy && privacyPolicy !== "cloud_allowed" && (
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-500/50 bg-amber-500/10 px-4 py-2.5 text-xs text-amber-200">
            <span>
              Privacy policy is <strong>{privacyPolicy}</strong> — all cloud AI models (like NVIDIA
              NIM) are blocked. Switch to <strong>Cloud Allowed</strong> or start a local Ollama
              model.
            </span>
            {onAllowCloud && (
              <button
                type="button"
                onClick={onAllowCloud}
                className="rounded border border-amber-400/60 bg-amber-500/20 px-2.5 py-1 font-medium text-amber-100 hover:bg-amber-500/30"
              >
                Switch to Cloud Allowed
              </button>
            )}
          </div>
        )}
        {chatError && (
          <div className="rounded-xl border border-rose-500/50 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-200">
            <strong>Error:</strong> {chatError}
          </div>
        )}
        <div
          ref={chatScrollRef}
          className="max-h-[28rem] space-y-3 overflow-y-auto rounded-xl border border-border bg-surface p-4"
        >
          {messages.length === 0 ? (
            <div className="text-xs text-gray-500">No messages yet. Start a conversation with a configured provider.</div>
          ) : (
            messages.map((m) => (
              <div
                key={m.id}
                className={`rounded-lg p-3 text-sm ${m.role === "user" ? "ml-12 bg-sky-500/10 text-sky-100" : "mr-12 bg-panel text-gray-200"}`}
              >
                <div className="mb-1 flex items-center justify-between text-[11px] text-gray-400">
                  <span className="uppercase">{m.role}</span>
                  {m.model_key && <span>{m.model_key} · {m.latency_ms ?? 0}ms</span>}
                </div>
                <div className="whitespace-pre-wrap">{m.content}</div>
                {Array.isArray(m.routing?.tool_trace) && m.routing.tool_trace.length > 0 && (
                  <div className="mt-2 space-y-1.5 border-t border-border/70 pt-2 text-[11px]">
                    {m.routing.tool_trace.map((t: any, idx: number) => (
                      <div key={idx} className="rounded border border-border bg-surface p-2 font-mono">
                        <div className="flex items-center justify-between">
                          <span className="text-sky-300">
                            {t.tool}({JSON.stringify(t.args)})
                          </span>
                          <span
                            className={
                              t.status === "ok"
                                ? "text-emerald-400"
                                : t.status === "approval_required"
                                  ? "text-amber-300"
                                  : "text-rose-400"
                            }
                          >
                            {t.status} · {t.summary}
                          </span>
                        </div>
                        {t.data?.stdout ? (
                          <pre className="mt-1 max-h-32 overflow-auto rounded bg-obsidian p-1.5 text-[10px] text-emerald-200">
                            {String(t.data.stdout).slice(0, 1200)}
                          </pre>
                        ) : null}
                        {t.data?.stderr ? (
                          <pre className="mt-1 max-h-24 overflow-auto rounded bg-obsidian p-1.5 text-[10px] text-rose-300">
                            stderr: {String(t.data.stderr).slice(0, 800)}
                          </pre>
                        ) : null}
                        {t.tool === "terminal.exec" && !t.data?.stdout && !t.data?.stderr && t.status !== "approval_required" ? (
                          <div className="mt-1 text-[10px] text-gray-500">
                            (command exited {t.data?.exit_code ?? "?"} with no stdout/stderr output)
                          </div>
                        ) : null}
                        {t.tool === "terminal.exec" && onNavigateTab ? (
                          <button
                            type="button"
                            onClick={() => onNavigateTab("terminal")}
                            className="mt-1.5 rounded border border-border px-2 py-0.5 text-[10px] text-gray-300 hover:border-sky-500/50"
                          >
                            Open Interactive Terminal →
                          </button>
                        ) : null}
                        {t.tool === "browser.navigate" && t.data?.url ? (
                          <div className="mt-2 space-y-2 rounded border border-border bg-obsidian p-2">
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <a
                                href={t.data.url}
                                target="_blank"
                                rel="noreferrer"
                                className="truncate font-sans text-xs font-medium text-sky-300 hover:underline"
                              >
                                {t.data.title || t.data.url} ↗
                              </a>
                              {onNavigateTab ? (
                                <button
                                  type="button"
                                  onClick={() => {
                                    setBrowserUrl(String(t.data.url));
                                    onNavigateTab("browser");
                                  }}
                                  className="rounded border border-emerald-500/40 bg-emerald-500/10 px-2 py-0.5 text-[10px] text-emerald-300"
                                >
                                  Open in Browser Tab →
                                </button>
                              ) : null}
                            </div>
                            {t.data.text_preview ? (
                              <div className="max-h-20 overflow-y-auto font-sans text-[11px] text-gray-400">
                                {String(t.data.text_preview).slice(0, 400)}
                              </div>
                            ) : null}
                            {t.data.screenshot_data_url ? (
                              /* eslint-disable-next-line @next/next/no-img-element */
                              <img
                                src={t.data.screenshot_data_url}
                                alt={t.data.title || "Browser result"}
                                className="w-full rounded border border-border"
                              />
                            ) : null}
                          </div>
                        ) : null}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            ))
          )}
          {sending && (
            <div className="mr-12 flex items-center gap-2 rounded-lg bg-panel px-3 py-2.5 text-xs text-sky-300">
              <span className="h-2 w-2 animate-pulse rounded-full bg-sky-400" />
              <span>Working (thinking &amp; executing tools)… {elapsedSec.toFixed(1)}s</span>
            </div>
          )}
        </div>

        <form
          onSubmit={async (e) => {
            e.preventDefault();
            const text = chatInput.trim();
            if (!text || sending) return;
            setChatError(null);
            // Optimistically clear input and render user bubble IMMEDIATELY (0ms perceived lag)
            setChatInput("");
            const tempId = `tmp_${Date.now()}`;
            setMessages((prev) => [
              ...prev,
              { id: tempId, role: "user", content: text },
            ]);
            setSending(true);
            try {
              let targetId = convId;
              if (!targetId) {
                const c: any = await requestJson(
                  "/conversations",
                  { method: "POST", body: JSON.stringify({ workspace_id: workspaceId, title: text.slice(0, 48) }) },
                  token,
                );
                targetId = c.id;
                setConvId(targetId);
              }
              if (collabSecondModel && selectedModelKey) {
                const col: any = await requestJson(
                  "/collab/compare",
                  {
                    method: "POST",
                    body: JSON.stringify({
                      workspace_id: workspaceId,
                      prompt: text,
                      model_keys: [selectedModelKey, collabSecondModel],
                      mode: collabMode,
                    }),
                  },
                  token,
                );
                setCollabResult(col);
                onNotify(`Multi-model ${collabMode} completed (${col.responses.length} models).`);
                return;
              }
              const res: any = await requestJson(
                `/conversations/${targetId}/messages`,
                {
                  method: "POST",
                  body: JSON.stringify({
                    content: text,
                    enable_tools: enableTools,
                    routing_mode: selectedModelKey ? "manual" : routingMode || undefined,
                    preferred_model_key: selectedModelKey || undefined,
                  }),
                },
                token,
              );
              const toolCount = res.assistant_message.routing?.tool_trace?.length ?? 0;
              onNotify(
                `Routed to ${res.assistant_message.model_key} (${res.assistant_message.latency_ms}ms${toolCount ? ` · ${toolCount} tool run(s)` : ""})`,
              );
              setMessages(await requestJson(`/conversations/${targetId}/messages`, {}, token));
            } catch (err) {
              const msg = err instanceof Error ? err.message : "Message failed.";
              setMessages((prev) => prev.filter((m) => m.id !== tempId));
              setChatInput(text);
              setChatError(msg);
              onNotify(msg);
            } finally {
              setSending(false);
            }
          }}
          className="flex gap-2"
        >
          <input
            value={chatInput}
            onChange={(e) => setChatInput(e.target.value)}
            placeholder="Send instruction through Intelligence + Model Router…"
            className="flex-1 rounded-lg border border-border bg-panel px-3 py-2 text-sm text-white"
          />
          <button disabled={sending} className="rounded-lg bg-sky-500 px-4 py-2 text-sm font-medium text-obsidian disabled:opacity-50">
            {sending ? "Working…" : "Send"}
          </button>
        </form>
        {collabResult && (
          <div className="space-y-3">
            {collabResult.synthesis && (
              <div className="rounded-xl border border-emerald-500/40 bg-emerald-500/10 p-4 text-xs">
                <div className="mb-1 flex items-center justify-between text-emerald-300">
                  <span className="font-semibold">Unified Synthesis ({collabResult.synthesis.model_key})</span>
                  <span>{collabResult.synthesis.latency_ms}ms</span>
                </div>
                <div className="whitespace-pre-wrap text-gray-100">
                  {collabResult.synthesis.ok
                    ? collabResult.synthesis.content
                    : `Error: ${collabResult.synthesis.error}`}
                </div>
              </div>
            )}
            <div className="grid gap-3 md:grid-cols-2">
              {collabResult.responses.map((r: any, idx: number) => (
                <div key={idx} className="rounded-xl border border-border bg-surface p-3 text-xs">
                  <div className="mb-1 flex items-center justify-between text-gray-400">
                    <span className="font-mono text-sky-300">{r.model_key}</span>
                    <span>{r.role ?? collabResult.mode} · {r.latency_ms}ms</span>
                  </div>
                  <div className="whitespace-pre-wrap text-gray-200">
                    {r.ok ? r.content : `Error: ${r.error}`}
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    );
  }

  if (tab === "models") {
    const providers: any[] = data?.providers ?? [];
    const models: any[] = data?.models ?? [];
    return (
      <div className="space-y-6">
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            try {
              await requestJson(
                "/providers",
                {
                  method: "POST",
                  body: JSON.stringify({
                    workspace_id: workspaceId,
                    name: provName,
                    provider_type: provType,
                    base_url: provUrl || undefined,
                    api_key: provKey || undefined,
                  }),
                },
                token,
              );
              setProvName("");
              setProvUrl("");
              setProvKey("");
              onNotify("Provider registered with encrypted vault credential.");
              await load();
            } catch (err) {
              onNotify(err instanceof Error ? err.message : "Failed to register provider.");
            }
          }}
          className="grid gap-2 rounded-xl border border-border bg-surface p-4 md:grid-cols-5"
        >
          <input required value={provName} onChange={(e) => setProvName(e.target.value)} placeholder="Provider name" className="rounded-lg border border-border bg-panel px-3 py-2 text-xs text-white" />
          <select value={provType} onChange={(e) => setProvType(e.target.value)} className="rounded-lg border border-border bg-panel px-3 py-2 text-xs text-white">
            <option value="nvidia_nim">nvidia_nim</option>
            <option value="openai">openai</option>
            <option value="gemini">gemini</option>
            <option value="anthropic">anthropic</option>
            <option value="deepseek">deepseek</option>
            <option value="mistral">mistral</option>
            <option value="ollama">ollama</option>
            <option value="llama_cpp">llama_cpp</option>
            <option value="vllm">vllm</option>
            <option value="custom_http">custom_http</option>
          </select>
          <input value={provUrl} onChange={(e) => setProvUrl(e.target.value)} placeholder="Base URL (optional)" className="rounded-lg border border-border bg-panel px-3 py-2 text-xs text-white" />
          <input type="password" value={provKey} onChange={(e) => setProvKey(e.target.value)} placeholder="API key (encrypted)" className="rounded-lg border border-border bg-panel px-3 py-2 text-xs text-white" />
          <button className="rounded-lg bg-sky-500 px-3 py-2 text-xs font-medium text-obsidian">Register</button>
        </form>

        <div className="rounded-xl border border-border bg-surface p-4">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-semibold text-white">Providers ({providers.length})</h3>
            <div className="flex gap-2">
              <button
                onClick={async () => {
                  try {
                    const r: any = await requestJson(
                      `/providers/import-env?workspace_id=${workspaceId}`,
                      { method: "POST" },
                      token,
                    );
                    onNotify(
                      `Imported: ${r.imported.join(", ") || "none"} (skipped existing: ${r.skipped_existing.join(", ") || "none"})`,
                    );
                    await load();
                  } catch (err) {
                    onNotify(err instanceof Error ? err.message : "Env import failed.");
                  }
                }}
                className="rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-2.5 py-1 text-xs text-emerald-300"
              >
                Import from .env
              </button>
            </div>
          </div>
          <div className="space-y-2 text-xs">
            {providers.length === 0 ? (
              <div className="text-gray-500">No providers registered yet.</div>
            ) : (
              providers.map((p) => (
                <div key={p.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-panel px-3 py-2">
                  <div>
                    <span className="font-medium text-white">{p.name}</span>{" "}
                    <span className="text-gray-400">({p.provider_type} · {p.locality} · {p.health_status})</span>
                    {p.credential_hint && <span className="ml-2 font-mono text-gray-500">{p.credential_hint}</span>}
                  </div>
                  <div className="flex gap-2">
                    <button
                      onClick={async () => {
                        const r: any = await requestJson(`/providers/${p.id}/test`, { method: "POST" }, token);
                        onNotify(`${p.name}: ${r.message}`);
                        await load();
                      }}
                      className="rounded border border-border px-2 py-1 text-gray-200 hover:bg-surface"
                    >
                      Test
                    </button>
                    <button
                      onClick={async () => {
                        try {
                          const r: any = await requestJson(`/providers/${p.id}/discover`, { method: "POST" }, token);
                          onNotify(`Discovered ${r.discovered_count} models (+${r.added} new).`);
                          await load();
                        } catch (err) {
                          onNotify(err instanceof Error ? err.message : "Discover failed.");
                        }
                      }}
                      className="rounded border border-sky-500/40 px-2 py-1 text-sky-300"
                    >
                      Discover
                    </button>
                    <button
                      onClick={async () => {
                        await requestJson(`/providers/${p.id}`, { method: "DELETE" }, token);
                        onNotify(`Deleted provider "${p.name}".`);
                        await load();
                      }}
                      className="rounded border border-rose-500/40 px-2 py-1 text-rose-300"
                    >
                      Delete
                    </button>
                  </div>
                </div>
              ))
            )}
          </div>
        </div>

        <form
          onSubmit={async (e) => {
            e.preventDefault();
            if (!routePrompt.trim()) return;
            try {
              const r = await requestJson(
                "/models/route/preview",
                {
                  method: "POST",
                  body: JSON.stringify({ workspace_id: workspaceId, instruction: routePrompt }),
                },
                token,
              );
              setRouteResult(r);
            } catch (err) {
              onNotify(err instanceof Error ? err.message : "Routing preview failed.");
            }
          }}
          className="space-y-2 rounded-xl border border-border bg-surface p-4 text-xs"
        >
          <div className="font-semibold text-white">Routing Decision Preview</div>
          <div className="flex gap-2">
            <input
              value={routePrompt}
              onChange={(e) => setRoutePrompt(e.target.value)}
              placeholder="Test how ModelRouter selects a model for a prompt…"
              className="flex-1 rounded-lg border border-border bg-panel px-3 py-2 text-white"
            />
            <button className="rounded-lg border border-sky-500/40 px-3 py-2 text-sky-300">
              Preview Route
            </button>
          </div>
          {routeResult && (
            <pre className="overflow-x-auto rounded bg-panel p-2 text-[11px] text-gray-300">
              {JSON.stringify(routeResult, null, 2)}
            </pre>
          )}
        </form>

        <div className="rounded-xl border border-border bg-surface p-4">
          <h3 className="mb-3 text-sm font-semibold text-white">Model Catalog ({models.length})</h3>
          <div className="max-h-72 overflow-y-auto text-xs">
            {models.length === 0 ? (
              <div className="text-gray-500">Run Discover on a connected provider to populate models.</div>
            ) : (
              <table className="w-full text-left">
                <thead className="border-b border-border text-gray-400">
                  <tr>
                    <th className="py-1.5 pr-3">Model</th>
                    <th className="py-1.5 pr-3">Provider</th>
                    <th className="py-1.5 pr-3">Locality</th>
                    <th className="py-1.5 pr-3">Context</th>
                    <th className="py-1.5">Flags</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/50 text-gray-300">
                  {models.map((m) => (
                    <tr key={m.id}>
                      <td className="py-1.5 pr-3 font-mono text-white">{m.model_key}</td>
                      <td className="py-1.5 pr-3">{m.provider_name}</td>
                      <td className="py-1.5 pr-3">{m.locality}</td>
                      <td className="py-1.5 pr-3">{m.context_window}</td>
                      <td className="py-1.5 text-gray-400">
                        {[m.is_reasoning && "reasoning", m.is_coding && "coding", m.supports_tools && "tools"].filter(Boolean).join(", ") || "text"}
                        {m.locality === "local" && (
                          <button
                            onClick={async () => {
                              const r: any = await requestJson(`/models/${m.id}/unload`, { method: "POST" }, token);
                              onNotify(`Unload ${m.model_key}: ${r.unloaded}`);
                            }}
                            className="ml-2 rounded border border-border px-1.5 py-0.5 text-[10px] text-gray-300"
                          >
                            Unload
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </div>
      </div>
    );
  }

  if (tab === "agents") {
    const agents: any[] = data?.agents ?? [];
    const cliAgents: any[] = data?.cliAgents ?? [];
    const tools: any[] = data?.tools ?? [];
    return (
      <div className="space-y-6">
        <div className="grid gap-3 md:grid-cols-2">
          {agents.map((a) => (
            <div key={a.role} className="rounded-xl border border-border bg-surface p-4 text-xs">
              <div className="flex items-center justify-between">
                <span className="text-sm font-semibold text-white">{a.display_name}</span>
                <div className="flex items-center gap-2">
                  <span className="rounded bg-panel px-2 py-0.5 font-mono text-[10px] text-gray-400">{a.default_max_risk}</span>
                  <button
                    onClick={async () => {
                      await requestJson(
                        `/agents/${a.role}?workspace_id=${workspaceId}`,
                        { method: "PATCH", body: JSON.stringify({ is_enabled: !a.is_enabled }) },
                        token,
                      );
                      await load();
                    }}
                    className={`rounded border px-2 py-0.5 text-[10px] ${
                      a.is_enabled
                        ? "border-emerald-500/40 text-emerald-300"
                        : "border-border text-gray-500"
                    }`}
                  >
                    {a.is_enabled ? "enabled" : "disabled"}
                  </button>
                </div>
              </div>
              <p className="mt-1.5 text-gray-400">{a.responsibility}</p>
              <div className="mt-2 text-gray-500">Tools: {a.allowed_tools.join(", ")}</div>
            </div>
          ))}
        </div>

        <div className="rounded-xl border border-border bg-surface p-4 text-xs">
          <h3 className="mb-3 text-sm font-semibold text-white">External Native CLI Agent Backends</h3>
          <div className="grid gap-2 md:grid-cols-3">
            {cliAgents.map((c) => (
              <div key={c.id} className="rounded-lg bg-panel p-3">
                <div className="flex items-center justify-between">
                  <span className="font-medium text-white">{c.display_name}</span>
                  <span className={c.installed ? "text-emerald-400" : "text-gray-500"}>
                    {c.status}
                  </span>
                </div>
                <div className="mt-1 truncate font-mono text-[10px] text-gray-400">
                  {c.executable_path ?? c.description}
                </div>
              </div>
            ))}
          </div>
        </div>

        <div className="rounded-xl border border-border bg-surface p-4 text-xs">
          <h3 className="mb-3 text-sm font-semibold text-white">Shared Tool Registry ({tools.length})</h3>
          <div className="grid gap-2 md:grid-cols-2">
            {tools.map((t) => (
              <div key={t.name} className="rounded-lg bg-panel p-2.5">
                <div className="flex items-center justify-between">
                  <span className="font-mono text-sky-300">{t.name}</span>
                  <span className="text-[10px] text-gray-400">{t.category} · {t.risk_level}</span>
                </div>
                <div className="mt-1 text-gray-400">{t.description}</div>
              </div>
            ))}
          </div>
        </div>

        <AgentSessionsAndCliPanel
          token={token}
          workspaceId={workspaceId}
          cliAgents={cliAgents}
          onNotify={onNotify}
        />
      </div>
    );
  }

  if (tab === "tasks") {
    const tasks: any[] = data?.tasks ?? [];
    const approvals: any[] = data?.approvals ?? [];
    return (
      <div className="space-y-6">
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            if (!taskObjective.trim()) return;
            await requestJson("/tasks", { method: "POST", body: JSON.stringify({ workspace_id: workspaceId, objective: taskObjective }) }, token);
            setTaskObjective("");
            onNotify("Task classified and planned.");
            await load();
          }}
          className="flex gap-2"
        >
          <input value={taskObjective} onChange={(e) => setTaskObjective(e.target.value)} placeholder="Describe task objective to classify & plan…" className="flex-1 rounded-lg border border-border bg-panel px-3 py-2 text-sm text-white" />
          <button className="rounded-lg bg-sky-500 px-4 py-2 text-sm font-medium text-obsidian">Plan Task</button>
        </form>

        <div className="space-y-2">
          {tasks.length === 0 ? (
            <div className="text-xs text-gray-500">No tasks created yet.</div>
          ) : (
            tasks.map((t) => (
              <div key={t.id} className="rounded-xl border border-border bg-surface p-4 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <div>
                    <span className="font-semibold text-white">{t.title}</span>{" "}
                    <span className="text-gray-400">Class {t.task_class} · {t.state} · {t.steps?.length ?? 0} steps</span>
                  </div>
                  <div className="flex gap-2">
                    {t.state === "PLANNED" && (
                      <button
                        onClick={async () => {
                          await requestJson(`/tasks/${t.id}/execute`, { method: "POST" }, token);
                          onNotify(`Executed task ${t.title}`);
                          await load();
                        }}
                        className="rounded border border-emerald-500/40 px-2 py-1 text-emerald-300"
                      >
                        Execute
                      </button>
                    )}
                    {!["COMPLETED", "CANCELLED", "FAILED"].includes(t.state) && (
                      <button
                        onClick={async () => {
                          await requestJson(`/tasks/${t.id}/cancel`, { method: "POST" }, token);
                          await load();
                        }}
                        className="rounded border border-rose-500/40 px-2 py-1 text-rose-300"
                      >
                        Cancel
                      </button>
                    )}
                  </div>
                </div>
              </div>
            ))
          )}
        </div>

        <div className="rounded-xl border border-border bg-surface p-4 text-xs">
          <h3 className="mb-2 text-sm font-semibold text-white">Approval Queue ({approvals.length})</h3>
          {approvals.length === 0 ? (
            <div className="text-gray-500">No approval requests.</div>
          ) : (
            approvals.map((ap) => (
              <div key={ap.id} className="mb-2 flex items-center justify-between rounded-lg bg-panel px-3 py-2">
                <div>
                  <span className="font-mono text-white">{ap.action}</span> · {ap.resource} ({ap.risk_level}) · <strong>{ap.status}</strong>
                </div>
                {ap.status === "pending" && (
                  <div className="flex gap-2">
                    <button onClick={async () => { await requestJson(`/approvals/${ap.id}/decision`, { method: "POST", body: JSON.stringify({ decision: "approve_once" }) }, token); await load(); }} className="rounded border border-emerald-500/40 px-2 py-1 text-emerald-300">Approve</button>
                    <button onClick={async () => { await requestJson(`/approvals/${ap.id}/decision`, { method: "POST", body: JSON.stringify({ decision: "deny" }) }, token); await load(); }} className="rounded border border-rose-500/40 px-2 py-1 text-rose-300">Deny</button>
                  </div>
                )}
              </div>
            ))
          )}
        </div>
      </div>
    );
  }

  if (tab === "browser") {
    return (
      <div className="space-y-4">
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            setBusy(true);
            try {
              const r = await requestJson(
                "/browser/navigate",
                {
                  method: "POST",
                  body: JSON.stringify({
                    workspace_id: workspaceId,
                    url: browserUrl,
                    take_screenshot: browserShot,
                  }),
                },
                token,
              );
              setBrowserResult(r);
              onNotify(`Loaded ${browserUrl}`);
            } catch (err) {
              onNotify(err instanceof Error ? err.message : "Browser navigation failed.");
            } finally {
              setBusy(false);
            }
          }}
          className="flex flex-wrap items-center gap-2 rounded-xl border border-border bg-surface p-4 text-xs"
        >
          <input
            value={browserUrl}
            onChange={(e) => setBrowserUrl(e.target.value)}
            placeholder="https://example.com"
            className="flex-1 rounded-lg border border-border bg-panel px-3 py-2 text-white"
          />
          <label className="flex items-center gap-1.5 text-gray-300">
            <input
              type="checkbox"
              checked={browserShot}
              onChange={(e) => setBrowserShot(e.target.checked)}
            />
            Screenshot
          </label>
          <button
            disabled={busy}
            className="rounded-lg bg-sky-500 px-4 py-2 font-medium text-obsidian disabled:opacity-50"
          >
            {busy ? "Loading…" : "One-Shot Extract"}
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={async () => {
              setBusy(true);
              try {
                const snap: any = await requestJson(
                  "/browser/session/open",
                  { method: "POST", body: JSON.stringify({ workspace_id: workspaceId, url: browserUrl }) },
                  token,
                );
                setVisualSnap(snap);
                onNotify(`Visual Chromium opened: ${snap.title}`);
              } catch (err) {
                onNotify(err instanceof Error ? err.message : "Failed to open visual session.");
              } finally {
                setBusy(false);
              }
            }}
            className="rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-3 py-2 font-medium text-emerald-300"
          >
            Open Live Viewport
          </button>
        </form>

        {visualSnap && (
          <div className="space-y-3 rounded-xl border border-border bg-surface p-4 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="truncate font-mono text-sky-300">
                {visualSnap.title} — {visualSnap.url}
              </div>
              <div className="flex gap-1.5">
                {(["back", "reload", "screenshot"] as const).map((act) => (
                  <button
                    key={act}
                    onClick={async () => {
                      const s = await requestJson(
                        "/browser/session/action",
                        { method: "POST", body: JSON.stringify({ workspace_id: workspaceId, action: act }) },
                        token,
                      );
                      setVisualSnap(s);
                    }}
                    className="rounded border border-border px-2 py-1 text-gray-200"
                  >
                    {act}
                  </button>
                ))}
                <button
                  onClick={async () => {
                    const s = await requestJson(
                      "/browser/session/action",
                      { method: "POST", body: JSON.stringify({ workspace_id: workspaceId, action: "scroll", value: "down" }) },
                      token,
                    );
                    setVisualSnap(s);
                  }}
                  className="rounded border border-border px-2 py-1 text-gray-200"
                >
                  scroll ↓
                </button>
                <button
                  onClick={async () => {
                    await requestJson("/browser/session/close", { method: "POST" }, token);
                    setVisualSnap(null);
                    onNotify("Visual Chromium session closed; RAM freed.");
                  }}
                  className="rounded border border-rose-500/40 px-2 py-1 text-rose-300"
                >
                  Close Session
                </button>
              </div>
            </div>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src={visualSnap.screenshot_data_url}
              alt="Live Chromium viewport"
              className="w-full rounded-lg border border-border"
            />
            {Array.isArray(visualSnap.elements) && visualSnap.elements.length > 0 && (
              <div className="flex flex-wrap gap-1.5">
                {visualSnap.elements.slice(0, 12).map((el: any, i: number) => (
                  <button
                    key={i}
                    onClick={async () => {
                      try {
                        const s = await requestJson(
                          "/browser/session/action",
                          {
                            method: "POST",
                            body: JSON.stringify({
                              workspace_id: workspaceId,
                              action: "click",
                              selector: el.selector,
                            }),
                          },
                          token,
                        );
                        setVisualSnap(s);
                      } catch (err) {
                        onNotify(err instanceof Error ? err.message : "Click failed.");
                      }
                    }}
                    className="rounded border border-border bg-panel px-2 py-1 text-[10px] text-gray-300 hover:border-sky-500/50"
                  >
                    {el.tag}: {el.label || el.selector}
                  </button>
                ))}
              </div>
            )}
          </div>
        )}

        {browserResult && (
          <pre className="overflow-x-auto rounded-xl border border-border bg-surface p-4 text-xs text-gray-200">
            {JSON.stringify(browserResult, null, 2)}
          </pre>
        )}

        <form
          onSubmit={async (e) => {
            e.preventDefault();
            if (!clipText.trim()) return;
            const r: any = await requestJson(
              "/desktop/clipboard",
              { method: "POST", body: JSON.stringify({ workspace_id: workspaceId, text: clipText }) },
              token,
            );
            onNotify(r.message);
            setClipText("");
          }}
          className="flex gap-2 rounded-xl border border-border bg-surface p-4 text-xs"
        >
          <input
            value={clipText}
            onChange={(e) => setClipText(e.target.value)}
            placeholder="Text to copy to Wayland clipboard (wl-copy)…"
            className="flex-1 rounded-lg border border-border bg-panel px-3 py-2 text-white"
          />
          <button className="rounded-lg border border-border px-3 py-2 text-gray-200">Copy</button>
        </form>

        <DesktopScreenshotPanel token={token} workspaceId={workspaceId} onNotify={onNotify} />

        <div className="grid gap-4 lg:grid-cols-2">
          <pre className="overflow-x-auto rounded-xl border border-border bg-surface p-4 text-xs text-gray-200">
            {JSON.stringify(data?.browser ?? {}, null, 2)}
          </pre>
          <pre className="overflow-x-auto rounded-xl border border-border bg-surface p-4 text-xs text-gray-200">
            {JSON.stringify(data?.desktop ?? {}, null, 2)}
          </pre>
        </div>
      </div>
    );
  }

  if (tab === "terminal") {
    return (
      <div className="space-y-4">
        <InteractivePtyTerminal token={token} workspaceId={workspaceId} />
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            try {
              const r = await requestJson(
                "/terminal/exec",
                { method: "POST", body: JSON.stringify({ workspace_id: workspaceId, command: termCmd }) },
                token,
              );
              setTermResult(r);
            } catch (err) {
              onNotify(err instanceof Error ? err.message : "Command rejected.");
            }
          }}
          className="flex gap-2"
        >
          <input value={termCmd} onChange={(e) => setTermCmd(e.target.value)} className="flex-1 rounded-lg border border-border bg-panel px-3 py-2 font-mono text-sm text-white" />
          <button className="rounded-lg bg-sky-500 px-4 py-2 text-sm font-medium text-obsidian">Run (Policy-Gated)</button>
        </form>
        {termResult && (
          <pre className="overflow-x-auto rounded-xl border border-border bg-surface p-4 font-mono text-xs text-gray-200">
            {JSON.stringify(termResult, null, 2)}
          </pre>
        )}
      </div>
    );
  }

  if (tab === "projects") {
    const projects: any[] = Array.isArray(data) ? data : [];
    return (
      <div className="space-y-4">
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            if (!projName.trim()) return;
            await requestJson("/projects", { method: "POST", body: JSON.stringify({ workspace_id: workspaceId, name: projName }) }, token);
            setProjName("");
            await load();
          }}
          className="flex gap-2"
        >
          <input value={projName} onChange={(e) => setProjName(e.target.value)} placeholder="New workspace project name" className="flex-1 rounded-lg border border-border bg-panel px-3 py-2 text-sm text-white" />
          <button className="rounded-lg bg-sky-500 px-4 py-2 text-sm font-medium text-obsidian">Create Project</button>
        </form>
        <div className="space-y-2 text-xs">
          {projects.map((p) => (
            <div key={p.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-surface p-3">
              <div>
                <div className="font-semibold text-white">{p.name}</div>
                <div className="font-mono text-gray-500">{p.root_path}</div>
              </div>
              <button
                onClick={async () => {
                  setSelectedProjId(p.id);
                  setProjInspect(await requestJson(`/projects/${p.id}/inspect`, {}, token));
                }}
                className="rounded border border-sky-500/40 px-2.5 py-1 text-sky-300"
              >
                Inspect
              </button>
            </div>
          ))}
        </div>
        {selectedProjId && (
          <div className="space-y-3 rounded-xl border border-border bg-surface p-4 text-xs">
            <div className="font-semibold text-white">
              Project Files ({projInspect?.file_count_sampled ?? 0})
            </div>
            <div className="flex gap-2">
              <input
                value={projFilePath}
                onChange={(e) => setProjFilePath(e.target.value)}
                placeholder="Relative file path (e.g. README.md)"
                className="flex-1 rounded-lg border border-border bg-panel px-3 py-1.5 font-mono text-white"
              />
              <button
                onClick={async () => {
                  try {
                    const r: any = await requestJson(
                      `/projects/${selectedProjId}/files?rel_path=${encodeURIComponent(projFilePath)}`,
                      {},
                      token,
                    );
                    setProjFileContent(r.content);
                    onNotify(`Loaded ${projFilePath} (${r.size_bytes} bytes)`);
                  } catch (err) {
                    onNotify(err instanceof Error ? err.message : "File read failed.");
                  }
                }}
                className="rounded border border-border px-3 py-1.5 text-gray-200"
              >
                Load
              </button>
              <button
                onClick={async () => {
                  try {
                    const r: any = await requestJson(
                      `/projects/${selectedProjId}/diff?rel_path=${encodeURIComponent(projFilePath)}`,
                      {},
                      token,
                    );
                    setProjDiff(r.has_backup ? (r.diff || "(No changes from latest backup)") : "No backup yet — save the file once to create a backup.");
                  } catch (err) {
                    onNotify(err instanceof Error ? err.message : "Diff failed.");
                  }
                }}
                className="rounded border border-amber-500/40 px-3 py-1.5 text-amber-300"
              >
                Diff
              </button>
              <button
                onClick={async () => {
                  try {
                    const r: any = await requestJson(
                      `/projects/${selectedProjId}/files`,
                      {
                        method: "POST",
                        body: JSON.stringify({ rel_path: projFilePath, content: projFileContent }),
                      },
                      token,
                    );
                    onNotify(`Saved ${projFilePath} (backup: ${r.backup_path ? "yes" : "new file"})`);
                    setProjInspect(await requestJson(`/projects/${selectedProjId}/inspect`, {}, token));
                  } catch (err) {
                    onNotify(err instanceof Error ? err.message : "File write failed.");
                  }
                }}
                className="rounded bg-sky-500 px-3 py-1.5 font-medium text-obsidian"
              >
                Save w/ Backup
              </button>
            </div>
            <textarea
              rows={8}
              value={projFileContent}
              onChange={(e) => setProjFileContent(e.target.value)}
              className="w-full rounded-lg border border-border bg-panel p-3 font-mono text-xs text-gray-100"
            />
            {projDiff && (
              <pre className="max-h-60 overflow-auto rounded-lg border border-border bg-obsidian p-3 font-mono text-[11px] text-gray-300">
                {projDiff}
              </pre>
            )}
          </div>
        )}
      </div>
    );
  }

  if (tab === "knowledge") {
    const memories: any[] = data?.memories ?? [];
    const sources: any[] = data?.sources ?? [];
    return (
      <div className="space-y-5 text-xs">
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            if (!memContent.trim()) return;
            await requestJson("/memory", { method: "POST", body: JSON.stringify({ workspace_id: workspaceId, memory_type: memType, content: memContent }) }, token);
            setMemContent("");
            await load();
          }}
          className="flex flex-wrap gap-2"
        >
          <select value={memType} onChange={(e) => setMemType(e.target.value)} className="rounded-lg border border-border bg-panel px-3 py-2 text-white">
            <option value="knowledge">knowledge</option>
            <option value="project">project</option>
            <option value="user_preference">user_preference</option>
            <option value="task">task</option>
            <option value="conversation">conversation</option>
            <option value="execution_history">execution_history</option>
            <option value="agent_context">agent_context</option>
          </select>
          <input value={memContent} onChange={(e) => setMemContent(e.target.value)} placeholder="Store workspace memory…" className="flex-1 rounded-lg border border-border bg-panel px-3 py-2 text-white" />
          <button className="rounded-lg bg-sky-500 px-3 py-2 font-medium text-obsidian">Save Memory</button>
        </form>

        <form
          onSubmit={async (e) => {
            e.preventDefault();
            try {
              await requestJson("/knowledge/ingest", { method: "POST", body: JSON.stringify({ workspace_id: workspaceId, url: ingestUrl }) }, token);
              setIngestUrl("");
              onNotify("URL fetched, extracted, hashed, and citation-verified.");
              await load();
            } catch (err) {
              onNotify(err instanceof Error ? err.message : "Ingestion blocked/failed.");
            }
          }}
          className="flex gap-2"
        >
          <input value={ingestUrl} onChange={(e) => setIngestUrl(e.target.value)} placeholder="https://… (SSRF-guarded URL ingest)" className="flex-1 rounded-lg border border-border bg-panel px-3 py-2 text-white" />
          <button className="rounded-lg border border-sky-500/40 px-3 py-2 text-sky-300">Ingest Source</button>
          <label className="cursor-pointer rounded-lg border border-emerald-500/40 px-3 py-2 text-emerald-300">
            Upload PDF
            <input
              type="file"
              accept="application/pdf"
              className="hidden"
              onChange={async (e) => {
                const file = e.target.files?.[0];
                if (!file) return;
                const buf = await file.arrayBuffer();
                const bytes = new Uint8Array(buf);
                let binary = "";
                for (let i = 0; i < bytes.byteLength; i++) binary += String.fromCharCode(bytes[i]);
                try {
                  const r: any = await requestJson(
                    "/knowledge/ingest-pdf",
                    {
                      method: "POST",
                      body: JSON.stringify({
                        workspace_id: workspaceId,
                        filename: file.name,
                        content_base64: btoa(binary),
                      }),
                    },
                    token,
                  );
                  onNotify(`Indexed PDF "${r.title}" (${r.pages} pages).`);
                  await load();
                } catch (err) {
                  onNotify(err instanceof Error ? err.message : "PDF ingest failed.");
                }
              }}
            />
          </label>
        </form>

        <div className="grid gap-4 lg:grid-cols-2">
          <div className="rounded-xl border border-border bg-surface p-4">
            <div className="mb-2 flex items-center gap-2">
              <span className="font-semibold text-white">Memories ({memories.length})</span>
              <input value={memQuery} onChange={(e) => setMemQuery(e.target.value)} placeholder="Search…" className="ml-auto rounded border border-border bg-panel px-2 py-1 text-white" />
            </div>
            {memories.map((m) => (
              <div key={m.id} className="mb-2 rounded bg-panel p-2 text-gray-300">
                <div className="text-[10px] text-sky-300">{m.memory_type} · score {m.relevance_score}</div>
                {m.content}
              </div>
            ))}
          </div>
          <div className="rounded-xl border border-border bg-surface p-4">
            <div className="mb-2 font-semibold text-white">Cited Sources ({sources.length})</div>
            {sources.map((s) => (
              <div key={s.id} className="mb-2 rounded bg-panel p-2 text-gray-300">
                <div className="font-medium text-white">{s.title}</div>
                <div className="truncate text-[10px] text-gray-500">{s.source_url}</div>
              </div>
            ))}
          </div>
        </div>
      </div>
    );
  }

  if (tab === "integrations") {
    const items: any[] = Array.isArray(data) ? data : [];
    return (
      <div className="space-y-4 text-xs">
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            await requestJson("/integrations", { method: "POST", body: JSON.stringify({ workspace_id: workspaceId, provider: integProvider, display_name: integDisplay, token: integToken || undefined }) }, token);
            setIntegToken("");
            await load();
          }}
          className="grid gap-2 rounded-xl border border-border bg-surface p-4 md:grid-cols-4"
        >
          <select value={integProvider} onChange={(e) => setIntegProvider(e.target.value)} className="rounded-lg border border-border bg-panel px-3 py-2 text-white">
            <option value="github">github</option>
            <option value="email_smtp">email_smtp</option>
            <option value="google_calendar">google_calendar</option>
            <option value="slack">slack</option>
            <option value="s3_storage">s3_storage</option>
          </select>
          <input value={integDisplay} onChange={(e) => setIntegDisplay(e.target.value)} placeholder="Display name" className="rounded-lg border border-border bg-panel px-3 py-2 text-white" />
          <input type="password" value={integToken} onChange={(e) => setIntegToken(e.target.value)} placeholder="Token (optional, encrypted)" className="rounded-lg border border-border bg-panel px-3 py-2 text-white" />
          <button className="rounded-lg bg-sky-500 px-3 py-2 font-medium text-obsidian">Save Connector</button>
        </form>
        {items.map((c) => (
          <div key={c.id} className="flex items-center justify-between rounded-lg border border-border bg-surface px-4 py-3">
            <div><strong className="text-white">{c.display_name}</strong> ({c.provider}) · {c.status}</div>
            <button onClick={async () => { const r: any = await requestJson(`/integrations/${c.id}/test`, { method: "POST" }, token); onNotify(r.message); await load(); }} className="rounded border border-border px-2 py-1 text-gray-200">Test</button>
          </div>
        ))}
      </div>
    );
  }

  if (tab === "analytics") {
    return (
      <pre className="overflow-x-auto rounded-xl border border-border bg-surface p-4 font-mono text-xs text-gray-200">
        {JSON.stringify(data ?? {}, null, 2)}
      </pre>
    );
  }

  return null;
}
