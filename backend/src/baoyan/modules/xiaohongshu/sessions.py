"""Lease a server-selected collector for the authenticated task owner."""
import asyncio
from contextlib import asynccontextmanager
import json
import os

from .connector.client import ConnectorError, XiaohongshuClient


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


if __name__ == "__main__":
    asyncio.run(probe_deployment())
