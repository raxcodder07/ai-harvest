"""Ubuntu GNOME/Wayland-aware Desktop Control Engine with honest permission reporting."""

from __future__ import annotations

import os
import shutil
import subprocess
from typing import Any


class DesktopEngine:
    """Probes real Linux desktop capabilities and never fabricates blocked operations."""

    def capabilities(self) -> dict[str, Any]:
        session_type = os.environ.get("XDG_SESSION_TYPE", "unknown")
        desktop = os.environ.get("XDG_CURRENT_DESKTOP", "unknown")
        wayland = bool(os.environ.get("WAYLAND_DISPLAY"))
        is_gnome_wayland = wayland and "gnome" in desktop.lower()
        return {
            "session_type": session_type,
            "desktop": desktop,
            "wayland_display": os.environ.get("WAYLAND_DISPLAY"),
            "xwayland_display": os.environ.get("DISPLAY"),
            "tools": {
                "wl_copy": shutil.which("wl-copy") is not None,
                "wl_paste": shutil.which("wl-paste") is not None,
                "ydotool": shutil.which("ydotool") is not None,
                "gdbus": shutil.which("gdbus") is not None,
                "grim": shutil.which("grim") is not None,
                "xdotool": shutil.which("xdotool") is not None,
            },
            "constraints": [
                *(
                    [
                        "GNOME/Mutter Wayland does not implement wlr-screencopy; "
                        "use xdg-desktop-portal ScreenCast with explicit user consent."
                    ]
                    if is_gnome_wayland
                    else []
                ),
                *(
                    ["ydotool requires /dev/uinput permission or ydotoold daemon."]
                    if shutil.which("ydotool")
                    else []
                ),
            ],
        }

    def copy_to_clipboard(self, text: str) -> tuple[bool, str]:
        if not shutil.which("wl-copy"):
            return False, "wl-copy is not installed on this host."
        if not os.environ.get("WAYLAND_DISPLAY"):
            return False, "No active Wayland display session (WAYLAND_DISPLAY unset)."
        try:
            proc = subprocess.run(
                ["wl-copy"],
                input=text.encode("utf-8"),
                capture_output=True,
                timeout=5,
                check=False,
            )
            if proc.returncode == 0:
                return True, "Copied text to Wayland clipboard."
            return False, proc.stderr.decode("utf-8", errors="replace")[:200] or "wl-copy failed."
        except Exception as exc:
            return False, f"Clipboard operation denied/failed: {exc}"
