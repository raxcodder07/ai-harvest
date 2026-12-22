"use client";

import { useState } from "react";
import {
  ArrowLeft,
  Camera,
  Download,
  ExternalLink,
  Globe,
  RotateCw,
  ScrollText,
  X,
} from "lucide-react";
import { DesktopScreenshotPanel } from "@/components/Part32Panels";
import { requestJson } from "@/lib/api";

/* eslint-disable @typescript-eslint/no-explicit-any */

const QUICK_BOOKMARKS = [
  { label: "example.com", url: "https://example.com" },
  { label: "github.com", url: "https://github.com" },
  { label: "python.org", url: "https://www.python.org" },
  { label: "Hacker News", url: "https://news.ycombinator.com" },
];

export function BrowserPanel({
  token,
  workspaceId,
  initialUrl,
  browserStatus,
  desktopStatus,
  onNotify,
}: {
  token: string;
  workspaceId: string;
  initialUrl?: string;
  browserStatus: any;
  desktopStatus: any;
  onNotify: (msg: string) => void;
}) {
  const [urlInput, setUrlInput] = useState(initialUrl || "https://example.com");
  const [snap, setSnap] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [inspectorTab, setInspectorTab] = useState<"elements" | "text" | "console" | "status">(
    "elements",
  );
  const [fillSelector, setFillSelector] = useState("");
  const [fillValue, setFillValue] = useState("");
  const [clipText, setClipText] = useState("");

  const openUrl = async (target: string) => {
    const clean = target.trim();
    if (!clean) return;
    setBusy(true);
    setUrlInput(clean);
    try {
      const s: any = await requestJson(
        "/browser/session/open",
        { method: "POST", body: JSON.stringify({ workspace_id: workspaceId, url: clean }) },
        token,
      );
      setSnap(s);
      setUrlInput(s.url || clean);
      onNotify(`Loaded ${s.title || s.url}`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Failed to open URL.");
    } finally {
      setBusy(false);
    }
  };

  const runAction = async (action: string, extra: Record<string, string> = {}) => {
    if (!snap) return;
    setBusy(true);
    try {
      const s: any = await requestJson(
        "/browser/session/action",
        { method: "POST", body: JSON.stringify({ workspace_id: workspaceId, action, ...extra }) },
        token,
      );
      setSnap(s);
      if (s.url) setUrlInput(s.url);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : `Browser ${action} failed.`);
    } finally {
      setBusy(false);
    }
  };

  const closeSession = async () => {
    await requestJson("/browser/session/close", { method: "POST" }, token);
    setSnap(null);
    onNotify("Browser session closed; Chromium RAM released.");
  };

  const downloadScreenshot = () => {
    if (!snap?.screenshot_data_url) return;
    const a = document.createElement("a");
    a.href = snap.screenshot_data_url;
    a.download = `ai-harvest-browser-${Date.now()}.png`;
    a.click();
  };

  const errCount = (snap?.page_errors?.length ?? 0) +
    (snap?.console_logs?.filter((l: any) => l.type === "error").length ?? 0);

  return (
    <div className="space-y-4">
      {/* Sleek Chromium Chrome Toolbar */}
      <div className="overflow-hidden rounded-xl border border-border bg-surface">
        <div className="flex flex-wrap items-center gap-2 border-b border-border bg-panel/70 px-3 py-2">
          <div className="flex items-center gap-1">
            <button
              type="button"
              disabled={!snap || busy}
              onClick={() => void runAction("back")}
              title="Back"
              className="rounded-lg border border-border bg-surface p-1.5 text-gray-300 hover:text-white disabled:opacity-40"
            >
              <ArrowLeft className="h-3.5 w-3.5" />
            </button>
            <button
              type="button"
              disabled={!snap || busy}
              onClick={() => void runAction("reload")}
              title="Reload"
              className="rounded-lg border border-border bg-surface p-1.5 text-gray-300 hover:text-white disabled:opacity-40"
            >
              <RotateCw className={`h-3.5 w-3.5 ${busy ? "animate-spin" : ""}`} />
            </button>
          </div>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              void openUrl(urlInput);
            }}
            className="flex min-w-[220px] flex-1 items-center gap-2 rounded-lg border border-border bg-obsidian px-3 py-1.5"
          >
            <Globe className="h-3.5 w-3.5 shrink-0 text-sky-400" />
            <input
              value={urlInput}
              onChange={(e) => setUrlInput(e.target.value)}
              placeholder="Enter URL (e.g. example.com)"
              className="w-full bg-transparent text-xs text-white outline-none placeholder-gray-500"
            />
            <button
              type="submit"
              disabled={busy}
              className="rounded bg-sky-500 px-2.5 py-0.5 text-[11px] font-medium text-obsidian hover:bg-sky-400 disabled:opacity-50"
            >
              {busy ? "Loading…" : "Go"}
            </button>
          </form>

          {snap && (
            <div className="flex items-center gap-1">
              <button
                type="button"
                disabled={busy}
                onClick={() => void runAction("scroll", { value: "up" })}
                className="rounded-lg border border-border bg-surface px-2 py-1 text-[11px] text-gray-300 hover:text-white"
              >
                ↑
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() => void runAction("scroll", { value: "down" })}
                className="rounded-lg border border-border bg-surface px-2 py-1 text-[11px] text-gray-300 hover:text-white"
              >
                ↓
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() => void runAction("screenshot")}
                title="Refresh screenshot"
                className="rounded-lg border border-border bg-surface p-1.5 text-gray-300 hover:text-white"
              >
                <Camera className="h-3.5 w-3.5" />
              </button>
              <button
                type="button"
                onClick={downloadScreenshot}
                title="Download PNG screenshot"
                className="rounded-lg border border-border bg-surface p-1.5 text-gray-300 hover:text-white"
              >
                <Download className="h-3.5 w-3.5" />
              </button>
              <a
                href={snap.url}
                target="_blank"
                rel="noreferrer"
                title="Open in system browser"
                className="rounded-lg border border-border bg-surface p-1.5 text-gray-300 hover:text-white"
              >
                <ExternalLink className="h-3.5 w-3.5" />
              </a>
              <button
                type="button"
                onClick={() => void closeSession()}
                title="Close Chromium session & free RAM"
                className="inline-flex items-center gap-1 rounded-lg border border-rose-500/40 bg-rose-500/10 px-2 py-1 text-[11px] text-rose-300 hover:bg-rose-500/20"
              >
                <X className="h-3 w-3" /> Close
              </button>
            </div>
          )}
        </div>

        {/* Bookmarks Strip */}
        <div className="flex flex-wrap items-center gap-1.5 border-b border-border bg-surface px-3 py-1.5 text-[11px]">
          <span className="mr-1 text-gray-500">Quick Open:</span>
          {QUICK_BOOKMARKS.map((bm) => (
            <button
              key={bm.url}
              type="button"
              disabled={busy}
              onClick={() => void openUrl(bm.url)}
              className="rounded-md border border-border bg-panel px-2 py-0.5 text-gray-300 hover:border-sky-500/50 hover:text-sky-200 disabled:opacity-50"
            >
              {bm.label}
            </button>
          ))}
          <span className="ml-auto font-mono text-[10px] text-gray-500">
            {browserStatus?.automation_ready ? "Chromium ready (1 ctx cap)" : "Check RAM / Chromium"}
          </span>
        </div>

        {/* Viewport */}
        <div className="relative min-h-[280px] bg-obsidian">
          {snap ? (
            <>
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                src={snap.screenshot_data_url}
                alt={snap.title || "Live Chromium viewport"}
                className="w-full"
              />
              {busy && (
                <div className="absolute inset-0 flex items-center justify-center bg-obsidian/60 text-xs text-sky-300">
                  <RotateCw className="mr-2 h-4 w-4 animate-spin" /> Navigating / capturing frame…
                </div>
              )}
            </>
          ) : (
            <div className="flex h-72 flex-col items-center justify-center gap-2 px-6 text-center">
              <Globe className="h-9 w-9 text-gray-600" />
              <div className="text-sm font-medium text-gray-200">
                Isolated Headless Chromium Browser
              </div>
              <div className="max-w-md text-xs text-gray-500">
                Enter any URL above or click a bookmark to launch a live, SSRF-guarded Playwright
                session with real screenshots, interactive DOM actions, and console error capture.
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Inspector Tabs */}
      <div className="rounded-xl border border-border bg-surface">
        <div className="flex flex-wrap gap-1 border-b border-border px-3 py-2 text-xs">
          {(
            [
              ["elements", `Interactive Elements (${snap?.elements?.length ?? 0})`],
              ["text", "Extracted Text"],
              ["console", `Console & Errors${errCount ? ` (${errCount})` : ""}`],
              ["status", "Desktop & Diagnostics"],
            ] as const
          ).map(([id, label]) => (
            <button
              key={id}
              type="button"
              onClick={() => setInspectorTab(id)}
              className={`rounded-lg px-2.5 py-1 transition-colors ${
                inspectorTab === id
                  ? "bg-panel font-medium text-sky-300"
                  : "text-gray-400 hover:text-gray-200"
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        <div className="p-4 text-xs">
          {inspectorTab === "elements" && (
            <div className="space-y-3">
              {snap && (
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    if (!fillSelector.trim()) return;
                    void runAction("fill", { selector: fillSelector, value: fillValue });
                  }}
                  className="flex flex-wrap gap-2"
                >
                  <input
                    value={fillSelector}
                    onChange={(e) => setFillSelector(e.target.value)}
                    placeholder="CSS selector (e.g. input[name='q'])"
                    className="min-w-[180px] flex-1 rounded-lg border border-border bg-panel px-2.5 py-1.5 font-mono text-white"
                  />
                  <input
                    value={fillValue}
                    onChange={(e) => setFillValue(e.target.value)}
                    placeholder="Value to type"
                    className="min-w-[160px] flex-1 rounded-lg border border-border bg-panel px-2.5 py-1.5 text-white"
                  />
                  <button
                    type="submit"
                    disabled={busy}
                    className="rounded-lg border border-sky-500/40 bg-sky-500/10 px-3 py-1.5 text-sky-300"
                  >
                    Fill
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void runAction("press_enter", { selector: fillSelector })}
                    className="rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-3 py-1.5 text-emerald-300"
                  >
                    Press Enter
                  </button>
                </form>
              )}
              {snap?.elements?.length ? (
                <div className="flex flex-wrap gap-1.5">
                  {snap.elements.map((el: any, i: number) => (
                    <button
                      key={i}
                      type="button"
                      disabled={busy}
                      onClick={() => {
                        if (el.tag === "input" || el.tag === "textarea") {
                          setFillSelector(el.selector);
                        } else {
                          void runAction("click", { selector: el.selector });
                        }
                      }}
                      title={el.selector}
                      className="rounded-md border border-border bg-panel px-2 py-1 text-[11px] text-gray-300 hover:border-sky-500/50 hover:text-white"
                    >
                      <span className="font-mono text-sky-400">{el.tag}</span>{" "}
                      {el.label || el.selector}
                    </button>
                  ))}
                </div>
              ) : (
                <div className="text-gray-500">Open a webpage to inspect clickable elements.</div>
              )}
            </div>
          )}

          {inspectorTab === "text" && (
            <div className="space-y-2">
              <div className="flex items-center justify-between text-gray-400">
                <span className="inline-flex items-center gap-1">
                  <ScrollText className="h-3.5 w-3.5" /> Visible Page Text
                </span>
                {snap?.text_preview && (
                  <button
                    type="button"
                    onClick={() => {
                      void navigator.clipboard.writeText(snap.text_preview);
                      onNotify("Copied extracted page text.");
                    }}
                    className="rounded border border-border px-2 py-0.5 text-[10px] text-gray-300"
                  >
                    Copy Text
                  </button>
                )}
              </div>
              <pre className="max-h-60 overflow-y-auto whitespace-pre-wrap rounded-lg bg-obsidian p-3 font-mono text-[11px] text-gray-300">
                {snap?.text_preview || "No text extracted yet."}
              </pre>
            </div>
          )}

          {inspectorTab === "console" && (
            <div className="space-y-2 font-mono text-[11px]">
              {(snap?.page_errors ?? []).map((err: string, i: number) => (
                <div key={`pe-${i}`} className="rounded bg-rose-500/10 p-2 text-rose-300">
                  pageerror: {err}
                </div>
              ))}
              {(snap?.console_logs ?? []).map((log: any, i: number) => (
                <div
                  key={`cl-${i}`}
                  className={`rounded p-2 ${
                    log.type === "error"
                      ? "bg-rose-500/10 text-rose-300"
                      : log.type === "warning"
                        ? "bg-amber-500/10 text-amber-200"
                        : "bg-panel text-gray-300"
                  }`}
                >
                  [{log.type}] {log.text}
                </div>
              ))}
              {!snap?.page_errors?.length && !snap?.console_logs?.length && (
                <div className="font-sans text-gray-500">No console messages or JS errors captured.</div>
              )}
            </div>
          )}

          {inspectorTab === "status" && (
            <div className="space-y-4">
              <DesktopScreenshotPanel token={token} workspaceId={workspaceId} onNotify={onNotify} />
              <form
                onSubmit={async (e) => {
                  e.preventDefault();
                  if (!clipText.trim()) return;
                  const r: any = await requestJson(
                    "/desktop/clipboard",
                    {
                      method: "POST",
                      body: JSON.stringify({ workspace_id: workspaceId, text: clipText }),
                    },
                    token,
                  );
                  onNotify(r.message);
                  setClipText("");
                }}
                className="flex gap-2"
              >
                <input
                  value={clipText}
                  onChange={(e) => setClipText(e.target.value)}
                  placeholder="Write text to Wayland clipboard (wl-copy)…"
                  className="flex-1 rounded-lg border border-border bg-panel px-3 py-1.5 text-white"
                />
                <button className="rounded-lg border border-border px-3 py-1.5 text-gray-200">
                  Copy to OS
                </button>
              </form>
              <div className="grid gap-3 lg:grid-cols-2">
                <pre className="overflow-x-auto rounded-lg bg-obsidian p-3 font-mono text-[10px] text-gray-300">
                  {JSON.stringify(browserStatus ?? {}, null, 2)}
                </pre>
                <pre className="overflow-x-auto rounded-lg bg-obsidian p-3 font-mono text-[10px] text-gray-300">
                  {JSON.stringify(desktopStatus ?? {}, null, 2)}
                </pre>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
