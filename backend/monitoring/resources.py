"""Real host resource telemetry and RAM guardrails for hardware-aware execution."""

from __future__ import annotations

import os
import platform
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psutil

from backend.config import Settings

_MIB = 1024 * 1024
_GIB = 1024 * 1024 * 1024


def _detect_gpu_status() -> dict[str, Any]:
    """Detect available GPU acceleration binaries without probing protected devices."""
    has_nvidia = shutil.which("nvidia-smi") is not None
    has_rocm = shutil.which("rocm-smi") is not None
    dri_exists = Path("/dev/dri").exists()
    return {
        "cuda_available": has_nvidia,
        "rocm_available": has_rocm,
        "dri_present": dri_exists,
        "accelerated_inference": has_nvidia or has_rocm,
        "mode": "cuda" if has_nvidia else ("rocm" if has_rocm else "cpu_only"),
    }


def _detect_local_tools() -> dict[str, bool]:
    """Check presence of key optional execution tools."""
    return {
        "docker": shutil.which("docker") is not None,
        "ollama": shutil.which("ollama") is not None,
        "llama_server": shutil.which("llama-server") is not None,
        "vllm": shutil.which("vllm") is not None,
        "playwright_cache": (Path.home() / ".cache" / "ms-playwright").exists(),
        "wayland_session": bool(os.environ.get("WAYLAND_DISPLAY")),
        "ydotool": shutil.which("ydotool") is not None,
        "wl_copy": shutil.which("wl-copy") is not None,
        "gdbus": shutil.which("gdbus") is not None,
    }


def collect_system_resources(settings: Settings) -> dict[str, Any]:
    """Collect real live host CPU, RAM, swap, disk, GPU, and guard status."""
    vm = psutil.virtual_memory()
    swap = psutil.swap_memory()
    disk = psutil.disk_usage("/")

    avail_ram_mib = round(vm.available / _MIB, 1)
    can_launch_browser = avail_ram_mib >= settings.min_free_ram_mib_for_browser
    can_launch_local_model = avail_ram_mib >= settings.min_free_ram_mib_for_local_model

    return {
        "timestamp": datetime.now(UTC).isoformat(),
        "profile": settings.ai_harvest_profile,
        "os": {
            "system": platform.system(),
            "release": platform.release(),
            "machine": platform.machine(),
            "python_version": platform.python_version(),
        },
        "cpu": {
            "physical_cores": psutil.cpu_count(logical=False) or 1,
            "logical_cores": psutil.cpu_count(logical=True) or 1,
            "usage_percent": psutil.cpu_percent(interval=None),
        },
        "memory": {
            "total_mib": round(vm.total / _MIB, 1),
            "used_mib": round(vm.used / _MIB, 1),
            "available_mib": avail_ram_mib,
            "usage_percent": vm.percent,
        },
        "swap": {
            "total_mib": round(swap.total / _MIB, 1),
            "used_mib": round(swap.used / _MIB, 1),
            "free_mib": round(swap.free / _MIB, 1),
            "usage_percent": swap.percent,
        },
        "disk": {
            "mount": "/",
            "total_gib": round(disk.total / _GIB, 2),
            "used_gib": round(disk.used / _GIB, 2),
            "free_gib": round(disk.free / _GIB, 2),
            "usage_percent": disk.percent,
        },
        "gpu": _detect_gpu_status(),
        "tools": _detect_local_tools(),
        "guards": {
            "min_free_ram_mib_for_browser": settings.min_free_ram_mib_for_browser,
            "min_free_ram_mib_for_local_model": settings.min_free_ram_mib_for_local_model,
            "can_launch_browser": can_launch_browser,
            "can_launch_local_model": can_launch_local_model,
            "max_concurrent_subtasks": settings.max_concurrent_subtasks,
            "max_browser_contexts": settings.max_browser_contexts,
        },
    }
