"""Browser Engine wrapper (Chromium + Playwright with RAM guard, SSRF guard, idle TTL)."""

from __future__ import annotations

import importlib.util
import shutil
from pathlib import Path
from typing import Any

import psutil

from backend.config import Settings
from backend.knowledge.engine import validate_safe_external_url


class BrowserEngine:
    """Reports real Playwright/Chromium readiness and guards against laptop OOM."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.active_contexts: int = 0

    def status(self) -> dict[str, Any]:
        playwright_pkg = importlib.util.find_spec("playwright") is not None
        cache_dir = Path.home() / ".cache" / "ms-playwright"
        cached_browsers = (
            sorted(p.name for p in cache_dir.iterdir() if p.is_dir() and "chromium" in p.name)
            if cache_dir.exists()
            else []
        )
        snap_chromium = shutil.which("chromium")
        avail_mib = round(psutil.virtual_memory().available / (1024 * 1024), 1)
        ram_ok = avail_mib >= self.settings.min_free_ram_mib_for_browser
        return {
            "playwright_python_installed": playwright_pkg,
            "cached_playwright_binaries": cached_browsers,
            "snap_chromium_path": snap_chromium,
            "active_contexts": self.active_contexts,
            "max_contexts": self.settings.max_browser_contexts,
            "idle_ttl_seconds": self.settings.browser_idle_ttl_seconds,
            "available_ram_mib": avail_mib,
            "ram_guard_ok": ram_ok,
            "automation_ready": playwright_pkg and bool(cached_browsers) and ram_ok,
            "note": (
                "Playwright Python binding not installed in .venv yet; "
                "reusable cached Chromium binaries were detected."
                if not playwright_pkg and cached_browsers
                else "Ready for isolated Chromium context launch."
                if (playwright_pkg and ram_ok)
                else "Check Playwright install or free RAM before launching browser."
            ),
        }

    def validate_navigation(self, url: str) -> str:
        return validate_safe_external_url(url)
