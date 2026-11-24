# 知乎关注自然调度验收

2026-11-24，实验在隔离 Linux 数据目录运行 `4d9412fe78125a0c92825d5ccd90842169425d30`。从实际工作台 Cookie API 创建和启用「保研 面试」，启动部署使用的 Huey worker 入口，等自然调度到期。功能代码保持该版本。

- [Huey 日志节选](worker.txt)显示单 worker 启用周期任务，09:12:54 UTC 自然入队关注检查。未主动派发本次真实请求。
- [知乎响应投影](provider.jsonl)由同一个 worker 在官方连接器返回后写出。09:12:55 UTC 免费额度项为正，随后一次真实搜索成功。保留官方返回的内容类型、内容 ID、公开 URL、标题和命中词附近的短摘录，删除身份字段、链接参数及无关正文。响应数据摘要和摘录原值摘要用于记录捕获结果。完整响应未落盘。
- [收件箱回读](inbox.json)保存了两个 Cookie 会话的对照结果。本人得到三条未读线索，标记一条已读后再次取回确认保存。另一账号先读回零条，再用「保研 面试 冰箱折纸」及同一份脱敏响应离线走连接器、筛选和写入，仍得到零条，该对照无外部请求。真实返回三条均命中，因此不相关候选由离线对照验证。

有效凭据和免费额度检查来自真实调用。鉴权失败暂停由现有测试覆盖。香港部署的凭据、真实生产定时投递和后续周期需由部署方验证。

## 离线复核

从仓库根目录运行下面的命令。它通过 PR 的连接器和定时关注筛选函数重算已交付的响应数据，并对照本人收件箱与控制查询。使用合成凭据和内存 HTTP 响应。

```bash
uv run --project backend --extra api --extra model --frozen python - <<'PY'
import asyncio
import hashlib
import json
from pathlib import Path

import httpx2
from baoyan.modules.information_search.follow_runner import collect_zhihu
from baoyan.modules.zhihu.connector import ZhihuSearch

root = Path("docs/verification/zhihu-follow")
report = json.loads((root / "inbox.json").read_bytes())
for name, digest in report["artifacts_sha256"].items():
    contents = (root / name).read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(contents).hexdigest() == digest
events = [json.loads(line) for line in (root / "provider.jsonl").read_bytes().splitlines()]
quota, search = [row for row in events if row.get("phase") == "response"]
assert quota["http_status"] == search["http_status"] == 200
assert quota["provider_code"] == search["provider_code"] == 0

def replay(request):
    response = quota if request.url.path.endswith("/quota") else search
    return httpx2.Response(200, json={"Code": 0, "Data": response["data"]})

async def verify():
    client = ZhihuSearch("x" * 40, transport=httpx2.MockTransport(replay))
    matching, _ = await collect_zhihu(report["query"], client)
    different, _ = await collect_zhihu(report["offline_control"]["query"], client)
    assert {row[2] for row in matching} == {row["url"] for row in report["personal_inbox"]}
    assert len(matching) == 3 and not different

asyncio.run(verify())
PY
```
