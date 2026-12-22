"""Browser Engine (Chromium + Playwright with persistent visual sessions & SSRF/RAM guards)."""

from __future__ import annotations

import asyncio
import base64
import contextlib
import importlib.util
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psutil

from backend.config import Settings
from backend.knowledge.engine import validate_safe_external_url, wrap_untrusted_content


def _find_cached_chromium_exe() -> Path | None:
    cache_dir = Path.home() / ".cache" / "ms-playwright"
    if not cache_dir.exists():
        return None
    candidates = sorted(
        (p for p in cache_dir.iterdir() if p.is_dir() and p.name.startswith("chromium-")),
        reverse=True,
    )
    for folder in candidates:
        for rel in (
            "chrome-linux64/chrome",
            "chrome-linux/chrome",
            "chrome-headless-shell-linux64/chrome-headless-shell",
        ):
            exe = folder / rel
            if exe.exists() and exe.is_file():
                return exe
    return None


class BrowserEngine:
    """Isolated Playwright/Chromium engine supporting both one-shot & live visual sessions."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.active_contexts: int = 0
        self._lock = asyncio.Lock()
        # Single persistent visual session state (protects 6.2 GiB RAM host)
        self._pw: Any = None
        self._browser: Any = None
        self._context: Any = None
        self._page: Any = None
        self._session_ws: str | None = None
        self._console_logs: list[dict[str, str]] = []
        self._page_errors: list[str] = []

    def status(self) -> dict[str, Any]:
        playwright_pkg = importlib.util.find_spec("playwright") is not None
        cache_dir = Path.home() / ".cache" / "ms-playwright"
        cached_browsers = (
            sorted(p.name for p in cache_dir.iterdir() if p.is_dir() and "chromium" in p.name)
            if cache_dir.exists()
            else []
        )
        exe = _find_cached_chromium_exe()
        snap_chromium = shutil.which("chromium")
        avail_mib = round(psutil.virtual_memory().available / (1024 * 1024), 1)
        ram_ok = avail_mib >= self.settings.min_free_ram_mib_for_browser
        ready = playwright_pkg and (exe is not None) and ram_ok
        return {
            "playwright_python_installed": playwright_pkg,
            "cached_playwright_binaries": cached_browsers,
            "resolved_chromium_executable": str(exe) if exe else None,
            "snap_chromium_path": snap_chromium,
            "active_contexts": self.active_contexts,
            "visual_session_active": self._page is not None,
            "visual_session_url": self._page.url if self._page is not None else None,
            "max_contexts": self.settings.max_browser_contexts,
            "idle_ttl_seconds": self.settings.browser_idle_ttl_seconds,
            "available_ram_mib": avail_mib,
            "ram_guard_ok": ram_ok,
            "automation_ready": ready,
            "note": (
                "Ready for isolated headless Chromium automation and live visual sessions."
                if ready
                else "Check Playwright binding, cached Chromium binary, or available RAM."
            ),
        }

    def validate_navigation(self, url: str) -> str:
        raw = url.strip()
        if raw and "://" not in raw:
            raw = f"https://{raw}"
        return validate_safe_external_url(raw)

    async def _capture_page_snapshot(self, page: Any) -> dict[str, Any]:
        png_bytes = await page.screenshot(full_page=False, type="png")
        b64 = base64.b64encode(png_bytes).decode("ascii")
        title = await page.title()
        text = await page.evaluate("() => (document.body?.innerText || '').slice(0, 6000)")
        elements = await page.evaluate(
            """() => {
              const items = [];
              const nodes = document.querySelectorAll('a, button, input, textarea, select');
              for (const el of Array.from(nodes).slice(0, 35)) {
                const tag = el.tagName.toLowerCase();
                const type = el.getAttribute('type') || '';
                const label = (
                  el.innerText || el.getAttribute('aria-label') ||
                  el.getAttribute('placeholder') || el.getAttribute('name') || ''
                ).replace(/\\s+/g, ' ').trim().slice(0, 60);
                const id = el.id ? '#' + el.id : '';
                const n = el.getAttribute('name');
                const href = tag === 'a' ? (el.getAttribute('href') || '').slice(0, 120) : '';
                const name = n ? `${tag}[name="${n}"]` : '';
                const selector = id || name || (href ? `a[href="${href}"]` : tag);
                items.push({ tag, type, label, selector, href });
              }
              return items;
            }"""
        )
        return {
            "url": page.url,
            "title": title,
            "text_preview": str(text)[:3000],
            "screenshot_data_url": f"data:image/png;base64,{b64}",
            "elements": elements,
            "console_logs": self._console_logs[-20:],
            "page_errors": self._page_errors[-10:],
            "captured_at": datetime.now(UTC).isoformat(),
        }

    async def open_visual_session(
        self, *, workspace_id: str, url: str, timeout_ms: int = 20000
    ) -> dict[str, Any]:
        safe_url = self.validate_navigation(url)
        avail_mib = psutil.virtual_memory().available / (1024 * 1024)
        if avail_mib < self.settings.min_free_ram_mib_for_browser:
            raise RuntimeError(
                f"RESOURCE_EXHAUSTED: Only {avail_mib:.0f} MiB RAM free; "
                f"need >= {self.settings.min_free_ram_mib_for_browser} MiB."
            )
        exe = _find_cached_chromium_exe()
        if exe is None:
            raise RuntimeError("No cached Playwright Chromium executable found.")

        from playwright.async_api import async_playwright

        async with self._lock:
            if self._page is None or self._session_ws != workspace_id:
                await self._close_locked()
                self._pw = await async_playwright().start()
                self._browser = await self._pw.chromium.launch(
                    executable_path=str(exe),
                    headless=True,
                    args=["--no-sandbox", "--disable-dev-shm-usage"],
                )
                self._context = await self._browser.new_context(
                    accept_downloads=False, viewport={"width": 1280, "height": 720}
                )
                self._page = await self._context.new_page()
                self._page.on(
                    "console",
                    lambda msg: self._console_logs.append(
                        {"type": msg.type, "text": str(msg.text)[:240]}
                    ),
                )
                self._page.on(
                    "pageerror",
                    lambda err: self._page_errors.append(str(err)[:300]),
                )
                self._session_ws = workspace_id
                self.active_contexts = 1
            self._console_logs.clear()
            self._page_errors.clear()
            await self._page.goto(safe_url, wait_until="domcontentloaded", timeout=timeout_ms)
            await self._page.wait_for_timeout(300)
            validate_safe_external_url(self._page.url)
            return await self._capture_page_snapshot(self._page)

    async def perform_visual_action(
        self,
        *,
        workspace_id: str,
        action: str,
        url: str = "",
        selector: str = "",
        value: str = "",
        timeout_ms: int = 15000,
    ) -> dict[str, Any]:
        async with self._lock:
            if self._page is None or self._session_ws != workspace_id:
                raise RuntimeError("No active visual browser session for this workspace.")
            page = self._page
            if action == "goto":
                safe = self.validate_navigation(url)
                self._console_logs.clear()
                self._page_errors.clear()
                await page.goto(safe, wait_until="domcontentloaded", timeout=timeout_ms)
                await page.wait_for_timeout(300)
                validate_safe_external_url(page.url)
            elif action == "click":
                await page.locator(selector).first.click(timeout=timeout_ms)
                await page.wait_for_timeout(500)
                validate_safe_external_url(page.url)
            elif action == "fill":
                await page.locator(selector).first.fill(value, timeout=timeout_ms)
            elif action == "press_enter":
                if selector:
                    await page.locator(selector).first.press("Enter", timeout=timeout_ms)
                else:
                    await page.keyboard.press("Enter")
                await page.wait_for_timeout(500)
                validate_safe_external_url(page.url)
            elif action == "scroll":
                delta = 500 if value != "up" else -500
                await page.mouse.wheel(0, delta)
                await page.wait_for_timeout(200)
            elif action == "back":
                await page.go_back(wait_until="domcontentloaded", timeout=timeout_ms)
            elif action == "reload":
                self._console_logs.clear()
                self._page_errors.clear()
                await page.reload(wait_until="domcontentloaded", timeout=timeout_ms)
            elif action == "screenshot":
                pass
            else:
                raise ValueError(f"Unsupported browser action: {action}")
            return await self._capture_page_snapshot(page)

    async def _close_locked(self) -> None:
        for obj, method in (
            (self._context, "close"),
            (self._browser, "close"),
            (self._pw, "stop"),
        ):
            if obj is not None:
                with contextlib.suppress(Exception):
                    await getattr(obj, method)()
        self._page = None
        self._context = None
        self._browser = None
        self._pw = None
        self._session_ws = None
        self.active_contexts = 0

    async def close_visual_session(self) -> None:
        async with self._lock:
            await self._close_locked()

    async def navigate_and_extract(
        self,
        *,
        url: str,
        workspace_id: str,
        take_screenshot: bool = False,
        timeout_ms: int = 20000,
    ) -> dict[str, Any]:
        """One-shot isolated headless Chromium navigation used by agents & tools."""
        safe_url = validate_safe_external_url(url)
        avail_mib = psutil.virtual_memory().available / (1024 * 1024)
        if avail_mib < self.settings.min_free_ram_mib_for_browser:
            raise RuntimeError(
                f"RESOURCE_EXHAUSTED: Only {avail_mib:.0f} MiB RAM available; "
                f"need >= {self.settings.min_free_ram_mib_for_browser} MiB."
            )

        exe = _find_cached_chromium_exe()
        if exe is None:
            raise RuntimeError("No cached Playwright Chromium executable found.")

        from playwright.async_api import async_playwright

        async with self._lock:
            self.active_contexts += 1
            try:
                async with async_playwright() as p:
                    browser = await p.chromium.launch(
                        executable_path=str(exe),
                        headless=True,
                        args=["--no-sandbox", "--disable-dev-shm-usage"],
                    )
                    try:
                        context = await browser.new_context(
                            accept_downloads=False, viewport={"width": 1280, "height": 720}
                        )
                        page = await context.new_page()
                        resp = await page.goto(
                            safe_url, wait_until="domcontentloaded", timeout=timeout_ms
                        )
                        final_url = page.url
                        validate_safe_external_url(final_url)
                        title = await page.title()
                        text = await page.evaluate(
                            "() => (document.body?.innerText || '').slice(0, 8000)"
                        )
                        screenshot_path: str | None = None
                        if take_screenshot:
                            shots_dir = (
                                Path(self.settings.ai_harvest_workspace_root).resolve()
                                / workspace_id
                                / "screenshots"
                            )
                            shots_dir.mkdir(parents=True, exist_ok=True)
                            stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
                            shot_file = shots_dir / f"page_{stamp}.png"
                            await page.screenshot(path=str(shot_file), full_page=False)
                            screenshot_path = str(shot_file)
                        await context.close()
                        return {
                            "url": final_url,
                            "status_code": resp.status if resp else None,
                            "title": title,
                            "text_preview": str(text)[:3000],
                            "untrusted_wrapped": wrap_untrusted_content(
                                final_url, str(text)[:1500]
                            ),
                            "screenshot_path": screenshot_path,
                        }
                    finally:
                        await browser.close()
            finally:
                self.active_contexts = max(0, self.active_contexts - 1)
