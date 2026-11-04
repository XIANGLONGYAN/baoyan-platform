from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .config import ConfigError, environment_value
from .manifest import utc_now


@dataclass(frozen=True)
class FtqqResult:
    sent: bool
    status_code: int = 0
    error: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "sent": self.sent,
            "status_code": self.status_code,
            "error": self.error,
        }


def ftqq_settings(config: dict[str, Any]) -> dict[str, Any]:
    notifications = config.get("notifications") or {}
    if not isinstance(notifications, dict):
        raise ConfigError("[notifications] must be a table")
    raw = notifications.get("ftqq") or {}
    if not isinstance(raw, dict):
        raise ConfigError("[notifications.ftqq] must be a table")
    result = {
        "enabled": False,
        "endpoint": "https://sctapi.ftqq.com",
        "timeout_seconds": 20,
    }
    result.update(raw)
    return result


def resolve_sendkey(settings: dict[str, Any]) -> str:
    direct = str(settings.get("sendkey") or "").strip()
    env_name = str(settings.get("sendkey_env") or "").strip()
    if direct and env_name:
        raise ConfigError("Set only one of notifications.ftqq.sendkey/sendkey_env")
    if env_name:
        direct = str(environment_value(env_name) or "").strip()
    if bool(settings.get("enabled")) and not direct:
        raise ConfigError("FTQQ is enabled but no SendKey is configured")
    return direct


def _validate_endpoint(endpoint: str, *, allow_loopback_test: bool = False) -> str:
    parsed = urlparse(endpoint)
    host = (parsed.hostname or "").lower()
    if parsed.scheme == "https" and host == "sctapi.ftqq.com":
        return endpoint.rstrip("/")
    if (
        allow_loopback_test
        and parsed.scheme == "http"
        and host
        in {
            "127.0.0.1",
            "localhost",
            "::1",
        }
    ):
        return endpoint.rstrip("/")
    raise ConfigError("FTQQ endpoint must be https://sctapi.ftqq.com")


def send_ftqq(
    settings: dict[str, Any],
    *,
    title: str,
    description: str,
    allow_loopback_test: bool = False,
) -> FtqqResult:
    if not bool(settings.get("enabled")):
        return FtqqResult(False, error="ftqq_disabled")
    sendkey = resolve_sendkey(settings)
    endpoint = _validate_endpoint(
        str(settings.get("endpoint") or "https://sctapi.ftqq.com"),
        allow_loopback_test=allow_loopback_test,
    )
    url = f"{endpoint}/{urllib.parse.quote(sendkey, safe='')}.send"
    body = urllib.parse.urlencode(
        {"title": title[:128], "desp": description[:16_000]}
    ).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/x-www-form-urlencoded; charset=utf-8",
            "User-Agent": "paper-scraper/BrowserAct",
        },
    )
    try:
        with urllib.request.urlopen(
            request, timeout=float(settings.get("timeout_seconds", 20))
        ) as response:
            status = int(getattr(response, "status", 0) or 0)
            payload = response.read(32_000).decode("utf-8", errors="replace")
    except (OSError, urllib.error.URLError) as exc:
        return FtqqResult(False, error=f"{type(exc).__name__}: {exc}"[:1000])
    success = 200 <= status < 300
    if success:
        try:
            parsed = json.loads(payload)
            if isinstance(parsed, dict) and int(parsed.get("code", 0) or 0) != 0:
                success = False
        except (ValueError, TypeError):
            pass
    return FtqqResult(
        success,
        status_code=status,
        error="" if success else f"FTQQ rejected request: HTTP {status}",
    )


def append_notification_log(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    safe = dict(record)
    safe.setdefault("timestamp", utc_now())
    # A SendKey, cookie, password, or bearer value never belongs in this log.
    for key in list(safe):
        if any(
            value in key.lower() for value in ("sendkey", "password", "cookie", "token")
        ):
            safe[key] = "<redacted>"
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(safe, ensure_ascii=False) + "\n")
