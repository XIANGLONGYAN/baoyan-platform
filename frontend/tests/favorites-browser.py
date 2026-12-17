"""Local browser regression using explicitly synthetic, stateful API fixtures."""
import asyncio, json, os
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
from playwright.async_api import async_playwright, expect
ROOT=Path(__file__).resolve().parents[2]
DIST=Path(os.getenv('BAOYAN_FRONTEND_DIST', str(ROOT/'frontend/dist')))
OUT=ROOT/'var/acceptance'
OUT.mkdir(parents=True,exist_ok=True)
async def check(browser,width):
    folders=[dict(id='f1',name='面试经验'),dict(id='f2',name='院校资料')]
    item=dict(id='s1',revision=1,active=True,tags=['面试'],note='整理前的想法',kind='zhihu',source_key='link:test',title='计算机夏令营面试经验与准备记录',url='https://www.zhihu.com/question/1/answer/2',origin_path='',fetched_at='2026-11-25T02:00:00Z',created_at='2026-11-25T02:00:00Z',updated_at='2026-11-25T02:00:00Z',snapshot_sha256='test',excerpt='复习基础知识，结合项目经历准备面试。')
    retry_item = {**item, 'id':'s3', 'kind':'wechat', 'title':'待补读的微信收藏',
                  'url':'https://mp.weixin.qq.com/s/test-article',
                  'snapshot':dict(text='',warnings=[],text_truncated=False)}
    writes = []
    placement='f1'
    batch=False
    moved=[]
    context=await browser.new_context(viewport=dict(width=width,height=950))
    async def route(r):
        nonlocal placement
        path=urlsplit(r.request.url).path
        params=parse_qs(urlsplit(r.request.url).query)
        method=r.request.method
        value={}
        if path=='/web-api/auth/me': value=dict(id='u1',email='fixture@example.test',display_name='本地验收',is_verified=True)
        elif path.endswith('/folders'):
            if method=='POST': folders.append(dict(id=f'f{len(folders)+1}',name=r.request.post_data_json['name'])); value=folders[-1]
            else: value=folders
        elif path.endswith('/saved-link'): value=None
        elif path.endswith('/links'):
            payload=r.request.post_data_json
            value={**item,'id':'s2','title':payload['title'],'url':payload['url'],
                   'snapshot':dict(text='完整的合成验收正文',warnings=[],text_truncated=False)}
        elif path.endswith('/move'):
            moved.append(r.request.post_data_json)
            placement=r.request.post_data_json['folder_id']
            value={}
        elif '/folder' in path and path.endswith('/notes'): value=[]
        elif path.endswith('/summaries'): value=[]
        elif path.endswith('/capabilities'): value={}
        elif path.endswith('/items/s3'):
            value = retry_item
        elif path.endswith('/items/s3/body') and method == 'PATCH':
            payload = r.request.post_data_json
            writes.append(payload)
            retry_item['snapshot']['text'] = payload['text']
            retry_item['revision'] += 1
            value = retry_item
        elif path.endswith('/items/s1'):
            if method=='PATCH': item.update(r.request.post_data_json); item['revision']+=1
            value={**item,'snapshot':dict(text='完整的合成验收正文',warnings=[],text_truncated=False)}
        elif path.endswith('/items'):
            visible=item['active']==(params.get('active',['true'])[0]=='true') and (not params.get('folder') or params['folder'][0]==placement)
            entries = [item,dict(item,id='s4',title='第二篇面经')] if batch else [item]
            value=dict(items=entries if visible else [],total=len(entries) if visible else 0,tags=['面试'])
        elif path.startswith('/web-api/'): value=[]
        elif path.startswith('/assets/'): return await r.fulfill(path=DIST/'assets'/Path(path).name)
        else: return await r.fulfill(path=DIST/'index.html')
        await r.fulfill(json=value)
    await context.route('**/*',route)
    page=await context.new_page()
    await page.goto('http://localhost/research/library')
    await expect(page.get_by_role('heading',name='收藏夹',exact=True)).to_be_visible()
    assert await page.get_by_role('searchbox').count()==0
    await page.get_by_role('button',name='面试经验',exact=True).click()
    await expect(page.get_by_role('link',name=item['title'])).to_be_visible()
    await page.screenshot(path=OUT/f'favorites-{width}.png',full_page=True)
    await page.get_by_role('link',name=item['title']).click()
    await page.get_by_label('私人笔记').fill('已保存的本地验收笔记')
    await page.get_by_role('button',name='保存标签与笔记',exact=True).click()
    await expect(page.get_by_text('已保存',exact=True)).to_be_visible()
    await page.reload()
    await expect(page.get_by_label('私人笔记')).to_have_value('已保存的本地验收笔记')
    await page.screenshot(path=OUT/f'favorites-note-{width}.png',full_page=True)
    await page.get_by_role('button',name='返回收藏列表').click()
    await page.get_by_role('checkbox',name='选择资料').check()
    await expect(page.get_by_label('整理标题')).not_to_be_visible()
    await page.screenshot(path=OUT/f'filing-{width}.png',full_page=True)
    if width>760:
        await page.locator('.information-list li').first.drag_to(page.get_by_role('button',name='院校资料',exact=True))
    else:
        await page.locator('.filing-bar').get_by_role('button',name='移到文件夹').click()
        await page.get_by_role('dialog').get_by_role('button',name='院校资料').click()
    await expect(page.get_by_text('已将 1 条收藏移至「院校资料」')).to_be_visible()
    await expect(page.get_by_role('link',name=item['title'])).to_have_count(0)
    await page.get_by_role('button',name='院校资料',exact=True).click()
    await expect(page.get_by_role('link',name=item['title'])).to_be_visible()
    await page.locator('.filing-single').click()
    await page.get_by_role('dialog').get_by_role('button',name='新建文件夹并移入').click()
    await page.get_by_label('文件夹名称').fill('新方向')
    await page.get_by_role('dialog').get_by_role('button',name='创建文件夹').click()
    await expect(page.get_by_text('已将 1 条收藏移至「新方向」')).to_be_visible()
    await page.get_by_role('button',name='新方向',exact=True).click()
    await expect(page.get_by_role('link',name=item['title'])).to_be_visible()
    await page.get_by_role('button',name='新建文件夹',exact=True).click()
    await page.get_by_label('文件夹名称').fill('我的申请笔记')
    await page.get_by_role('dialog').get_by_role('button',name='创建文件夹').click()
    await expect(page.get_by_role('button',name='我的申请笔记',exact=True)).to_be_visible()
    await page.reload()
    await expect(page.get_by_role('button',name='我的申请笔记',exact=True)).to_have_attribute('aria-current','page')
    await page.locator('.library-tools').get_by_role('button',name='粘贴链接',exact=True).click()
    await page.get_by_label('原文链接',exact=True).fill('https://www.zhihu.com/question/2/answer/3')
    await page.get_by_label('标题（可选）',exact=True).fill('新增验收链接')
    await page.get_by_role('button',name='保存链接',exact=True).click()
    await expect(page.get_by_role('link',name='查看已收藏资料',exact=True)).to_be_visible()
    await page.keyboard.press('Escape')
    await page.goto('http://localhost/research/library?item=s1')
    await expect(page.get_by_label('私人笔记')).to_have_value('已保存的本地验收笔记')
    await page.get_by_role('button',name='取消收藏并保存笔记').click()
    await expect(page.get_by_role('button',name='恢复收藏并保存笔记')).to_be_visible()
    await page.get_by_role('button',name='恢复收藏并保存笔记').click()
    await expect(page.get_by_role('button',name='取消收藏并保存笔记')).to_be_visible()
    assert await page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
    batch=True
    await page.goto('http://localhost/research/library')
    checks=page.get_by_role('checkbox',name='选择资料')
    await checks.first.check()
    await checks.nth(1).check()
    await page.locator('.filing-bar').get_by_role('button',name='移到文件夹').click()
    await page.get_by_role('dialog').get_by_role('button',name='未归档').click()
    await expect(page.get_by_text('已将 2 条收藏移至「未归档」')).to_be_visible()
    assert moved[-1]=={'ids':['s1','s4'],'folder_id':None}
    batch=False
    await page.goto('http://localhost/research/library?topic=面试&folder=f1')
    await page.wait_for_url('**/research?q=*&folder=f1')
    print(f'PASS {width}: folders, note persistence, move, create, deep link, search redirect, overflow')
    await page.add_init_script("""
    window.reads = 0;
    window.addEventListener('message', event => {
      const {channel, action, requestId, itemId, url} = event.data || {};
      if (channel !== 'yanlu-local-reader-v2' || action !== 'read' || itemId !== 's3') return;
      const port = event.ports[0];
      if (++window.reads === 1) return port.postMessage({requestId, status:'unavailable'});
      port.postMessage({requestId, status:'ok', url, text:'补读成功的测试正文'});
    });
    """)
    await page.goto('http://localhost/research/library?item=s3')
    retry = page.get_by_role('button', name='重新补读', exact=True)
    await expect(retry).to_be_enabled()
    assert not writes and await page.evaluate('window.reads') == 1
    await retry.evaluate('(button) => {button.click(); button.click()}')
    await expect(page.get_by_text('补读成功的测试正文', exact=True)).to_be_visible()
    await expect(retry).to_have_count(0)
    assert await page.evaluate('window.reads') == 2
    assert len(writes) == 1 and writes[0]['browser_source'] == retry_item['url']
    print(f'PASS {width}: retry failed read from same detail, double click writes once')
    await context.close()
async def main():
    async with async_playwright() as p:
        executable = os.getenv('BAOYAN_CHROMIUM_EXECUTABLE')
        browser=await p.chromium.launch(executable_path=executable, channel=None if executable else 'chromium')
        for width in [1440,375]: await check(browser,width)
        await browser.close()
asyncio.run(main())
