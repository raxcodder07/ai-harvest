"""Browser Engine (Chromium + Playwright with RAM guard, SSRF guard, and cached binary reuse)."""

from __future__ import annotations

import asyncio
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
    """Isolated Playwright/Chromium engine reusing cached host binaries under RAM guards."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.active_contexts: int = 0
        self._lock = asyncio.Lock()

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
            "max_contexts": self.settings.max_browser_contexts,
            "idle_ttl_seconds": self.settings.browser_idle_ttl_seconds,
            "available_ram_mib": avail_mib,
            "ram_guard_ok": ram_ok,
            "automation_ready": ready,
            "note": (
                "Ready for isolated headless Chromium automation."
                if ready
                else "Check Playwright binding, cached Chromium binary, or available RAM."
            ),
        }

    def validate_navigation(self, url: str) -> str:
        return validate_safe_external_url(url)

    async def navigate_and_extract(
        self,
        *,
        url: str,
        workspace_id: str,
        take_screenshot: bool = False,
        timeout_ms: int = 20000,
    ) -> dict[str, Any]:
        """Open URL in an ephemeral isolated context, extract text & optional screenshot."""
        safe_url = validate_safe_external_url(url)
        avail_mib = psutil.virtual_memory().available / (1024 * 1024)
        if avail_mib < self.settings.min_free_ram_mib_for_browser:
            raise RuntimeError(
                f"RESOURCE_EXHAUSTED: Only {avail_mib:.0f} MiB RAM available; "
                f"need >= {self.settings.min_free_ram_mib_for_browser} MiB."
            )
        if self.active_contexts >= self.settings.max_browser_contexts:
            raise RuntimeError("RESOURCE_EXHAUSTED: Max concurrent browser contexts reached.")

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
                            accept_downloads=False,
                            viewport={"width": 1280, "height": 720},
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
