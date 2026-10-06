"""Local service entrypoints. uv --env-file explicitly loads project settings."""

import argparse
import json
import os
from pathlib import Path

from .settings import Settings


def main():
    parser = argparse.ArgumentParser(description="小红书查询模块内部API")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init", help="初始化私有任务目录及API令牌，输出路径但不显示密钥")
    serve = commands.add_parser("serve", help="启动本机API；后台任务需另启worker")
    serve.add_argument("--host", choices=["127.0.0.1", "localhost", "::1"], default="127.0.0.1")
    serve.add_argument("--port", type=int, default=18080)
    export = commands.add_parser("export-openapi", help="从实际路由和Pydantic模型导出OpenAPI")
    export.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    settings = Settings.from_env()
    if args.command == "init":
        from .store import TaskStore
        TaskStore(settings.database)
        print(json.dumps({"data_dir": str(settings.data_dir),
                          "api_token_source": "XHS_API_KEY" if os.environ.get("XHS_API_KEY") else str(settings.data_dir / "api_token")},
                         ensure_ascii=False))
    elif args.command == "serve":
        if not 1 <= args.port <= 65535:
            parser.error("port需在1至65535之间")
        import uvicorn
        from .api import create_app
        uvicorn.run(create_app(settings), host=args.host, port=args.port, access_log=False)
    else:
        from .api import create_app
        app = create_app(settings, enqueue=lambda _task_id: None)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(app.openapi(), ensure_ascii=False, indent=2) + "\n")
        print(str(args.output))


if __name__ == "__main__":
    main()
