"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  Check,
  Copy,
  MessageSquarePlus,
  Send,
  Sparkles,
  Trash2,
} from "lucide-react";
import { requestJson } from "@/lib/api";

/* eslint-disable @typescript-eslint/no-explicit-any */

const QUICK_PROMPTS = [
  { label: "System Info", text: "Run uname -a using terminal.exec and summarize this machine." },
  { label: "Check Claude", text: "Run claude --version using terminal.exec and show the output." },
  { label: "Browse Site", text: "Open https://example.com in the browser and summarize it." },
  { label: "JWT Tip", text: "Give 3 concise security practices for a FastAPI JWT API." },
];

function CopyButton({ text, label = "Copy" }: { text: string; label?: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <button
      type="button"
      onClick={() => {
        void navigator.clipboard.writeText(text);
        setCopied(true);
        window.setTimeout(() => setCopied(false), 1500);
      }}
      className="inline-flex items-center gap-1 rounded border border-border px-1.5 py-0.5 text-[10px] text-gray-400 hover:text-white"
    >
      {copied ? <Check className="h-3 w-3 text-emerald-400" /> : <Copy className="h-3 w-3" />}
      {copied ? "Copied" : label}
    </button>
  );
}

/** Safe lightweight markdown-ish renderer (zero dangerouslySetInnerHTML). */
function renderInline(text: string) {
  const tokens = text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
  return tokens.map((tok, i) => {
    if (tok.startsWith("**") && tok.endsWith("**") && tok.length > 4) {
      return (
        <strong key={i} className="font-semibold text-white">
          {tok.slice(2, -2)}
        </strong>
      );
    }
    if (tok.startsWith("`") && tok.endsWith("`") && tok.length > 2) {
      return (
        <code
          key={i}
          className="rounded bg-obsidian px-1.5 py-0.5 font-mono text-[11px] text-sky-200"
        >
          {tok.slice(1, -1)}
        </code>
      );
    }
    return <span key={i}>{tok}</span>;
  });
}

function MessageContent({ content }: { content: string }) {
  const parts = content.split(/(```[\s\S]*?```)/g);
  return (
    <div className="min-w-0 space-y-2 text-sm leading-relaxed">
      {parts.map((part, idx) => {
        if (part.startsWith("```") && part.endsWith("```")) {
          let inner = part.slice(3, -3);
          if (!inner.includes("\n") && inner.includes("\\n")) {
            inner = inner.replace(/\\n/g, "\n");
          }
          const nl = inner.indexOf("\n");
          const lang = nl >= 0 ? inner.slice(0, nl).trim() : "";
          const code = nl >= 0 ? inner.slice(nl + 1).trimEnd() : inner.trim();
          return (
            <div
              key={idx}
              className="max-w-full min-w-0 overflow-hidden rounded-lg border border-border bg-obsidian"
            >
              <div className="flex items-center justify-between border-b border-border bg-panel/60 px-3 py-1 text-[10px] text-gray-400">
                <span className="font-mono">{lang || "code"}</span>
                <CopyButton text={code} />
              </div>
              <pre className="overflow-x-auto p-3 font-mono text-xs text-sky-100">{code}</pre>
            </div>
          );
        }
        return (
          <div key={idx} className="whitespace-pre-wrap break-words">
            {renderInline(part)}
          </div>
        );
      })}
    </div>
  );
}

export function WorkspacePanel({
  token,
  workspaceId,
  executionMode,
  routingMode,
  privacyPolicy,
  onAllowCloud,
  onNotify,
  onOpenBrowserUrl,
  onNavigateTab,
}: {
  token: string;
  workspaceId: string;
  executionMode?: string;
  routingMode?: string;
  privacyPolicy?: string;
  onAllowCloud?: () => void;
  onNotify: (msg: string) => void;
  onOpenBrowserUrl: (url: string) => void;
  onNavigateTab?: (tabId: string) => void;
}) {
  const [convs, setConvs] = useState<any[]>([]);
  const [convId, setConvId] = useState<string | null>(null);
  const [messages, setMessages] = useState<any[]>([]);
  const [models, setModels] = useState<any[]>([]);
  const [input, setInput] = useState("");
  const [selectedModel, setSelectedModel] = useState("");
  const [compareModel, setCompareModel] = useState("");
  const [compareMode, setCompareMode] = useState<"parallel" | "sequential_review">("parallel");
  const [collabResult, setCollabResult] = useState<any>(null);
  const [enableTools, setEnableTools] = useState(true);
  const [sending, setSending] = useState(false);
  const [elapsedSec, setElapsedSec] = useState(0);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const scrollRef = useRef<HTMLDivElement | null>(null);

  const loadWorkspace = useCallback(
    async (preferredConvId?: string | null) => {
      const [cList, mList] = await Promise.all([
        requestJson<any[]>(`/conversations?workspace_id=${workspaceId}`, {}, token),
        requestJson<any[]>(`/models?workspace_id=${workspaceId}`, {}, token),
      ]);
      setConvs(cList);
      setModels(mList);
      const target =
        preferredConvId && cList.some((c) => c.id === preferredConvId)
          ? preferredConvId
          : (cList[0]?.id ?? null);
      setConvId(target);
      if (target) {
        setMessages(await requestJson<any[]>(`/conversations/${target}/messages`, {}, token));
      } else {
        setMessages([]);
      }
    },
    [workspaceId, token],
  );

  useEffect(() => {
    void loadWorkspace(convId).catch((err) =>
      setErrorMsg(err instanceof Error ? err.message : "Failed to load workspace."),
    );
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [workspaceId, token]);

  useEffect(() => {
    if (!sending) {
      setElapsedSec(0);
      return;
    }
    const start = Date.now();
    const id = window.setInterval(() => setElapsedSec((Date.now() - start) / 1000), 200);
    return () => window.clearInterval(id);
  }, [sending]);

  useEffect(() => {
    if (scrollRef.current) scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
  }, [messages, sending, collabResult]);

  const handleNewConversation = async () => {
    const c: any = await requestJson(
      "/conversations",
      {
        method: "POST",
        body: JSON.stringify({ workspace_id: workspaceId, title: "New Session" }),
      },
      token,
    );
    setCollabResult(null);
    setErrorMsg(null);
    await loadWorkspace(c.id);
  };

  const handleDeleteConversation = async (id: string) => {
    await requestJson(`/conversations/${id}`, { method: "DELETE" }, token);
    const next = convId === id ? null : convId;
    await loadWorkspace(next);
  };

  const handleSend = async (overrideText?: string) => {
    const text = (overrideText ?? input).trim();
    if (!text || sending) return;
    setErrorMsg(null);
    setInput("");
    const tempId = `tmp_${Date.now()}`;
    setMessages((prev) => [...prev, { id: tempId, role: "user", content: text }]);
    setSending(true);
    try {
      let targetId = convId;
      if (!targetId) {
        const c: any = await requestJson(
          "/conversations",
          {
            method: "POST",
            body: JSON.stringify({ workspace_id: workspaceId, title: text.slice(0, 48) }),
          },
          token,
        );
        targetId = c.id;
        setConvId(targetId);
      }

      if (compareModel && selectedModel) {
        const col: any = await requestJson(
          "/collab/compare",
          {
            method: "POST",
            body: JSON.stringify({
              workspace_id: workspaceId,
              prompt: text,
              model_keys: [selectedModel, compareModel],
              mode: compareMode,
              synthesize: true,
            }),
          },
          token,
        );
        setCollabResult(col);
        setMessages((prev) => prev.filter((m) => m.id !== tempId));
        onNotify(`Multi-model ${compareMode} completed with synthesis.`);
        return;
      }

      setCollabResult(null);
      const res: any = await requestJson(
        `/conversations/${targetId}/messages`,
        {
          method: "POST",
          body: JSON.stringify({
            content: text,
            enable_tools: enableTools,
            routing_mode: selectedModel ? "manual" : routingMode || undefined,
            preferred_model_key: selectedModel || undefined,
          }),
        },
        token,
      );
      const toolsRun = res.assistant_message.routing?.tool_trace?.length ?? 0;
      onNotify(
        `Routed to ${res.assistant_message.model_key} (${res.assistant_message.latency_ms}ms${
          toolsRun ? ` · ${toolsRun} tool run(s)` : ""
        })`,
      );
      await loadWorkspace(targetId);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Message failed.";
      setMessages((prev) => prev.filter((m) => m.id !== tempId));
      setInput(text);
      setErrorMsg(msg);
      onNotify(msg);
    } finally {
      setSending(false);
    }
  };

  return (
    <div className="grid gap-4 lg:grid-cols-[240px_1fr]">
      {/* Conversation Sidebar */}
      <aside className="flex flex-col rounded-xl border border-border bg-surface p-3">
        <button
          type="button"
          onClick={() => void handleNewConversation()}
          className="mb-3 flex w-full items-center justify-center gap-1.5 rounded-lg border border-sky-500/40 bg-sky-500/15 px-3 py-2 text-xs font-medium text-sky-300 hover:bg-sky-500/25"
        >
          <MessageSquarePlus className="h-3.5 w-3.5" /> New Chat
        </button>

        <div className="max-h-[34rem] flex-1 space-y-1 overflow-y-auto text-xs">
          {convs.length === 0 ? (
            <div className="px-2 py-4 text-center text-gray-500">No conversations yet.</div>
          ) : (
            convs.map((c) => (
              <div
                key={c.id}
                className={`group flex items-center justify-between gap-1 rounded-lg px-2.5 py-2 transition-colors ${
                  c.id === convId
                    ? "bg-panel text-white"
                    : "text-gray-400 hover:bg-panel/60 hover:text-gray-200"
                }`}
              >
                <button
                  type="button"
                  onClick={() => void loadWorkspace(c.id)}
                  className="min-w-0 flex-1 truncate text-left"
                >
                  {c.title}
                </button>
                <button
                  type="button"
                  title="Delete conversation"
                  onClick={() => void handleDeleteConversation(c.id)}
                  className="opacity-0 transition-opacity hover:text-rose-400 group-hover:opacity-100"
                >
                  <Trash2 className="h-3 w-3" />
                </button>
              </div>
            ))
          )}
        </div>
      </aside>

      {/* Main Chat Canvas */}
      <div className="flex min-w-0 flex-col gap-3">
        {/* Privacy / Error Alerts */}
        {privacyPolicy && privacyPolicy !== "cloud_allowed" && (
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-500/50 bg-amber-500/10 px-4 py-2.5 text-xs text-amber-200">
            <span>
              Privacy is set to <strong>{privacyPolicy}</strong> — cloud AI models are blocked.
            </span>
            {onAllowCloud && (
              <button
                type="button"
                onClick={onAllowCloud}
                className="rounded border border-amber-400/60 bg-amber-500/20 px-2.5 py-1 font-medium text-amber-100"
              >
                Switch to Cloud Allowed
              </button>
            )}
          </div>
        )}
        {errorMsg && (
          <div className="rounded-xl border border-rose-500/50 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-200">
            <strong>Error:</strong> {errorMsg}
          </div>
        )}

        {/* Messages Stream */}
        <div
          ref={scrollRef}
          className="h-[28rem] min-w-0 space-y-3 overflow-x-hidden overflow-y-auto rounded-xl border border-border bg-surface p-4"
        >
          {messages.length === 0 && !collabResult && (
            <div className="flex h-full flex-col items-center justify-center gap-3 text-center">
              <Sparkles className="h-8 w-8 text-sky-400/70" />
              <div className="text-sm font-medium text-gray-200">
                AI HARVEST Unified Workspace
              </div>
              <div className="max-w-md text-xs text-gray-500">
                Ask questions, run real terminal commands, open websites in Chromium, or compare two
                models side by side with unified synthesis.
              </div>
              <div className="mt-1 flex flex-wrap justify-center gap-1.5">
                {QUICK_PROMPTS.map((qp) => (
                  <button
                    key={qp.label}
                    type="button"
                    onClick={() => void handleSend(qp.text)}
                    className="rounded-lg border border-border bg-panel px-2.5 py-1 text-[11px] text-gray-300 hover:border-sky-500/50 hover:text-white"
                  >
                    {qp.label}
                  </button>
                ))}
              </div>
            </div>
          )}

          {messages.map((m) => (
            <div
              key={m.id}
              className={`rounded-xl border p-3.5 ${
                m.role === "user"
                  ? "ml-10 border-sky-500/20 bg-sky-500/10 text-sky-50"
                  : "mr-6 border-border bg-panel text-gray-100"
              }`}
            >
              <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2 text-[11px] text-gray-400">
                <div className="flex items-center gap-2">
                  <span className="font-medium uppercase tracking-wide">{m.role}</span>
                  {m.model_key && (
                    <span className="rounded bg-surface px-1.5 py-0.5 font-mono text-[10px] text-sky-300">
                      {m.model_key}
                    </span>
                  )}
                  {m.latency_ms != null && <span>{m.latency_ms}ms</span>}
                  {m.input_tokens > 0 && (
                    <span className="text-gray-500">
                      {m.input_tokens}→{m.output_tokens} tok
                    </span>
                  )}
                </div>
                {m.role === "assistant" && <CopyButton text={m.content} />}
              </div>

              <MessageContent content={m.content} />

              {Array.isArray(m.routing?.tool_trace) && m.routing.tool_trace.length > 0 && (
                <div className="mt-3 space-y-2 border-t border-border/70 pt-2.5 text-[11px]">
                  {m.routing.tool_trace.map((t: any, idx: number) => (
                    <div key={idx} className="rounded-lg border border-border bg-surface p-2.5 font-mono">
                      <div className="flex flex-wrap items-center justify-between gap-2">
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
                      {t.data?.stdout && (
                        <pre className="mt-1.5 max-h-36 overflow-auto rounded bg-obsidian p-2 text-[10px] text-emerald-200">
                          {String(t.data.stdout).slice(0, 1500)}
                        </pre>
                      )}
                      {t.data?.stderr && (
                        <pre className="mt-1.5 max-h-24 overflow-auto rounded bg-obsidian p-2 text-[10px] text-rose-300">
                          stderr: {String(t.data.stderr).slice(0, 800)}
                        </pre>
                      )}
                      {t.tool === "terminal.exec" && !t.data?.stdout && !t.data?.stderr && t.status !== "approval_required" && (
                        <div className="mt-1 text-[10px] text-gray-500">
                          (exited {t.data?.exit_code ?? "?"} with no stdout/stderr output)
                        </div>
                      )}
                      {t.tool === "terminal.exec" && onNavigateTab && (
                        <button
                          type="button"
                          onClick={() => onNavigateTab("terminal")}
                          className="mt-1.5 rounded border border-border px-2 py-0.5 text-[10px] text-gray-300 hover:border-sky-500/50"
                        >
                          Open Interactive Terminal →
                        </button>
                      )}
                      {t.tool === "browser.navigate" && t.data?.url && (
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
                            <button
                              type="button"
                              onClick={() => onOpenBrowserUrl(String(t.data.url))}
                              className="rounded border border-emerald-500/40 bg-emerald-500/10 px-2 py-0.5 text-[10px] text-emerald-300"
                            >
                              Open in Browser Tab →
                            </button>
                          </div>
                          {t.data.screenshot_data_url && (
                            /* eslint-disable-next-line @next/next/no-img-element */
                            <img
                              src={t.data.screenshot_data_url}
                              alt={t.data.title || "Browser result"}
                              className="w-full rounded border border-border"
                            />
                          )}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          ))}

          {collabResult && (
            <div className="space-y-3">
              {collabResult.synthesis && (
                <div className="rounded-xl border border-emerald-500/40 bg-emerald-500/10 p-4 text-xs">
                  <div className="mb-1 flex items-center justify-between text-emerald-300">
                    <span className="font-semibold">
                      Unified Synthesis ({collabResult.synthesis.model_key})
                    </span>
                    <span>{collabResult.synthesis.latency_ms}ms</span>
                  </div>
                  <MessageContent
                    content={
                      collabResult.synthesis.ok
                        ? collabResult.synthesis.content
                        : `Error: ${collabResult.synthesis.error}`
                    }
                  />
                </div>
              )}
              <div className="grid gap-3 md:grid-cols-2">
                {collabResult.responses.map((r: any, idx: number) => (
                  <div key={idx} className="rounded-xl border border-border bg-panel p-3 text-xs">
                    <div className="mb-1 flex items-center justify-between text-gray-400">
                      <span className="font-mono text-sky-300">{r.model_key}</span>
                      <span>
                        {r.role ?? collabResult.mode} · {r.latency_ms}ms
                      </span>
                    </div>
                    <MessageContent content={r.ok ? r.content : `Error: ${r.error}`} />
                  </div>
                ))}
              </div>
            </div>
          )}

          {sending && (
            <div className="mr-6 flex items-center gap-2 rounded-xl border border-sky-500/20 bg-panel px-4 py-3 text-xs text-sky-300">
              <span className="h-2 w-2 animate-pulse rounded-full bg-sky-400" />
              <span>Working (thinking &amp; executing tools)… {elapsedSec.toFixed(1)}s</span>
            </div>
          )}
        </div>

        {/* Composer */}
        <div className="space-y-2 rounded-xl border border-border bg-surface p-3">
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <select
              value={selectedModel}
              onChange={(e) => setSelectedModel(e.target.value)}
              className="rounded-lg border border-border bg-panel px-2 py-1 text-gray-200"
            >
              <option value="">Auto Router</option>
              {models.map((m) => (
                <option key={m.id} value={m.model_key}>
                  {m.model_key}
                </option>
              ))}
            </select>
            <select
              value={compareModel}
              onChange={(e) => setCompareModel(e.target.value)}
              className="rounded-lg border border-border bg-panel px-2 py-1 text-gray-200"
            >
              <option value="">Single Model</option>
              {models.map((m) => (
                <option key={m.id} value={m.model_key}>
                  + Compare: {m.model_key}
                </option>
              ))}
            </select>
            {compareModel && (
              <select
                value={compareMode}
                onChange={(e) => setCompareMode(e.target.value as "parallel" | "sequential_review")}
                className="rounded-lg border border-border bg-panel px-2 py-1 text-gray-200"
              >
                <option value="parallel">Parallel + Synthesis</option>
                <option value="sequential_review">Sequential Review</option>
              </select>
            )}
            <label className="ml-auto flex items-center gap-1.5 text-gray-300">
              <input
                type="checkbox"
                checked={enableTools}
                onChange={(e) => setEnableTools(e.target.checked)}
              />
              Tools (Terminal / Browser / FS / Git)
            </label>
          </div>

          <div className="flex items-end gap-2">
            <textarea
              rows={2}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  void handleSend();
                }
              }}
              placeholder={`Message AI HARVEST (${executionMode ?? "approval_required"} · ${routingMode ?? "auto"})… Enter to send, Shift+Enter newline`}
              className="flex-1 resize-none rounded-lg border border-border bg-panel px-3 py-2 text-sm text-white outline-none focus:border-sky-500/50"
            />
            <button
              type="button"
              disabled={sending || !input.trim()}
              onClick={() => void handleSend()}
              className="inline-flex h-[60px] items-center gap-1.5 rounded-lg bg-sky-500 px-4 text-sm font-medium text-obsidian hover:bg-sky-400 disabled:opacity-50"
            >
              <Send className="h-4 w-4" />
              {sending ? "…" : "Send"}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
