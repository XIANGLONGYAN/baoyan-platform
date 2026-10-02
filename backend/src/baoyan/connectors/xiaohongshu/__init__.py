"""Small API-model connector backed by an external Xiaohongshu MCP service."""

from .client import ConnectorError, XiaohongshuClient

__all__ = ["ConnectorError", "XiaohongshuClient"]
