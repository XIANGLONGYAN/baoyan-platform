"""Temporary synthetic browser QA on port 18081. Never calls Xiaohongshu or a model.

Build frontend first. Run from repository root with the backend Python environment:
    backend/.venv/bin/python backend/tests/web_preview.py
Every task and the page itself clearly label this as synthetic test data.
Use keywords containing 等待 / 失败 / 空结果 / 部分 to exercise those states.
"""

from datetime import datetime, timezone
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from threading import Thread
import time

import uvicorn

from baoyan.accounts import AccountSettings
from baoyan.paths import PROJECT_ROOT
from baoyan.modules.xiaohongshu.schemas import Counts, Issue, ResearchResult, SourceRecord
from baoyan.modules.xiaohongshu.settings import Settings
from baoyan.modules.xiaohongshu.store import TaskStore
from baoyan.web import create_web_app


def main():
    build = PROJECT_ROOT / "frontend/dist"
    if not (build / "index.html").is_file():
        raise SystemExit("请先在frontend运行npm run build。")
    # All credentials here are synthetic; no real configuration or provider is read.
    os.environ.update(MODEL_API_BASE="https://synthetic.invalid/v1",
                      MODEL_API_KEY="synthetic-browser-preview-key", MODEL_NAME="synthetic-preview")
    with TemporaryDirectory(prefix="baoyan-browser-qa-") as folder:
        root = Path(folder)
        frontend = root / "frontend"
        shutil.copytree(build, frontend)
        page = frontend / "index.html"
        page.write_text(page.read_text().replace("<body>", '<body><div role="note" style="position:fixed;bottom:10px;left:50%;transform:translateX(-50%);z-index:9999;padding:8px 16px;border:1px solid #8a5b16;border-radius:7px;background:#fff8e9;color:#704609;font:12px sans-serif;max-width:90vw">界面验收：所有结果均为示例数据，不执行真实查询</div>'))
        settings = Settings(root / "state", "synthetic-browser-preview-api-token-only")
        store = TaskStore(settings.database)

        def execute(task_id: str):
            time.sleep(0.7)
            record = store.claim(task_id)
            if record is None:
                return
            title = record.request.question or " ".join(record.request.keywords)
            store.progress(task_id, "reading", ResearchResult(counts=Counts(searches=1)))
            if "等待" in title:
                # Synthetic worker observes cancellation just like the real worker.
                while not store.is_cancel_requested(task_id):
                    time.sleep(0.2)
                store.finish(task_id, "cancelled", ResearchResult(counts=Counts(searches=1)))
                return
            time.sleep(2)
            if "失败" in title:
                store.finish(task_id, "failed", ResearchResult(), Issue(code="LOGIN_REQUIRED", message="合成登录失败情境"))
                return
            sources = [] if "空结果" in title else [SourceRecord(
                note_id="synthetic_source_1", title="【示例资料】新闻传播面试准备记录",
                source_url="https://www.xiaohongshu.com/explore/synthetic_source_1", queries=record.request.keywords,
                fetched_at=datetime.now(timezone.utc).isoformat(), detail_read=True,
                text="【界面测试示例，并非真实小红书笔记】\n作者记录了专业阅读与英语表达的准备过程。\n<script>这只是待显示的普通文本，不应执行。</script>",
                image_urls=["https://synthetic.invalid/not-loaded.png"],
            )]
            result = ResearchResult(sources=sources, counts=Counts(searches=1, notes_read=len(sources), model_rounds=0, tool_calls=3),
                                    coverage="示例数据，仅用于界面验收。")
            if record.request.needs_model and sources:
                result.answer = "这是**界面验收用的合成总结**。资料涉及专业阅读与英语表达。[来源1](https://www.xiaohongshu.com/explore/synthetic_source_1)\n\n![不应加载的外部图片](https://synthetic.invalid/not-loaded.png)\n<script>window.syntheticLeak=true</script>"
            if "部分" in title:
                result.warnings = [Issue(code="UNREADABLE_SOURCE", message="合成的部分读取失败")]
                result.sources.append(SourceRecord(note_id="synthetic_source_2", title="【示例资料】只有搜索结果的笔记",
                    source_url="https://www.xiaohongshu.com/explore/synthetic_source_2", fetched_at=datetime.now(timezone.utc).isoformat(), detail_error="UPSTREAM_FAILURE"))
            if not sources:
                result.warnings.append(Issue(code="NO_RESULTS", message="合成的空结果情境"))
            status = "partial" if "部分" in title or (not sources and record.request.needs_model) else "succeeded"
            store.finish(task_id, status, result)

        def enqueue(task_id: str):
            Thread(target=execute, args=(task_id,), daemon=True).start()

        accounts = AccountSettings(root / "accounts", public_origin="http://127.0.0.1:18081")
        print(f"合成验收账号的本地验证邮件：{accounts.outbox}", flush=True)
        uvicorn.run(create_web_app(settings, account_settings=accounts, store=store, enqueue=enqueue, frontend_dir=frontend),
                    host="127.0.0.1", port=18081, access_log=False, proxy_headers=False)


if __name__ == "__main__":
    main()
