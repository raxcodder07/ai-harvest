"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { API_BASE_URL, requestJson } from "@/lib/api";

/* eslint-disable @typescript-eslint/no-explicit-any */

export function InteractivePtyTerminal({
  token,
  workspaceId,
}: {
  token: string;
  workspaceId: string;
}) {
  const [connected, setConnected] = useState(false);
  const [output, setOutput] = useState("");
  const [cmd, setCmd] = useState("");
  const [status, setStatus] = useState("disconnected");
  const wsRef = useRef<WebSocket | null>(null);
  const outRef = useRef<HTMLPreElement | null>(null);

  useEffect(() => {
    if (outRef.current) {
      outRef.current.scrollTop = outRef.current.scrollHeight;
    }
  }, [output]);

  useEffect(() => {
    return () => {
      wsRef.current?.close();
    };
  }, []);

  const connect = () => {
    if (wsRef.current) wsRef.current.close();
    const wsBase =
      process.env.NEXT_PUBLIC_WS_BASE_URL?.replace(/\/$/, "") ??
      API_BASE_URL.replace(/^http/, "ws").replace(/\/api\/v1$/, "/ws/v1");
    const ws = new WebSocket(
      `${wsBase}/terminal?workspace_id=${encodeURIComponent(workspaceId)}&token=${encodeURIComponent(token)}`,
    );
    wsRef.current = ws;
    setStatus("connecting…");
    ws.onopen = () => {
      setConnected(true);
      setStatus("connected");
    };
    ws.onmessage = (evt) => {
      try {
        const msg = JSON.parse(evt.data);
        if (msg.type === "ready") {
          setOutput((prev) => `${prev}[PTY ready @ ${msg.cwd}]\n`);
        } else if (msg.type === "output") {
          setOutput((prev) => (prev + String(msg.data)).slice(-20000));
        }
      } catch {
        // ignore
      }
    };
    ws.onclose = (ev) => {
      setConnected(false);
      setStatus(ev.code === 4403 ? "denied (read_only or unauthorized)" : "disconnected");
    };
    ws.onerror = () => setStatus("error");
  };

  const sendRaw = (data: string) => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: "input", data }));
    }
  };

  return (
    <div className="space-y-3 rounded-xl border border-border bg-surface p-4 text-xs">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="font-semibold text-white">
          Live Interactive PTY Terminal{" "}
          <span className={connected ? "text-emerald-400" : "text-gray-500"}>({status})</span>
        </div>
        <div className="flex gap-2">
          {!connected ? (
            <button
              onClick={connect}
              className="rounded border border-emerald-500/40 bg-emerald-500/10 px-2.5 py-1 text-emerald-300"
            >
              Connect PTY
            </button>
          ) : (
            <>
              <button
                onClick={() =>
                  wsRef.current?.send(JSON.stringify({ type: "signal", name: "SIGINT" }))
                }
                className="rounded border border-amber-500/40 px-2 py-1 text-amber-300"
              >
                Ctrl+C
              </button>
              <button
                onClick={() => {
                  wsRef.current?.send(JSON.stringify({ type: "close" }));
                  wsRef.current?.close();
                }}
                className="rounded border border-rose-500/40 px-2 py-1 text-rose-300"
              >
                Disconnect
              </button>
            </>
          )}
          <button
            onClick={() => setOutput("")}
            className="rounded border border-border px-2 py-1 text-gray-300"
          >
            Clear
          </button>
        </div>
      </div>

      <pre
        ref={outRef}
        className="h-64 overflow-y-auto whitespace-pre-wrap rounded-lg border border-border bg-obsidian p-3 font-mono text-[11px] text-emerald-200"
      >
        {output || "Click 'Connect PTY' to open a real workspace-jailed bash session."}
      </pre>

      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (!connected) return;
          sendRaw(`${cmd}\n`);
          setCmd("");
        }}
        className="flex gap-2"
      >
        <input
          value={cmd}
          onChange={(e) => setCmd(e.target.value)}
          disabled={!connected}
          placeholder={connected ? "Type shell input and press Enter…" : "Connect PTY first"}
          className="flex-1 rounded-lg border border-border bg-panel px-3 py-1.5 font-mono text-white disabled:opacity-50"
        />
        <button
          disabled={!connected}
          className="rounded-lg bg-sky-500 px-3 py-1.5 font-medium text-obsidian disabled:opacity-50"
        >
          Send
        </button>
      </form>
    </div>
  );
}

export function DesktopScreenshotPanel({
  token,
  workspaceId,
  onNotify,
}: {
  token: string;
  workspaceId: string;
  onNotify: (msg: string) => void;
}) {
  const [shot, setShot] = useState<any>(null);
  const [busy, setBusy] = useState(false);

  return (
    <div className="space-y-3 rounded-xl border border-border bg-surface p-4 text-xs">
      <div className="flex items-center justify-between">
        <span className="font-semibold text-white">GNOME Wayland Desktop Screenshot</span>
        <button
          disabled={busy}
          onClick={async () => {
            setBusy(true);
            try {
              const r: any = await requestJson(
                `/desktop/screenshot?workspace_id=${workspaceId}`,
                { method: "POST" },
                token,
              );
              setShot(r);
              onNotify(r.ok ? "Desktop screenshot captured." : `${r.error_code}: ${r.message}`);
            } catch (err) {
              onNotify(err instanceof Error ? err.message : "Screenshot attempt failed.");
            } finally {
              setBusy(false);
            }
          }}
          className="rounded border border-sky-500/40 px-3 py-1 text-sky-300 disabled:opacity-50"
        >
          {busy ? "Capturing…" : "Attempt Capture"}
        </button>
      </div>
      {shot && shot.ok && (
        /* eslint-disable-next-line @next/next/no-img-element */
        <img src={shot.screenshot_data_url} alt="Desktop" className="w-full rounded border border-border" />
      )}
      {shot && !shot.ok && (
        <div className="rounded bg-panel p-2.5 text-amber-200">
          <strong>{shot.error_code}</strong>: {shot.message}
          {shot.details && <div className="mt-1 font-mono text-[10px] text-gray-400">{shot.details}</div>}
        </div>
      )}
    </div>
  );
}

export function AgentSessionsAndCliPanel({
  token,
  workspaceId,
  cliAgents,
  onNotify,
}: {
  token: string;
  workspaceId: string;
  cliAgents: any[];
  onNotify: (msg: string) => void;
}) {
  const [sessions, setSessions] = useState<any[]>([]);
  const [models, setModels] = useState<any[]>([]);
  const [name, setName] = useState("");
  const [role, setRole] = useState("developer");
  const [modelKey, setModelKey] = useState("");
  const [sysPrompt, setSysPrompt] = useState("");
  const [inputs, setInputs] = useState<Record<string, string>>({});
  const [cliId, setCliId] = useState("claude");
  const [cliPrompt, setCliPrompt] = useState("");
  const [cliOut, setCliOut] = useState<any>(null);

  const loadAll = useCallback(async () => {
    const [s, m] = await Promise.all([
      requestJson<any[]>(`/agent-sessions?workspace_id=${workspaceId}`, {}, token),
      requestJson<any[]>(`/models?workspace_id=${workspaceId}`, {}, token),
    ]);
    setSessions(s);
    setModels(m);
  }, [workspaceId, token]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  return (
    <div className="space-y-6 text-xs">
      {/* Multi-Agent Side-by-Side Sessions */}
      <div className="space-y-3 rounded-xl border border-border bg-surface p-4">
        <h3 className="text-sm font-semibold text-white">
          Independent Multi-Agent Sessions ({sessions.length})
        </h3>
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            if (!name.trim()) return;
            await requestJson(
              "/agent-sessions",
              {
                method: "POST",
                body: JSON.stringify({
                  workspace_id: workspaceId,
                  name,
                  agent_role: role,
                  model_key: modelKey || null,
                  system_instructions: sysPrompt,
                }),
              },
              token,
            );
            setName("");
            setSysPrompt("");
            onNotify("Created independent agent session.");
            await loadAll();
          }}
          className="grid gap-2 md:grid-cols-5"
        >
          <input
            required
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="Session name"
            className="rounded border border-border bg-panel px-2.5 py-1.5 text-white"
          />
          <select
            value={role}
            onChange={(e) => setRole(e.target.value)}
            className="rounded border border-border bg-panel px-2.5 py-1.5 text-white"
          >
            <option value="developer">developer</option>
            <option value="research">research</option>
            <option value="browser">browser</option>
            <option value="terminal">terminal</option>
            <option value="security">security</option>
            <option value="testing">testing</option>
          </select>
          <select
            value={modelKey}
            onChange={(e) => setModelKey(e.target.value)}
            className="rounded border border-border bg-panel px-2.5 py-1.5 text-white"
          >
            <option value="">Auto Router</option>
            {models.map((m) => (
              <option key={m.id} value={m.model_key}>
                {m.model_key}
              </option>
            ))}
          </select>
          <input
            value={sysPrompt}
            onChange={(e) => setSysPrompt(e.target.value)}
            placeholder="Instructions (optional)"
            className="rounded border border-border bg-panel px-2.5 py-1.5 text-white"
          />
          <button className="rounded bg-sky-500 px-3 py-1.5 font-medium text-obsidian">
            Spawn Session
          </button>
        </form>

        <div className="grid gap-3 md:grid-cols-2">
          {sessions.map((s) => (
            <div key={s.id} className="space-y-2 rounded-lg border border-border bg-panel p-3">
              <div className="flex items-center justify-between">
                <div>
                  <span className="font-semibold text-white">{s.name}</span>{" "}
                  <span className="text-gray-400">({s.agent_role} · {s.model_key})</span>
                </div>
                <button
                  onClick={async () => {
                    await requestJson(`/agent-sessions/${s.id}`, { method: "DELETE" }, token);
                    await loadAll();
                  }}
                  className="text-rose-400 hover:underline"
                >
                  Delete
                </button>
              </div>
              <div className="max-h-40 space-y-1 overflow-y-auto rounded bg-obsidian p-2">
                {s.messages.length === 0 ? (
                  <div className="text-gray-500">No turns yet.</div>
                ) : (
                  s.messages.map((m: any) => (
                    <div key={m.id} className={m.role === "user" ? "text-sky-200" : "text-gray-200"}>
                      <span className="uppercase text-gray-500">{m.role}: </span>
                      {m.content}
                    </div>
                  ))
                )}
              </div>
              <form
                onSubmit={async (e) => {
                  e.preventDefault();
                  const p = (inputs[s.id] ?? "").trim();
                  if (!p) return;
                  const r: any = await requestJson(
                    `/agent-sessions/${s.id}/run`,
                    { method: "POST", body: JSON.stringify({ prompt: p }) },
                    token,
                  );
                  setInputs((prev) => ({ ...prev, [s.id]: "" }));
                  onNotify(`${s.name} replied via ${r.model_key} (${r.latency_ms}ms)`);
                  await loadAll();
                }}
                className="flex gap-1.5"
              >
                <input
                  value={inputs[s.id] ?? ""}
                  onChange={(e) => setInputs((prev) => ({ ...prev, [s.id]: e.target.value }))}
                  placeholder={`Message ${s.name}…`}
                  className="flex-1 rounded border border-border bg-surface px-2 py-1 text-white"
                />
                <button className="rounded bg-sky-500 px-2.5 py-1 font-medium text-obsidian">
                  Run
                </button>
              </form>
            </div>
          ))}
        </div>
      </div>

      {/* External CLI Agent Runner */}
      <div className="space-y-3 rounded-xl border border-border bg-surface p-4">
        <h3 className="text-sm font-semibold text-white">Launch External CLI Agent (Policy-Gated)</h3>
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            if (!cliPrompt.trim()) return;
            try {
              const r = await requestJson(
                "/cli-agents/run",
                {
                  method: "POST",
                  body: JSON.stringify({
                    workspace_id: workspaceId,
                    agent_id: cliId,
                    prompt: cliPrompt,
                  }),
                },
                token,
              );
              setCliOut(r);
              onNotify(`CLI agent '${cliId}' completed.`);
            } catch (err) {
              onNotify(err instanceof Error ? err.message : "CLI run failed.");
            }
          }}
          className="flex flex-wrap gap-2"
        >
          <select
            value={cliId}
            onChange={(e) => setCliId(e.target.value)}
            className="rounded border border-border bg-panel px-2.5 py-1.5 text-white"
          >
            {cliAgents
              .filter((c) => c.installed)
              .map((c) => (
                <option key={c.id} value={c.id}>
                  {c.display_name}
                </option>
              ))}
          </select>
          <input
            value={cliPrompt}
            onChange={(e) => setCliPrompt(e.target.value)}
            placeholder="Non-interactive prompt for external CLI agent…"
            className="flex-1 rounded border border-border bg-panel px-3 py-1.5 text-white"
          />
          <button className="rounded border border-amber-500/40 bg-amber-500/10 px-3 py-1.5 text-amber-200">
            Execute CLI
          </button>
        </form>
        {cliOut && (
          <pre className="max-h-52 overflow-auto rounded bg-obsidian p-3 font-mono text-[11px] text-gray-300">
            {JSON.stringify(cliOut, null, 2)}
          </pre>
        )}
      </div>
    </div>
  );
}
