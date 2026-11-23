"""Run with a Playwright Chromium installation: python extensions/local-reader/tests/test_browser.py."""

from pathlib import Path
from tempfile import TemporaryDirectory
import json
import datetime
import ssl
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SITE = "http://localhost:5173"
URL = "https://www.zhihu.com/question/12/answer/34"
ITEM = "feefc5c7-2e95-4694-b19d-b6d18704d7c3"
NOTE = "https://www.xiaohongshu.com/explore/abcdef0123456789abcdef01"
WECHAT = "https://mp.weixin.qq.com/s/AbC-01"


def run():
    with TemporaryDirectory() as profile, sync_playwright() as pw:
        state = dict(
            user="first", active=True, url=URL, login=False, source_opens=0, variant=""
        )

        def mock(route):
            url = route.request.url
            if url.startswith(SITE + "/web-api/"):
                value = (
                    {"id": state["user"]}
                    if url.endswith("/auth/me")
                    else {
                        "id": ITEM,
                        "active": state["active"],
                        "kind": {URL: "zhihu", NOTE: "xhs", WECHAT: "wechat"}[
                            state["url"]
                        ],
                        "url": state["url"],
                    }
                )
                return route.fulfill(
                    content_type="application/json", body=json.dumps(value)
                )
            if url.startswith(SITE):
                return route.fulfill(
                    content_type="text/html",
                    body="<html><title>workbench</title></html>",
                )
            route.abort()

        def article(url):
            if url.endswith("/favicon.ico"):
                return b""
            state["source_opens"] += 1
            if state["login"]:
                html = '<div class="SignFlowModal">请登录</div>'
            elif url == URL:
                html = "".join(
                    f'<div class="AnswerItem" data-zop=\'{{"itemId":"{i}"}}\'><div class="RichContent-inner"><span class="RichText">{t}</span></div></div>'
                    for i, t in [("35", "other answer"), ("34", "target answer")]
                )
            elif url == WECHAT:
                html = '<div id="js_content">微信正文<span style="display:none">隐藏文字</span></div><div>其他文章</div>'
            elif url == NOTE:
                html = '<div id="noteContainer"><div id="detail-desc">笔记正文</div></div><aside>推荐笔记</aside>'
                if state["variant"] == "different-note":
                    html = (
                        '<link rel="canonical" href="https://www.xiaohongshu.com/explore/111111111111111111111111">'
                        + html
                    )
            else:
                html = "<main>no article</main>"
            if state["variant"] == "collapsed":
                html = html.replace(
                    'class="AnswerItem"', 'class="AnswerItem is-collapsed"'
                )
            return html.encode()

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                body = article("https://" + self.headers["Host"] + self.path)
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "local-reader-test")])
        now = datetime.datetime.now(datetime.timezone.utc)
        cert = (
            x509.CertificateBuilder()
            .subject_name(name)
            .issuer_name(name)
            .public_key(key.public_key())
            .serial_number(1)
            .not_valid_before(now - datetime.timedelta(minutes=1))
            .not_valid_after(now + datetime.timedelta(days=1))
            .sign(key, hashes.SHA256())
        )
        pem = Path(profile) / "test.pem"
        pem.write_bytes(
            cert.public_bytes(serialization.Encoding.PEM)
            + key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            )
        )
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(pem)
        server.socket = tls.wrap_socket(server.socket, server_side=True)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        rules = ", ".join(
            "MAP " + host + " 127.0.0.1:" + str(server.server_port)
            for host in ["www.zhihu.com", "www.xiaohongshu.com", "mp.weixin.qq.com"]
        )
        ctx = pw.chromium.launch_persistent_context(
            Path(profile) / "browser",
            channel="chromium",
            headless=True,
            ignore_default_args=["--disable-extensions"],
            args=[
                "--enable-unsafe-extension-debugging",
                "--no-proxy-server",
                "--ignore-certificate-errors",
                "--host-resolver-rules="
                + rules
                + ", MAP * ~NOTFOUND, EXCLUDE localhost",
            ],
        )
        ctx.route(SITE + "/**", mock)
        page = ctx.pages[0]
        page.goto(SITE)
        page.evaluate("""() => {
            document.documentElement.dataset.yanluReaderUser='first';
            window.run = (action,url,itemId,userId) => {
              const c=new MessageChannel(), requestId=crypto.randomUUID();
              window.messages=[];
              c.port1.onmessage=e=>window.messages.push(e.data);
              window.postMessage({channel:'yanlu-local-reader-v1',action,url,itemId,userId,requestId},location.origin,[c.port2]);
            };
        }""")

        def start(action="read", user=None):
            page.evaluate(
                "args => window.run(...args)",
                [action, state["url"], ITEM, user or state["user"]],
            )

        def result(status):
            try:
                page.wait_for_function(
                    "s=>window.messages.some(x=>x.status===s)",
                    arg=status,
                    timeout=12000,
                )
            except Exception as exc:
                detail = []
                for p in ctx.pages[1:]:
                    source = (
                        (ROOT / "reader.js")
                        .read_text(encoding="utf-8")
                        .replace("export function", "function")
                    )
                    detail.append(
                        (
                            p.url,
                            p.evaluate(
                                "() => {"
                                + source
                                + ";return inspectPage(identify(location.href),location.href,location.href,true).status}"
                            ),
                        )
                    )
                raise AssertionError(
                    (status, state, detail, page.evaluate("window.messages"))
                ) from exc
            return page.evaluate("s=>window.messages.find(x=>x.status===s)", status)

        # Load after navigation, as happens when the user installs from an already open workbench.
        cdp = ctx.browser.new_browser_cdp_session()
        extension = cdp.send("Extensions.loadUnpacked", {"path": str(ROOT)})
        tabs = cdp.send(
            "Target.getTargets",
            {"filter": [{"type": "tab", "exclude": False}, {"exclude": True}]},
        )["targetInfos"]
        target_id = next(tab["targetId"] for tab in tabs if tab["url"].startswith(SITE))
        action = {"id": extension["id"], "targetId": target_id}
        worker = (
            ctx.service_workers[0]
            if ctx.service_workers
            else ctx.wait_for_event("serviceworker", timeout=8000)
        )
        worker.evaluate("() => chrome.runtime.getManifest()")
        cdp.send("Extensions.triggerAction", action)
        page.wait_for_timeout(400)
        start("ping")
        result("ready")
        for url, expected in [
            (URL, "target answer"),
            (WECHAT, "微信正文"),
            (NOTE, "笔记正文"),
        ]:
            state["url"] = url
            start()
            data = result("ok")
            assert (
                data["text"] == expected
                and data["requestedUrl"] == url
                and not data["truncated"]
            )
        for url, variant in [(NOTE, "different-note"), (URL, "collapsed")]:
            state.update(url=url, variant=variant)
            start()
            assert "text" not in result("unavailable")
        state["variant"] = ""
        state.update(url=URL, login=True)
        start()
        result("login_required")
        target = next(p for p in ctx.pages if p.url == URL)
        state["login"] = False
        target.reload()
        assert result("ok")["text"] == "target answer"
        state["login"] = True
        start()
        result("login_required")
        target = next(p for p in ctx.pages if p.url == URL)
        state.update(active=False,login=False)
        target.reload()
        assert "text" not in result("cancelled")
        state["active"] = True
        state["login"] = True
        start()
        result("login_required")
        state["user"] = "second"
        page.evaluate("document.documentElement.dataset.yanluReaderUser='second'")
        result("cancelled")
        before = state["source_opens"]
        start("ping")
        result("unpaired")
        cdp.send("Extensions.triggerAction", action)
        page.wait_for_timeout(300)
        start()
        result("unpaired")
        assert state["source_opens"] == before
        page.evaluate("document.documentElement.dataset.yanluReaderUser='first'")
        state.update(user="first", active=False)
        start()
        result("cancelled")
        assert state["source_opens"] == before
        ctx.close()
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    run()
    print(
        "Passed: pairing, exact saved article, three sites, hidden text, login/resume, logout, revoked bookmark."
    )
