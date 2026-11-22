import hashlib
import os

import httpx2
from mcp.server import MCPServer

from .inbox import allowed, database, deliver, subscribe

server = MCPServer("baoyan-message-sources")


def owner():
    return os.environ["BAOYAN_MESSAGE_USER"]


@server.tool()
def list_sources() -> dict:
    """查看当前用户可选来源、已订阅来源和关键词。"""
    import json
    with database() as db:
        db.execute("BEGIN")
        sources = allowed(owner(), db=db)
        rows = db.execute("SELECT source, keywords FROM subscriptions WHERE owner=?", (owner(),))
        return {"available": sorted(sources), "subscriptions": {
            row["source"]: json.loads(row["keywords"]) for row in rows if row["source"] in sources}}


@server.tool()
def set_subscription(source: str, keywords: list[str]) -> str:
    """订阅来源，同时匹配全部关键词。再次调用将更新关键词。"""
    subscribe(owner(), source, keywords)
    return "已订阅"


@server.tool()
def unsubscribe(source: str) -> str:
    """停止接收此来源的新提醒。"""
    with database() as db:
        fields = (owner(), source)
        db.execute("DELETE FROM subscriptions WHERE owner=? AND source=?", fields)
        db.execute("DELETE FROM paused_subscriptions WHERE owner=? AND source=?", fields)
    return "已取消"


@server.tool()
def list_alerts(after_id: int = 0) -> list[dict]:
    """按编号返回当前用户的后续提醒，每批最多 100 条，created 为 UTC 时间。"""
    user = owner()
    with database() as db:
        db.execute("BEGIN")
        sources = sorted(allowed(user, db=db))
        placeholders = ", ".join("?" for _ in sources)
        return [dict(row) for row in db.execute(f"""SELECT id, source, event, content, created
            FROM alerts WHERE owner=? AND id>? AND source IN ({placeholders})
            ORDER BY id LIMIT 100""", (user, after_id, *sources))]


@server.tool()
def import_wechat_message(text: str) -> str:
    """导入用户主动转入的微信群文本，按微信来源订阅筛选。"""
    content = text.strip()
    if not 0 < len(content) <= 50000:
        raise ValueError("请输入 1 至 50000 字的消息")
    event = hashlib.sha256(content.encode()).hexdigest()
    deliver("wechat", event, content, owner())
    return "已处理"


@server.tool()
def import_wechat_article(url: str) -> dict:
    """读取微信公众号文章，保留原文链接，按订阅规则生成提醒。"""
    from .wechat import read_article
    result = read_article(url)
    deliver('wechat', result['url'], result['title']+'\n'+result['text'], owner())
    return result


if __name__ == "__main__":
    server.run()
