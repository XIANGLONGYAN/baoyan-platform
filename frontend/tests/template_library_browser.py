"""Real authenticated file-template journeys; native contract fixtures and LibreOffice, no model."""
import gc
import json
import os
import re
from pathlib import Path
import socket
import sys
import threading
import time
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx
import uvicorn
from playwright.sync_api import expect, sync_playwright

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'backend/tests'))
from template_fixtures import make_templates
import test_web
from baoyan.web import create_web_app
from baoyan.accounts import AccountSettings
from baoyan.modules.xiaohongshu.settings import Settings

CATALOG_ONLY=os.getenv('BAOYAN_TEMPLATE_BROWSER_CATALOG_ONLY')=='1'
PROOF=Path(os.getenv('BAOYAN_UI_PROOF_ROOT', str(ROOT/'var')))/'template-library-proof' / ('catalog' if CATALOG_ONLY else '')


def verify(browser,origin,client,width):
    with browser.new_context(viewport={'width':width,'height':950},locale='zh-CN',accept_downloads=True) as context:
        context.add_cookies([dict(name=c.name,value=c.value,domain='127.0.0.1',path='/') for c in client.cookies.jar])
        page=context.new_page();page.set_default_timeout(120000);expect.set_options(timeout=120000)
        errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
        main=page.locator('#main-content')
        def shot(name):
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'),name
            page.screenshot(path=PROOF/f'{width}-{name}.png',full_page=True)
        page.goto(origin+'/materials/templates')
        expect(main.get_by_role('heading',name=re.compile('^模板库'))).to_be_visible()
        expect(main.get_by_role('button',name='中文测试简历',exact=True)).to_be_visible()
        expect(main.get_by_role('group',name='模板标签')).to_have_count(0)
        expect(main.get_by_role('group',name='模板类型').get_by_role('button')).to_have_count(3)
        main.get_by_role('button',name='English CV',exact=True).click()
        dialog=page.get_by_role('dialog');expect(dialog).to_be_visible()
        expect(dialog.get_by_role('button',name='下一页')).to_be_enabled()
        loaded = []
        page.on('request', lambda r: loaded.append(r.url) if '/images/preview-' in r.url else None)
        dialog.get_by_role('button',name='下一页').click()
        expect(dialog.get_by_role('img',name='English CV，第 2 页')).to_be_visible()
        assert not loaded, loaded
        assert dialog.locator('.template-library-large img').evaluate('(img) => img.complete && img.naturalWidth > 0')
        expect(dialog.get_by_role('status')).to_have_count(0)
        shot('word-detail')
        with page.expect_response(lambda r:'/template-library/resume-fixture-en/download' in r.url) as response, page.expect_download() as download:
            dialog.get_by_role('button',name='下载',exact=True).click()
        assert response.value.ok and 'wordprocessingml' in response.value.headers['content-type']
        assert 'filename*=UTF-8' in response.value.headers['content-disposition']
        download.value.save_as(PROOF/f'{width}-sample.docx')
        dialog.get_by_role('button',name='关闭',exact=True).click()
        main.get_by_role('group',name='模板类型').get_by_role('button',name='简历（LaTeX）',exact=True).click()
        main.get_by_role('button',name='排版测试简历',exact=True).click()
        expect(dialog.get_by_role('link',name='用这个模板做')).to_have_count(0)
        with page.expect_download() as download:dialog.get_by_role('button',name='下载',exact=True).click()
        download.value.save_as(PROOF/f'{width}-latex.zip')
        dialog.get_by_role('button',name='关闭',exact=True).click()
        for label,name,identifier,kind,extension in [('简历（Word）','中文测试简历','resume-fixture-cn','resume','docx'),('PPT','蓝色测试演示','ppt-fixture-blue','presentation','pptx')]:
            main.get_by_role('group',name='模板类型').get_by_role('button',name=label,exact=True).click()
            expect(main.get_by_role('group',name='模板类型').get_by_role('button',name=label,exact=True)).to_have_attribute('aria-pressed','true')
            expect(main.get_by_role('img',name=name+'示例')).to_be_visible()
            shot(kind+'-grid')
            main.get_by_role('button',name=name,exact=True).click()
            expect(dialog.get_by_role('img',name=name+'，第 1 页')).to_be_visible()
            if extension=='pptx':
                dialog.get_by_role('button',name='下一页').click()
                expect(dialog.get_by_role('img',name=name+'，第 2 页')).to_be_visible()
                with page.expect_download() as download:dialog.get_by_role('button',name='下载',exact=True).click()
                download.value.save_as(PROOF/f'{width}-template.pptx')
            shot(kind+'-detail')
            dialog.get_by_role('link',name='用这个模板做').click()
            assert 'template='+identifier in page.url
            expect(main.get_by_role('button',name='简历' if kind=='resume' else 'PPT',exact=True)).to_have_attribute('aria-pressed','true')
            expect(main).to_contain_text('已选模板：'+name)
            if CATALOG_ONLY:
                shot(kind+'-selected')
                page.goto(origin+'/materials/templates')
                continue
            with page.expect_response(lambda r:r.url.endswith('/materials/'+('resume' if kind=='resume' else 'ppt')) and r.request.method=='POST') as created:
                main.get_by_role('button',name='手动新建',exact=True).click()
            assert created.value.ok and created.value.request.post_data_json['template']==identifier
            main.locator('.material-highlight a').click()
            expect(main.get_by_role('img',name='简历预览，第 1 页' if kind=='resume' else '第 1 页预览')).to_be_visible()
            expect(main).to_contain_text('近似效果，以下载的文件为准')
            shot(kind+'-workspace')
            for format,label in [(extension,'导出 Word' if extension=='docx' else '导出 PPTX'),('pdf','导出 PDF')]:
                with page.expect_download() as download:main.get_by_role('button',name=label,exact=True).click()
                download.value.save_as(PROOF/f'{width}-{kind}.{format}')
                raw=(PROOF/f'{width}-{kind}.{format}').read_bytes()
                assert raw.startswith(b'%PDF' if format=='pdf' else b'PK')
            page.goto(origin+'/materials/templates')
        assert not errors,errors
        return dict(width=width,three_tabs_no_filters=True,pagination=True,authenticated_download=True,selected_template=True,native_exports=not CATALOG_ONLY,no_overflow=True)


def main():
    PROOF.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory() as folder,socket.socket() as listener:
        root=Path(folder);templates=make_templates(root/'templates',render_images=not CATALOG_ONLY)
        listener.bind(('127.0.0.1',18141));origin='http://127.0.0.1:18141'
        with patch.dict(os.environ,{'BAOYAN_TEMPLATE_ROOT':str(templates)}),patch.object(test_web,'HEADERS',{'Origin':origin,'X-Workspace-Client':'web'}):
            app=create_web_app(Settings(root/'data','fixture-key',collection_enabled=False),account_settings=AccountSettings(data_dir=root/'accounts',public_origin=origin),frontend_dir=ROOT/'frontend/dist',enqueue=lambda _:None,notice_enqueue=lambda _:None)
            server=uvicorn.Server(uvicorn.Config(app,log_level='warning',access_log=False));thread=threading.Thread(target=server.run,kwargs={'sockets':[listener]},daemon=True)
            thread.start()
            try:
                for _ in range(1200):
                    if server.started:break
                    time.sleep(.05)
                assert server.started
                with httpx.Client(base_url=origin,trust_env=False,timeout=120,limits=httpx.Limits(max_keepalive_connections=0)) as client,sync_playwright() as pw:
                    test_web.signup(client,root/'accounts','template-browser@example.org')
                    browser=pw.chromium.launch(executable_path=os.getenv('BAOYAN_CHROMIUM_EXECUTABLE'),chromium_sandbox=sys.platform.startswith('linux'))
                    checks=[verify(browser,origin,client,width) for width in (1440,390)]
                    browser.close()
            finally:
                server.should_exit=True;thread.join(20);assert not thread.is_alive();gc.collect()
    (PROOF/'report.json').write_text(json.dumps(dict(status='passed',scope='catalog with fixture PNGs' if CATALOG_ONLY else 'native templates and real LibreOffice',checks=checks),ensure_ascii=False,indent=2))
    print(checks)

if __name__=='__main__':main()
