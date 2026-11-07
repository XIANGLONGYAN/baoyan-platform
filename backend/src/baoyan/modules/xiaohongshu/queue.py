"""Compatibility import; durable wire IDs remain defined in baoyan.jobs."""
from baoyan.jobs import build_queue

__all__ = ["build_queue"]
