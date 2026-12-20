"use client";

import { useCallback, useEffect, useState } from "react";
import { requestJson } from "@/lib/api";

/* eslint-disable @typescript-eslint/no-explicit-any */

export function EnginePanels({
  tab,
  token,
  workspaceId,
  onNotify,
}: {
  tab: string;
  token: string | null;
  workspaceId: string | null;
  onNotify: (msg: string) => void;
}) {
  const [data, setData] = useState<any>(null);
  const [busy, setBusy] = useState(false);

  // Inputs
  const [provName, setProvName] = useState("");
  const [provType, setProvType] = useState("nvidia_nim");
  const [provUrl, setProvUrl] = useState("");
  const [provKey, setProvKey] = useState("");

  const [convId, setConvId] = useState<string | null>(null);
  const [messages, setMessages] = useState<any[]>([]);
  const [chatInput, setChatInput] = useState("");

  const [taskObjective, setTaskObjective] = useState("");
  const [termCmd, setTermCmd] = useState("echo AI_HARVEST_OK");
  const [termResult, setTermResult] = useState<any>(null);

  const [memQuery, setMemQuery] = useState("");
  const [memContent, setMemContent] = useState("");
  const [memType, setMemType] = useState("knowledge");
  const [ingestUrl, setIngestUrl] = useState("");

  const [projName, setProjName] = useState("");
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
        setData(await requestJson(`/agents?workspace_id=${workspaceId}`, {}, token));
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
        const convs: any[] = await requestJson(`/conversations?workspace_id=${workspaceId}`, {}, token);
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
        <div className="flex items-center gap-2">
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
          <span className="text-xs text-gray-500">
            Active: {convId ? convId.slice(0, 8) : "none"}
          </span>
        </div>

        <div className="max-h-96 space-y-3 overflow-y-auto rounded-xl border border-border bg-surface p-4">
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
              </div>
            ))
          )}
        </div>

        <form
          onSubmit={async (e) => {
            e.preventDefault();
            if (!chatInput.trim()) return;
            setBusy(true);
            try {
              let targetId = convId;
              if (!targetId) {
                const c: any = await requestJson(
                  "/conversations",
                  { method: "POST", body: JSON.stringify({ workspace_id: workspaceId, title: chatInput.slice(0, 48) }) },
                  token,
                );
                targetId = c.id;
                setConvId(targetId);
              }
              const res: any = await requestJson(
                `/conversations/${targetId}/messages`,
                { method: "POST", body: JSON.stringify({ content: chatInput }) },
                token,
              );
              setChatInput("");
              onNotify(`Routed to ${res.assistant_message.model_key} (${res.assistant_message.latency_ms}ms)`);
              setMessages(await requestJson(`/conversations/${targetId}/messages`, {}, token));
            } catch (err) {
              onNotify(err instanceof Error ? err.message : "Message failed.");
            } finally {
              setBusy(false);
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
          <button disabled={busy} className="rounded-lg bg-sky-500 px-4 py-2 text-sm font-medium text-obsidian disabled:opacity-50">
            {busy ? "Sending…" : "Send"}
          </button>
        </form>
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
          <h3 className="mb-3 text-sm font-semibold text-white">Providers ({providers.length})</h3>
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
                  </div>
                </div>
              ))
            )}
          </div>
        </div>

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
    const agents: any[] = Array.isArray(data) ? data : [];
    return (
      <div className="grid gap-3 md:grid-cols-2">
        {agents.map((a) => (
          <div key={a.role} className="rounded-xl border border-border bg-surface p-4 text-xs">
            <div className="flex items-center justify-between">
              <span className="text-sm font-semibold text-white">{a.display_name}</span>
              <span className="rounded bg-panel px-2 py-0.5 font-mono text-[10px] text-gray-400">{a.default_max_risk}</span>
            </div>
            <p className="mt-1.5 text-gray-400">{a.responsibility}</p>
            <div className="mt-2 text-gray-500">Tools: {a.allowed_tools.join(", ")}</div>
          </div>
        ))}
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
      <div className="grid gap-4 lg:grid-cols-2">
        <pre className="overflow-x-auto rounded-xl border border-border bg-surface p-4 text-xs text-gray-200">
          {JSON.stringify(data?.browser ?? {}, null, 2)}
        </pre>
        <pre className="overflow-x-auto rounded-xl border border-border bg-surface p-4 text-xs text-gray-200">
          {JSON.stringify(data?.desktop ?? {}, null, 2)}
        </pre>
      </div>
    );
  }

  if (tab === "terminal") {
    return (
      <div className="space-y-4">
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
          <button className="rounded-lg bg-sky-500 px-4 py-2 text-sm font-medium text-obsidian">Run</button>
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
            <div key={p.id} className="rounded-lg border border-border bg-surface p-3">
              <div className="font-semibold text-white">{p.name}</div>
              <div className="font-mono text-gray-500">{p.root_path}</div>
            </div>
          ))}
        </div>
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
