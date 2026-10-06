"""Let a configured API model use the read-only Xiaohongshu connector.

Run from the project using its Python environment, for example:
    uv run --project backend --extra model --frozen python backend/examples/xhs_api_model.py '先检查小红书登录状态'

Set MODEL_API_BASE, MODEL_API_KEY, MODEL_NAME and connector environment
variables before running. No model, paid provider or research strategy is
hard-coded. The compatible endpoint must implement Chat Completions function
calling, including tool_choice. Calls execute serially in the application.
Use HTTPS for remote model endpoints; HTTP is allowed only for local loopback
endpoints. Only the final answer is printed; credentials and raw transcripts
are not logged.
"""

from __future__ import annotations

import argparse
import asyncio
import sys

from baoyan.modules.xiaohongshu.connector.model import (
    ModelConfigurationError,
    ModelSettings,
    run_model,
)


async def run(args: argparse.Namespace) -> int:
    # Validate configuration before creating any network connection.
    settings = ModelSettings.from_env()
    if args.max_rounds < 1 or args.max_tool_calls < 0:
        raise ModelConfigurationError("max-rounds 必须至少为 1；max-tool-calls 不得为负数。")
    if not args.prompt.strip():
        raise ModelConfigurationError("请输入需要模型完成的任务。")

    from openai import AsyncOpenAI
    from baoyan.modules.xiaohongshu.connector.client import XiaohongshuClient

    async with AsyncOpenAI(
        base_url=settings.api_base,
        api_key=settings.api_key,
        timeout=60.0,
        max_retries=0,
    ) as model_client:
        async with XiaohongshuClient.from_env() as connector:
            result = await run_model(
                args.prompt,
                connector=connector,
                model_client=model_client,
                model_name=settings.model,
                max_rounds=args.max_rounds,
                max_tool_calls=args.max_tool_calls,
            )
    if result.answer:
        print(result.answer)
    if result.status != "completed":
        print(
            f"未完成：{result.reason}；模型请求 {result.model_rounds} 次，"
            f"工具请求 {result.tool_calls} 次。可缩小任务范围后重试。",
            file=sys.stderr,
        )
        return 3
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="让 API 模型调用小红书只读工具。")
    parser.add_argument("prompt", help="交给模型的任务描述")
    parser.add_argument("--max-rounds", type=int, default=6, help="模型请求上限（默认 6）")
    parser.add_argument("--max-tool-calls", type=int, default=12, help="工具请求上限（默认 12）")
    args = parser.parse_args()
    try:
        return asyncio.run(run(args))
    except ModelConfigurationError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("已停止。", file=sys.stderr)
        return 130
    except Exception as exc:
        # API and transport exception messages can include URLs or request data.
        print(
            f"执行失败（{type(exc).__name__}）。请检查模型配置、MCP服务和登录状态；"
            "此入口不输出原始异常或请求内容。",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
