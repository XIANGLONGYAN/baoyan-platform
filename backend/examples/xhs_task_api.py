"""Submit a bounded task to the local product API; never print access keys."""

import argparse
import json
import sys
import time
from urllib.parse import urlsplit

import httpx2

from baoyan.modules.xiaohongshu.schemas import ResearchRequest, TERMINAL_STATUSES
from baoyan.modules.xiaohongshu.settings import Settings


def main():
    parser = argparse.ArgumentParser(description="调用本机小红书查询任务API")
    parser.add_argument("--api-url", default="http://127.0.0.1:18080")
    parser.add_argument("--mode", choices=["collect", "research"], default="collect")
    parser.add_argument("--keyword", action="append", default=[])
    parser.add_argument("--question")
    parser.add_argument("--school")
    parser.add_argument("--discipline")
    parser.add_argument("--phase")
    parser.add_argument("--max-notes", type=int, default=3)
    parser.add_argument("--summarize", action="store_true")
    parser.add_argument("--no-wait", action="store_true")
    args = parser.parse_args()
    parsed = urlsplit(args.api_url)
    if parsed.hostname not in {"127.0.0.1", "localhost", "::1"} or parsed.scheme not in {"http", "https"} or parsed.username or parsed.password or parsed.query or parsed.fragment:
        parser.error("此示例只连接本机API，避免将本机令牌发送到其他服务。")
    request = ResearchRequest(mode=args.mode, question=args.question, keywords=args.keyword,
                              school=args.school, discipline=args.discipline, phase=args.phase,
                              summarize=args.summarize,
                              limits={"max_notes": args.max_notes, "max_searches": max(1, len(args.keyword)) if args.mode == "collect" else 3})
    settings = Settings.from_env()
    with httpx2.Client(base_url=args.api_url, headers={"Authorization": "Bearer " + settings.api_key},
                       timeout=15, trust_env=False, follow_redirects=False) as client:
        response = client.post("/api/xhs/tasks", json=request.model_dump(mode="json"))
        if response.status_code != 202:
            print(json.dumps(response.json(), ensure_ascii=False, indent=2), file=sys.stderr)
            return 1
        task = response.json()
        if not args.no_wait:
            deadline = time.monotonic() + request.limits.timeout_seconds + 60
            previous = None
            while task["status"] not in TERMINAL_STATUSES:
                stage = task["stage"]
                if stage != previous:
                    print(f"任务 {task['id']}：{stage}", file=sys.stderr)
                    previous = stage
                if time.monotonic() > deadline:
                    print(f"等待结束，任务仍可通过API查询：{task['id']}（未自动取消）。", file=sys.stderr)
                    return 3
                time.sleep(1)
                status = client.get(f"/api/xhs/tasks/{task['id']}")
                status.raise_for_status()
                task = status.json()
        print(json.dumps(task, ensure_ascii=False, indent=2))
        return 0 if args.no_wait or task["status"] == "succeeded" else 2


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (httpx2.HTTPError, ValueError):
        print("调用失败，请检查参数、API地址、令牌和服务状态。", file=sys.stderr)
        raise SystemExit(1)
