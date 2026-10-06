#!/usr/bin/env python3
"""Compatibility launcher; implementation lives inside the Xiaohongshu module."""

from pathlib import Path
import runpy
import sys


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root / "backend/src"))
    # run_path keeps this standard-library launcher usable before SDK installation.
    runpy.run_path(str(root / "backend/src/baoyan/modules/xiaohongshu/connector/service.py"),
                   run_name="__main__")
