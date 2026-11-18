import hashlib
import os
import re
from urllib.parse import urlsplit

import httpx2
from bs4 import BeautifulSoup
from mcp.server import MCPServer

from .inbox import allowed, database, deliver, subscribe

server = MCPServer("baoyan-message-sources")


def owner():
    return os.environ["BAOYAN_MESSAGE_USER"]


@server.tool()
def list_sources() -> dict:
    """查看当前用户可选来源、已订阅来源和关键词。"""
    import json
    sources = allowed(owner())
    with database() as db:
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
        db.execute("DELETE FROM subscriptions WHERE owner=? AND source=?", (owner(), source))
    return "已取消"


@server.tool()
def list_alerts(after_id: int = 0) -> list[dict]:
    """按编号返回当前用户的后续提醒，每批最多 100 条，created 为 UTC 时间。"""
    user = owner()
    sources = sorted(allowed(user))
    placeholders = ", ".join("?" for _ in sources)
    with database() as db:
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
    parsed = urlsplit(url)
    if (parsed.scheme != "https" or parsed.netloc != "mp.weixin.qq.com"
            or not re.fullmatch(r"/s(?:/[A-Za-z0-9_-]+)?", parsed.path)):
        raise ValueError("请输入 mp.weixin.qq.com 的 HTTPS 文章链接")
    with httpx2.stream("GET", url, follow_redirects=False, timeout=10) as response:
        response.raise_for_status()
        data = bytearray()
        for chunk in response.iter_bytes():
            data.extend(chunk)
            if len(data) > 4_000_000:
                raise ValueError("文章超过读取上限")
    soup = BeautifulSoup(data.decode("utf-8", errors="replace"), "html.parser")
    title = soup.select_one("#activity-name")
    body = soup.select_one("#js_content")
    if not title or not body or not body.get_text(strip=True):
        raise ValueError("文章正文不可读，请转入原文文本")
    heading = title.get_text(strip=True)
    article = body.get_text(" ", strip=True)
    deadlines = re.findall(r"[^。！？]{0,50}(?:截止|截至)[^。！？]{0,80}", article)
    deliver("wechat", parsed._replace(fragment="").geturl(), heading + "\n" + article, owner())
    return {"title": heading, "text": article, "url": url, "deadline_excerpts": deadlines}


if __name__ == "__main__":
    server.run()
