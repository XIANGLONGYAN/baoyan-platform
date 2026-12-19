"""Lease a server-selected collector for the authenticated task owner."""
import asyncio
from contextlib import asynccontextmanager, redirect_stderr, redirect_stdout
import json
import os

from .connector.client import LOGIN_FAILURE_STAGES, ConnectorError, XiaohongshuClient


def personal_sessions():
    return bool(os.environ.get("XHS_SESSION_SOCKET"))


@asynccontextmanager
async def session_request(owner, action, *, replace_qr=None):
    path = os.environ.get("XHS_SESSION_SOCKET")
    writer = None
    try:
        try:
            async with asyncio.timeout(35 if action == "qr" else 10):
                connect = getattr(asyncio, "open_unix_connection", None)
                if connect is None:
                    raise OSError("Personal collector transport unavailable")
                reader, writer = await connect(path, limit=800_000)
                payload = {"owner": owner, "action": action, "replace_qr": replace_qr}
                if action == "qr":
                    payload["qr_error_details"] = True
                writer.write(json.dumps(payload).encode() + b"\n")
                await writer.drain()
                binding = json.loads(await reader.readline())
                if binding.get("busy"):
                    raise ConnectorError("TASK_LIMIT_REACHED", "个人采集器当前已满，请稍后重试。")
        except (OSError, TimeoutError, ValueError, KeyError):
            raise ConnectorError("CONNECTION_FAILED", "个人采集器暂时不可用，请稍后重试。") from None
        yield binding
    finally:
        if writer:
            writer.close()


@asynccontextmanager
async def owner_client(owner, *, recovered=False, probe=False):
    if not personal_sessions():
        demo_owner = os.environ.get("XHS_RECOVERY_DEMO_OWNER_ID") or ""
        if demo_owner and owner != demo_owner:
            raise ConnectorError(
                "DEMO_COLLECTOR_FORBIDDEN",
                "当前演示采集器仅绑定指定操作者，无法为其他账号提供会话。",
            )
        async with XiaohongshuClient.from_env() as client:
            yield client
        return
    if probe:
        action = "probe"
    elif recovered:
        action = "recovered_lease"
    else:
        action = "lease"
    async with session_request(owner, action) as binding:
        connector = XiaohongshuClient(f"http://127.0.0.1:{binding['port']}/mcp",
                                      token=binding["token"], corroborate_logout=binding["prior_login"])
        async with connector as client:
            yield client


async def probe_deployment():
    if not personal_sessions():
        raise RuntimeError("Personal session socket is required")
    async with owner_client("deployment-health-check") as client:
        # A real browser login check validates browser dependencies and cache.
        # A fresh probe owner is intentionally logged out.
        result = await client.check_login()
        if result.get("status") not in {"logged_in", "not_logged_in"}:
            raise RuntimeError("Personal collector login check was inconclusive")


def deployment_failure_stage(error: Exception) -> str:
    if not isinstance(error, ConnectorError):
        return "probe_inconclusive"
    if error.code == "UPSTREAM_ERROR" and error.probe_stage in LOGIN_FAILURE_STAGES:
        return error.probe_stage
    return {
        "TASK_LIMIT_REACHED": "probe_busy",
        "CONNECTION_FAILED": "probe_connection_failed",
        "INCOMPATIBLE_SERVER": "probe_incompatible_server",
        "UPSTREAM_FAILURE": "probe_transport_failed",
        "UPSTREAM_TIMEOUT": "probe_upstream_timeout",
        "VERIFICATION_REQUIRED": "probe_verification_required",
        "UPSTREAM_ERROR": "probe_upstream_error",
        "LOGIN_REQUIRED": "probe_login_required",
        "UPSTREAM_RATE_LIMITED": "probe_rate_limited",
    }.get(error.code, "probe_inconclusive")


def _probe_main() -> None:
    # deploy.py accepts one fixed stage on stderr. Suppress SDK/transport output.
    try:
        with open(os.devnull, "w") as sink, redirect_stdout(sink), redirect_stderr(sink):
            asyncio.run(probe_deployment())
    except Exception as error:
        raise SystemExit(f"XHS deployment probe failed [{deployment_failure_stage(error)}]") from None


if __name__ == "__main__":
    _probe_main()
