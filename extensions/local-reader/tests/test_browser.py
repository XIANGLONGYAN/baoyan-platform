"""Verify the built reader ZIP against local synthetic pages and the library API."""

from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote, urlsplit
import json
import os
import datetime
import ssl
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch
from zipfile import ZipFile

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

from playwright.sync_api import sync_playwright
from fastapi import FastAPI
from fastapi.testclient import TestClient

from baoyan.modules.xiaohongshu.library.api import create_router
from baoyan.modules.xiaohongshu.library.organization import LinkInput, link_data
from baoyan.modules.xiaohongshu.library.store import LibraryStore

ROOT = Path(__file__).resolve().parents[1]
DIST = Path(os.environ.get("BAOYAN_FRONTEND_DIST", ROOT.parents[1] / "frontend/dist"))
PACKAGE = DIST / "assets/local-article-reader.zip"
SITE = "https://yanluai.cn"
PREVIEW = "--preview-18486" in sys.argv
if PREVIEW:
    SITE = "http://127.0.0.1:18486"
    PACKAGE = ROOT.parents[1] / "var/reader-preview-18486/assets/local-article-reader.zip"
URL = "https://www.zhihu.com/question/12/answer/34"
BARE = "https://zhihu.com/question/12/answer/34"
ITEM = "feefc5c7-2e95-4694-b19d-b6d18704d7c3"
NOTE = "https://www.xiaohongshu.com/explore/abcdef0123456789abcdef01"
WECHAT = "https://mp.weixin.qq.com/s/AbC-01"
WECHAT_SECOND = "https://mp.weixin.qq.com/s?__biz=fixture+1%2F%3D%3D&mid=123&idx=1&sn=ab&chksm=cd"
COLUMN = "https://zhuanlan.zhihu.com/p/62"
COLUMN_SECOND = "https://zhuanlan.zhihu.com/p/63"
SIGNIN = "https://www.zhihu.com/signin"


def check_preview_origins(ctx, cdp, extension_id, worker):
    attempts = []

    def synthetic(route):
        if urlsplit(route.request.url).path == "/web-api/auth/me":
            attempts.append(route.request.url)
            return route.fulfill(json={"id": "first"})
        return route.fulfill(content_type="text/html", body="<html><body></body></html>")

    for origin in ("http://127.0.0.1:18476", "http://127.0.0.1:5173",
                   "http://localhost:18486", "https://yanluai.cn", SITE):
        tab = ctx.new_page()
        tab.route("**/*", synthetic)
        tab.goto(origin + "/research")
        if origin != SITE:  # Other origins cannot pair even when they imitate a signed-in page.
            tab.evaluate("document.documentElement.dataset.yanluReaderUser='first'")
        tab.bring_to_front()
        target = next(item for item in cdp.send(
            "Target.getTargets", {"filter": [{"type": "tab", "exclude": False}, {"exclude": True}]}
        )["targetInfos"] if item["url"] == tab.url)
        cdp.send("Extensions.triggerAction", {"id": extension_id, "targetId": target["targetId"]})
        badge = worker.evaluate("""async () => {
          const [{id:tabId}] = await chrome.tabs.query({active:true, lastFocusedWindow:true});
          for (let i=0; i<100; ++i) {
            const badge = await chrome.action.getBadgeText({tabId});
            if (badge) return badge;
            await new Promise(resolve => setTimeout(resolve, 25));
          }
        }""")
        assert badge == "!", (origin, badge)
        assert not worker.evaluate("async () => (await chrome.storage.local.get('binding')).binding")
        assert not attempts
        tab.close()


def run():
    with TemporaryDirectory() as profile, sync_playwright() as pw:
        state = dict(
            user="first", active=True, url=URL, login=False, source_opens=0, variant="", item_id=ITEM,
            body_writes=0,
        )
        library = LibraryStore(Path(profile) / "reader.sqlite3")
        library.init()
        backend = FastAPI()
        backend.include_router(create_router(library, None, None, lambda: "first"))
        api = TestClient(backend)

        def mock(route):
            url = route.request.url
            path = urlsplit(url).path
            if path.startswith("/assets/"):
                return route.fulfill(path=DIST / "assets" / Path(path).name)
            if path == "/research/library":
                return route.fulfill(path=DIST / "index.html")
            if url.startswith(SITE + "/web-api/"):
                item_path = "/web-api/information-library/items/" + state["item_id"]
                if state["item_id"] != ITEM and path in (item_path, item_path + "/body"):
                    if route.request.method == "PATCH":
                        state["body_writes"] += 1
                    response = api.request(route.request.method, path, json=route.request.post_data_json)
                    return route.fulfill(status=response.status_code, content_type="application/json", body=response.text)
                if path == "/web-api/auth/me":
                    value = {"id": state["user"], "email": "synthetic@example.com",
                             "display_name": "合成验收", "is_active": True, "is_verified": True}
                elif path == item_path:
                    value = {
                        "id": state["item_id"],
                        "active": state["active"],
                        "kind": {URL: "zhihu", BARE: "zhihu", COLUMN: "zhihu", COLUMN_SECOND: "zhihu", NOTE: "xhs",
                                 WECHAT: "wechat", WECHAT_SECOND: "wechat"}[
                            state["url"]
                        ],
                        "url": state["url"],
                    }
                elif path == "/web-api/information-library/items":
                    if state["item_id"] != ITEM:
                        response = api.get(path + "?" + urlsplit(url).query)
                        return route.fulfill(status=response.status_code, content_type="application/json", body=response.text)
                    value = {"items": [], "total": 0, "tags": []}
                elif path.endswith(("/folders", "/summaries", "/xhs/tasks")):
                    value = []
                else:
                    value = {}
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
            elif url in (URL, BARE):
                html = '<head><link rel="canonical" href="/question/12"></head>' + "".join(
                    f'<div class="AnswerItem" data-zop=\'{{"itemId":"{i}"}}\'><div class="RichContent-inner"><span class="RichText">{t}</span></div></div>'
                    for i, t in [("35", "other answer"), ("34", "target answer")]
                )
            elif url in (WECHAT, WECHAT_SECOND):
                if state["variant"].startswith("unicode"):
                    text = ("中" * 39999 if state["variant"] == "unicode-limit" else "中" * 39998 + "𠀀")
                    text += "😀" if state["variant"] == "unicode-limit" else "😀超出"
                    html = f'<div id="js_content">{text}</div>'
                else:
                    html = '<div id="js_content">微信正文<span style="display:none">隐藏文字</span></div><div>其他文章</div>'
            elif url in (COLUMN, COLUMN_SECOND):
                html = '<article><div class="Post-RichText">column text</div></article>'
            elif url == NOTE:
                html = '<div id="noteContainer"><div id="detail-desc">笔记正文</div></div><aside>推荐笔记</aside>'
                if state["variant"] == "different-note":
                    html = (
                        '<link rel="canonical" href="https://www.xiaohongshu.com/explore/111111111111111111111111">'
                        + html
                    )
            else:
                html = "<main>no article</main>"
            if state["variant"] == "conflicting-answer":
                html = html.replace(
                    'data-zop=\'{"itemId":"34"}\'>',
                    'data-zop=\'{"itemId":"34"}\' data-answer-id="35">'
                    '<meta itemprop="url" content="/question/12/answer/35">',
                )
            elif state["variant"] == "different-column":
                html = '<head><link rel="canonical" href="/p/63"></head>' + html
            elif state["variant"] == "collapsed":
                html = html.replace(
                    'class="AnswerItem"', 'class="AnswerItem is-collapsed"'
                )
            return html.encode()

        slow_resource = threading.Event()

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                url = "https://" + self.headers["Host"] + self.path
                if self.path == '/slow-image.gif':
                    slow_resource.wait(20)
                    self.send_response(204)
                    self.end_headers()
                    return
                if url == BARE and state["variant"] == "bare-redirect":
                    self.send_response(302)
                    self.send_header("Location", URL)
                    self.end_headers()
                    return
                if url in (COLUMN, COLUMN_SECOND) and state["login"]:
                    self.send_response(302)
                    self.send_header("Location", SIGNIN)
                    self.end_headers()
                    return
                body = article(url)
                if state['variant'] == 'interactive':
                    body += b'<img src="/slow-image.gif">'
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
            for host in ["www.zhihu.com", "zhihu.com", "zhuanlan.zhihu.com", "www.xiaohongshu.com", "mp.weixin.qq.com"]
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
              window.resumeReader = () => c.port1.postMessage({action:'resume'});
              window.messages=[];
              c.port1.onmessage=e=>window.messages.push(e.data);
              window.postMessage({channel:'yanlu-local-reader-v2',action,url,itemId,userId,requestId},location.origin,[c.port2]);
            };
        }""")

        def start(action="read", user=None):
            page.evaluate(
                "args => window.run(...args)",
                [action, state["url"], state["item_id"], user or state["user"]],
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
        extension_dir = Path(profile) / "packaged-reader"
        extension_dir.mkdir()
        with ZipFile(PACKAGE) as archive:
            for file in ("bridge.js", "worker.js"):
                script = archive.read(file).decode()
                assert SITE in script and "http://localhost" not in script
                if PREVIEW:
                    assert "https://yanluai.cn" not in script and ":18476" not in script
                else:
                    assert "http://127.0.0.1" not in script
            archive.extractall(extension_dir)
        extension = cdp.send("Extensions.loadUnpacked", {"path": str(extension_dir)})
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
        manifest = worker.evaluate("() => chrome.runtime.getManifest()")
        if PREVIEW:
            assert manifest["content_scripts"][0]["include_globs"] == [SITE + "/*"]
            assert manifest["content_scripts"][0]["matches"] == ["http://127.0.0.1/*"]
            check_preview_origins(ctx, cdp, extension["id"], worker)
            print("Preview refused other ports, localhost alias, production and unsigned page.")
        else:
            assert all(url.startswith("https://") for url in manifest["host_permissions"])
            assert all(url.startswith("https://") for script in manifest["content_scripts"] for url in script["matches"])
        with ctx.expect_page() as popup:
            cdp.send("Extensions.triggerAction", action)
        setup = popup.value
        with setup.expect_event("close"):
            setup.get_by_role("button", name="连接并返回工作台").click()
        start("ping")
        result("ready")
        existing_zhihu = ctx.new_page()
        existing_zhihu.goto("https://www.zhihu.com/")
        existing_zhihu.locator("body").evaluate("(body) => body.innerHTML = '<div class=AppHeader-profile><button>旧标签个人菜单</button></div>'")
        with ctx.expect_page() as zhihu_page:
            start("zhihu-status")
        zhihu = zhihu_page.value
        zhihu.wait_for_url(SIGNIN)
        zhihu.locator("body").evaluate("(body) => body.innerHTML = '<main class=SignFlow>登录</main>'")
        page.wait_for_function("messages.some(x => x.status === 'zhihu-state' && x.state === 'not_logged_in')")
        zhihu.goto("https://www.zhihu.com/")
        zhihu.locator("body").evaluate("(body) => body.innerHTML = '<div class=AppHeader-profile><button>个人菜单</button></div>'")
        page.wait_for_function("messages.some(x => x.status === 'zhihu-state' && x.state === 'logged_in')")
        states = page.evaluate("messages.filter(x => x.status === 'zhihu-state')")
        assert all(set(state) == {"status", "state", "requestId"} for state in states)
        # A stale profile header can coexist with a newly visible sign-in prompt.
        zhihu.locator("body").evaluate("""(body) => body.insertAdjacentHTML('beforeend',
            '<div hidden class="AppHeader-login"></div><div class="AppHeader-login">登录</div>')""")
        page.wait_for_function("messages.filter(x => x.status === 'zhihu-state').at(-1)?.state === 'unknown'")
        zhihu.locator("body").evaluate("(body) => body.querySelectorAll('.AppHeader-login').forEach(el => el.hidden = true)")
        page.wait_for_function("messages.filter(x => x.status === 'zhihu-state').at(-1)?.state === 'logged_in'")
        # A slow workspace account check for a sign-out must not overwrite
        # a later, independently confirmed login on the same official tab.
        waiting = []
        page.route(SITE + "/web-api/auth/me", lambda route: waiting.append(route), times=1)
        zhihu.locator("body").evaluate("(body) => body.innerHTML = '<main class=SignFlow>登录</main>'")
        for _ in range(100):
            if waiting:
                break
            page.wait_for_timeout(100)
        assert len(waiting) == 1
        page.evaluate("window.messages=[]")
        zhihu.locator("body").evaluate("(body) => body.innerHTML = '<div class=AppHeader-profile><button>个人菜单</button></div>'")
        page.wait_for_function("messages.some(x => x.status === 'zhihu-state' && x.state === 'logged_in')")
        waiting[0].fulfill(json={"id": state["user"]})
        page.wait_for_timeout(400)
        assert page.evaluate("messages.map(x => x.state)") == ["logged_in"]
        zhihu.close()
        existing_zhihu.close()
        result("zhihu-done")
        print("Zhihu sign-in and logged-in states update on one connection without returning profile data.")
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
        print("Reader ZIP bound and read the verified article on each of three synthetic sites.")
        for variant in ("", "bare-redirect"):
            state.update(url=BARE, variant=variant, login=False)
            start()
            data=result("ok")
            assert data["text"]=="target answer" and data["requestedUrl"]==BARE
        print("Apex Zhihu reads directly and follows its same-article www redirect.")
        state.update(url=URL,variant="")
        state.update(url=URL, login=True, variant='interactive')
        start()
        assert 'text' not in result('login_required')
        slow_resource.set()
        state.update(login=False, variant='')
        for source_tab in ctx.pages[1:]:
            source_tab.reload()
        page.evaluate('window.resumeReader()')
        assert result('ok')['text'] == 'target answer'
        print('Interactive login gate detected without publishing a transient article.')
        for url, variant in [
            (NOTE, "different-note"), (URL, "collapsed"), (URL, "conflicting-answer"),
            (COLUMN, "different-column"),
        ]:
            state.update(url=url, variant=variant)
            start()
            assert "text" not in result("unavailable")
        for variant, expected, truncated in [
            ("unicode-limit", "中" * 39999 + "😀", False),
            ("unicode-over", "中" * 39998 + "𠀀😀", True),
        ]:
            # Each exact saved article needs an independent body row.
            source_url = WECHAT_SECOND if truncated else WECHAT
            label = "筛选补读实验 " + variant
            entry = library.capture("first", link_data(LinkInput(url=source_url, title=label)))
            item_id = str(entry.id)
            state.update(url=source_url, variant=variant, item_id=item_id)
            workbench = ctx.new_page()
            with workbench.expect_response(
                lambda r: r.url.endswith(f"/items/{item_id}/body") and r.request.method == "PATCH"
            ) as capture:
                workbench.goto(SITE + "/research/library?scope=library&kind=wechat&q=" +
                               quote(label.split()[0]) + "&item=" + item_id)
            saved = capture.value
            assert saved.status == 200, saved.text()
            assert saved.json()["snapshot"]["text"] == expected
            assert saved.json()["snapshot"]["text_truncated"] is truncated
            assert library.get("first", entry.id).snapshot.text == expected
            workbench.reload()
            assert workbench.get_by_label("来源", exact=True).input_value() == "wechat"
            workbench.get_by_role("link", name=label, exact=True).wait_for(timeout=12000)
            assert workbench.locator(".information-source").text_content() == expected
            workbench.close()
            print(f"{variant}: extension -> built workbench -> library PATCH -> SQLite reopened.")
        with (
            patch("baoyan.modules.xiaohongshu.library.public_article_body.download_public_article",
                  return_value=(SIGNIN, "text/html", b"<p>login</p>")),
            patch("baoyan.modules.information_search.browser.render_public_article", return_value=""),
        ):
            saved = api.post("/web-api/information-library/links", json={"url": COLUMN})
        assert saved.status_code == 200
        entry = library.get("first", saved.json()["id"])
        assert not entry.snapshot.text and entry.snapshot.url == COLUMN
        state.update(url=COLUMN, login=True, variant="", item_id=str(entry.id))
        writes_before = state["body_writes"]
        opens_before = state["source_opens"]
        workbench = ctx.new_page()
        workbench.goto(SITE + "/research/library?item=" + str(entry.id))
        read = workbench.get_by_role("button", name="用本机补读", exact=True)
        read.wait_for(timeout=12000)
        assert state["source_opens"] == opens_before and state["body_writes"] == writes_before
        read.click()
        workbench.get_by_text("原平台要求验证。请在官方页面完成登录或确认原文可读，再继续补读。", exact=True).wait_for(
            timeout=12000,
        )
        target = next(p for p in ctx.pages if p.url == SIGNIN)
        assert worker.evaluate(
            "async url => (await chrome.tabs.query({url}))[0]?.active", SIGNIN
        ) is False
        assert workbench.get_by_role("link", name="打开原文").get_attribute("href") == COLUMN
        assert library.get("first", entry.id) == entry
        assert state["body_writes"] == writes_before
        with workbench.expect_response(
            lambda r: r.url.endswith(f"/items/{entry.id}/body") and r.request.method == "PATCH"
        ) as capture:
            state["login"] = False
            target.goto("https://www.zhihu.com/")
            target.wait_for_url(COLUMN)
            workbench.wait_for_timeout(2200)
            assert library.get("first", entry.id) == entry
            assert state["body_writes"] == writes_before
            workbench.get_by_role('button', name='已在官方页面确认可读，继续补读').click()
        response = capture.value
        assert response.status == 200, response.text()
        recovered = library.get("first", entry.id)
        assert recovered.snapshot.text == "column text"
        assert recovered.snapshot.url == COLUMN and recovered.revision == entry.revision + 1
        workbench.reload()
        body = workbench.locator(".information-source")
        body.wait_for(timeout=12000)
        assert body.text_content() == "column text"
        assert library.get("first", entry.id) == recovered
        workbench.close()
        print("Zhihu login flow returned once to the exact original article and persisted its body.")
        state["item_id"] = ITEM
        state["variant"] = ""
        state.update(url=COLUMN, login=True)
        start()
        result("login_required")
        target = next(p for p in ctx.pages if p.url == SIGNIN)
        state["login"] = False
        target.goto(COLUMN_SECOND, wait_until="commit")
        assert "text" not in result("unavailable")
        entry = library.capture("first", link_data(LinkInput(url=COLUMN_SECOND)))
        state.update(url=COLUMN_SECOND, item_id=str(entry.id))
        writes_before = state["body_writes"]
        opens_before = state["source_opens"]
        workbench = ctx.new_page()
        workbench.add_init_script(
            "sessionStorage.setItem('baoyan.draft-owner', 'first');"
            "sessionStorage.setItem('baoyan.reader.first', JSON.stringify([" +
            json.dumps(str(entry.id)) + "]))"
        )
        workbench.goto(SITE + "/research/library")
        workbench.wait_for_function(
            "sessionStorage.getItem('baoyan.reader.first') === '[]'",
            timeout=12000,
        )
        assert state["source_opens"] == opens_before
        assert state["body_writes"] == writes_before
        assert library.get("first", entry.id) == entry
        with workbench.expect_response(
            lambda r: r.url.endswith(f"/items/{entry.id}/body") and r.request.method == "PATCH"
        ) as capture:
            workbench.goto(SITE + "/research/library?item=" + str(entry.id))
            read = workbench.get_by_role("button", name="用本机补读", exact=True)
            read.wait_for(timeout=12000)
            assert state["source_opens"] == opens_before and state["body_writes"] == writes_before
            read.click()
        assert capture.value.status == 200, capture.value.text()
        assert library.get("first", entry.id).snapshot.text == "column text"
        workbench.close()
        state["item_id"] = ITEM
        state.update(url=NOTE, login=True)
        start()
        result("login_required")
        target = next(p for p in ctx.pages if p.url == NOTE)
        state["login"] = False
        target.reload()
        assert result("ok")["text"] == "笔记正文"
        state["login"] = True
        start()
        result("login_required")
        target = next(p for p in ctx.pages if p.url == NOTE)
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
        "Passed: pairing, exact saved article, three sites, Zhihu and XHS resume, logout, revoked bookmark."
    )
