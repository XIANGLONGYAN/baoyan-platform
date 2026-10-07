from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
import sys

from .client import ConnectorError, PROJECT_ROOT, XiaohongshuClient
from .schemas import tool_definitions


async def run(args) -> int:
    if args.command == "tools":
        print(json.dumps(tool_definitions(), ensure_ascii=False, indent=2))
        return 0
    try:
        async with XiaohongshuClient.from_env() as client:
            if args.command == "status":
                result = await client.call_tool("xhs_check_login", {})
            elif args.command == "login":
                result = {"ok": True, "data": await client.login_qr(Path(args.output))}
            else:
                result = await client.call_tool("xhs_search", {"keyword": args.keyword, "limit": args.limit})
                if args.read_first and result.get("ok"):
                    notes = result["data"]["notes"]
                    readable = next((n for n in notes if n.get("note_ref")), None)
                    result = await client.call_tool("xhs_read_note", {"note_ref": readable["note_ref"]}) if readable else result
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0 if result.get("ok") else 1
    except ConnectorError as exc:
        print(json.dumps(exc.as_result(), ensure_ascii=False), file=sys.stderr)
        return 1
    except (ValueError, OSError):
        print("配置或本地文件不可用，请检查环境变量与运行目录。", file=sys.stderr)
        return 1


def main() -> None:
    parser = argparse.ArgumentParser(description="Read-only Xiaohongshu MCP connector")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("tools", help="Print model-facing function definitions; no connection")
    commands.add_parser("status", help="Check site login through MCP")
    login = commands.add_parser("login", help="Save an operator login QR image locally")
    login.add_argument("--output", default=str(PROJECT_ROOT / "var/xhs-mcp/login.png"))
    search = commands.add_parser("search", help="Search the current visible result page")
    search.add_argument("keyword")
    search.add_argument("--limit", type=int, default=5)
    search.add_argument("--read-first", action="store_true", help="Read first accessible result in the same session")
    args = parser.parse_args()
    try:
        raise SystemExit(asyncio.run(run(args)))
    except KeyboardInterrupt:
        raise SystemExit(130)


if __name__ == "__main__":
    main()
