"""Capability-only adapter for optional local Office drawing applications.

The publication workflow deliberately does not bundle an Office automation
bridge.  This module only reports whether common desktop applications are
discoverable, so callers can explain the boundary instead of pretending that
PowerPoint or WPS output is available.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any


def _roots() -> list[Path]:
    values = [os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"), os.environ.get("LOCALAPPDATA")]
    roots: list[Path] = []
    for value in values:
        if value:
            path = Path(value)
            if path not in roots:
                roots.append(path)
    return roots


def _first_existing(candidates: list[Path]) -> str | None:
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return None


def detect_office_adapter() -> dict[str, Any]:
    """Return a serialisable discovery result without launching an application."""

    candidates: dict[str, list[Path]] = {"powerpoint": [], "wps_presentation": []}
    for root in _roots():
        candidates["powerpoint"].extend(
            [
                root / "Microsoft Office" / "root" / "Office16" / "POWERPNT.EXE",
                root / "Microsoft Office" / "Office15" / "POWERPNT.EXE",
            ]
        )
        candidates["wps_presentation"].extend(
            [
                root / "Kingsoft" / "WPS Office" / "office6" / "wpp.exe",
                root / "WPS Office" / "office6" / "wpp.exe",
            ]
        )
    detected = {name: _first_existing(paths) for name, paths in candidates.items()}
    return {
        "bridge_available": False,
        "detected": detected,
        "reason": (
            "Office/PPT/WPS live control is intentionally outside schema v2. Use the editable Draw.io or SVG source; "
            "native Office import remains a manual downstream step."
        ),
    }
