"""Configure a model locally and evaluate one cached comment sample."""

import argparse
import json
from pathlib import Path
from urllib.error import HTTPError, URLError

import comment_agent_loop as core
from model_session_config import prompt_config


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--session-dir", type=Path, required=True)
    parser.add_argument("--base-url")
    parser.add_argument("--model", default="")
    parser.add_argument("--provider", choices=["OpenAI", "DeepSeek"], default="OpenAI")
    args = parser.parse_args()
    session = args.session_dir
    # Reuse the manually inspected attribution sample for this first connection test.
    detail = json.loads((session / "trial-expanded.json").read_text(encoding="utf-8"))
    data = core.unpack(detail)
    threads = core.select_comments(data["comments"]["list"])
    config = prompt_config("确认并运行一篇缓存评估",
                           base_url=args.base_url, model=args.model, provider=args.provider,
                           notice="上次请求返回 HTTP 403，请核对本次 Key 与 API 地址。"
                           if args.provider == "OpenAI" and (session / "configured-model-review.json").exists()
                           and json.loads((session / "configured-model-review.json").read_text(
                               encoding="utf-8")).get("http_status") == 403 else "")
    core.PRIVATE = session
    metadata = {"provider": config["provider"], "base_url": config["base_url"],
                "model": config["model"], "sample": "6a0041820000000007011b8d",
                "comment_count": len(threads)}
    if config["provider"] == "OpenAI":
        metadata["reasoning_effort"] = "medium"
    try:
        result, usage = core.evaluate(threads, data["note"]["desc"], "王成威",
                                      "中国科学技术大学", config)
        report = {**metadata, "status": "complete", "usage": usage,
                  "evaluation": core.audit(result, threads)}
    except HTTPError as exc:
        report = {**metadata, "status": "api_error", "http_status": exc.code}
    except (URLError, TimeoutError):
        report = {**metadata, "status": "connection_error"}
    except (ValueError, KeyError, TypeError):
        report = {**metadata, "status": "invalid_model_response"}
    finally:
        config.clear()
    destination = session / "configured-model-review.json"
    temporary = destination.with_suffix(".tmp")
    temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(destination)
    print(json.dumps({key: value for key, value in report.items() if key != "evaluation"},
                     ensure_ascii=False), flush=True)
    return 0 if report["status"] == "complete" else 1


if __name__ == "__main__":
    raise SystemExit(main())
