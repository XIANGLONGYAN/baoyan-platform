"""Production bundle + actual workflow and library APIs. Only the article reader and model are stubs."""
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from unittest.mock import patch

from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient
from playwright.sync_api import expect, sync_playwright

from baoyan.modules.information_search.workflow_api import install
from baoyan.modules.xiaohongshu.library import organization
from baoyan.modules.xiaohongshu.library.api import create_router
from baoyan.modules.xiaohongshu.library.store import LibraryStore

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend/tests'))
from test_search_workflow import body
from test_workflow_reading import ReadingFixture

DIST = Path(os.getenv('WORKFLOW_TEST_DIST', str(ROOT / 'frontend/dist')))
SITE = 'http://localhost:5173'


def verify(browser, width, base):
    library = LibraryStore(base / 'reader.sqlite')
    library.init()
    fixture = ReadingFixture()
    owner = ['alice']
    app = FastAPI()
    router = APIRouter(prefix='/web-api/information-search')
    runtime = install(router, base / 'flow.sqlite', lambda: owner[0], fixture.execute,
                      library=library, runner=fixture.model)
    app.include_router(router)
    app.include_router(create_router(library, None, None, lambda: owner[0]))
    with TestClient(app) as client, patch.object(organization, 'read_public_link', side_effect=lambda entry: entry):
        view = client.post('/web-api/information-search/workflow/turns', json=body()).json()
        assert view['state'] == 'completed'
        url = SITE + '/research?task=' + view['task_id'] + '&turn=' + view['turn_id']
        ctx = browser.new_context(viewport={'width': width, 'height': 960}, service_workers='block')
        page = ctx.new_page()
        errors, sent, written = [], [], []
        page.on('pageerror', lambda error: errors.append(str(error)))

        def route(r):
            req = r.request
            assert req.url.startswith(SITE + '/'), req.url
            parsed = urlsplit(req.url)
            path = parsed.path
            if path.startswith(('/web-api/information-search/workflow/', '/web-api/information-library/')):
                if path.endswith('/reading'):
                    params = req.post_data_json
                    assert set(params) == {'item_id', 'expected_revision', 'snapshot_sha256'}
                    sent.append(params)
                if path.endswith('/body') and req.method == 'PATCH':
                    written.append(req.post_data_json)
                result = client.request(req.method, path + ('?' + parsed.query if parsed.query else ''),
                                        content=req.post_data, headers={'content-type': 'application/json'})
                assert result.is_success, (path, result.text)
                return r.fulfill(status=result.status_code, body=result.content, content_type='application/json')
            if path.endswith('/auth/me'):
                return r.fulfill(json=dict(id=owner[0], email='test@example.org', is_verified=True, is_active=True))
            if path.endswith('/xhs/capabilities'):
                return r.fulfill(json=dict(collection_enabled=True, model_configured=True,
                                           default_model='deepseek-flash', model_options=['deepseek-flash']))
            if path.startswith('/web-api/'):
                return r.fulfill(json=[])
            return r.fulfill(path=DIST / (path.lstrip('/') if path.startswith('/assets/') else 'index.html'))

        ctx.route('**/*', route)
        page.add_init_script("""
        window.zhihuAttempts=0;
        window.wechatAttempts=0;
        window.addEventListener('message', ev=>{
          const {channel,action,url,requestId}=ev.data||{};
          if(channel!=='yanlu-local-reader-v2')return;
          const port=ev.ports[0];
          if(action==='ping')return port.postMessage({requestId,status:window.paired?'ready':'unpaired',zhihuStatus:!!window.paired});
          if(action!=='read')return;
          const deliver=(name)=>port.postMessage({requestId, url,status:'ok',
            text:name+'面试中问了电极活性测试，还问了电化学测量误差。'});
          if(url.includes('zhihu.com')){
            ++window.zhihuAttempts;
            if(window.zhihuAttempts === 1) {
              return port.postMessage({requestId,status:'unpaired'});
            }
            port.onmessage=e=>{
              if(e.data.action==='resume')deliver('知乎');
              if(e.data.action==='cancel')window.stopped=true;
            };
            port.postMessage({requestId, status:'login_required'});
          } else if (++window.wechatAttempts === 1) {
            port.onmessage=e=>{
              if(e.data.action==='cancel'){
                window.wxStopped=true;
                deliver('取消后迟到的旧正文');
              }
            };
            port.postMessage({requestId, status:'login_required'});
          } else deliver('微信');
        });
        """)
        page.goto(url)
        if page.get_by_role('button', name='知道了', exact=True).count():
            page.get_by_role('button', name='知道了', exact=True).click()
        zh = page.get_by_role('region', name='知乎', exact=True)
        wx = page.get_by_role('region', name='微信公众号验证')
        original = zh.get_by_role('link').first
        target = original.get_attribute('href')
        assert 'zhihu.com/' in target
        ctx.route(target, lambda r:r.fulfill(content_type='text/html',body='Zhihu article fixture'))
        with page.expect_popup() as opened:
            original.click()
        expect(opened.value).to_have_url(target)
        opened.value.close()
        assert not written and not sent
        zh.get_by_role('button', name='收藏链接').click()
        expect(zh.get_by_role('link', name='打开收藏')).to_be_visible()
        expect(zh.get_by_text('补读',exact=False)).to_have_count(0)
        assert page.evaluate('window.zhihuAttempts') == 0
        page.evaluate("window.paired=true;window.dispatchEvent(new Event('yanlu-reader-connected'))")
        zh.get_by_role('button', name='用本机补读').click()
        expect(zh.get_by_text('链接已保存，可直接打开知乎原文。')).to_be_visible()
        expect(zh.get_by_text('阅读器',exact=False)).to_have_count(0)
        assert page.evaluate('window.zhihuAttempts') == 1 and not written and not sent
        page.evaluate("window.dispatchEvent(new Event('yanlu-reader-connected'))")
        zh.get_by_role('button', name='用本机补读').click()
        confirm = zh.get_by_role('button', name='确认原文可读，继续补读')
        expect(confirm).to_be_visible()
        assert page.evaluate("window.zhihuAttempts") == 2
        assert not sent and not written
        zh.get_by_role('button', name='停止本次补读').click()
        page.wait_for_function('window.stopped===true')
        expect(zh.get_by_text('已停止本次补读，收藏链接已保留。')).to_be_visible()
        assert not sent and not written
        zh.get_by_role('button', name='用本机补读').click()
        expect(confirm).to_be_visible()
        assert page.evaluate("window.zhihuAttempts") == 3
        confirm.click()
        for index, (group, platform) in enumerate(((zh, '知乎'), (wx, '微信'))):
            if platform == '微信':
                wx.get_by_role('button', name='返回后，继续搜索').click()
                wx.get_by_role('button', name='收藏并用本机补读').click()
                wx.get_by_role('button', name='停止本次补读').click()
                page.wait_for_function('window.wxStopped === true')
                expect(wx.get_by_text('已停止本次补读，收藏链接已保留。')).to_be_visible()
                assert len(written) == 1 and len(sent) == 1
                wx.get_by_role('button', name='用本机补读').click()
            ask = group.get_by_role('button', name='用模型补充回答')
            expect(ask).to_be_visible(timeout=8000)
            expect(group.get_by_text('将发送本篇正文、本轮问题和已有结论')).to_be_visible()
            assert len(written) == index + 1 and len(sent) == index
            ask.click()
            expect(group.get_by_text('我的收藏 · 补充回答')).to_be_visible()
            group.get_by_text('查看收藏摘录').click()
            expect(group.locator('blockquote')).to_contain_text(platform + '面试')
            expect(group.locator('blockquote')).not_to_contain_text('取消后迟到的旧正文')
            assert len(sent) == index + 1
        assert page.evaluate('window.wechatAttempts') == 2
        assert len({item['item_id'] for item in sent}) == 2 and not errors, errors
        assert '测量误差' not in str(runtime.store.completed('alice', view['task_id']))
        assert '测量误差' not in page.evaluate('JSON.stringify(sessionStorage)')
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        page.reload()
        expect(page.get_by_role('region', name='知乎', exact=True).get_by_role('button', name='用模型补充回答')).to_be_visible()
        expect(page.get_by_text('我的收藏 · 补充回答')).to_have_count(0)
        owner[0] = 'bob'
        page.goto(SITE + '/research')
        expect(page.get_by_text('用模型补充回答')).to_have_count(0)
        assert len(sent) == 2 and not errors
        ctx.close()
        print(f'{width}px PASS: selected reading, two consented requests, no private text in turn/session, owner switch')


if __name__ == '__main__':
    with sync_playwright() as pw:
        with pw.chromium.launch(executable_path=os.getenv('BAOYAN_CHROMIUM_EXECUTABLE')) as browser:
            for width in (1440, 375):
                with TemporaryDirectory() as tmp:
                    verify(browser, width, Path(tmp))
