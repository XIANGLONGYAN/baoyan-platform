"""Fresh anonymous fixed-page browser diagnosis; no user profile or image export."""
import asyncio
import json
import os
from pathlib import Path
import pwd
import shutil
import subprocess
from urllib.parse import urlsplit


async def inspect():
    from playwright.async_api import async_playwright
    candidates=[p for p in Path('/var/lib/yanluai/xhs-mcp/cache').rglob('chrome') if p.is_file() and os.access(p,os.X_OK)]
    async with async_playwright() as engine:
        executable=str(candidates[0]) if candidates else engine.chromium.executable_path
        result={'uses_collector_cached_chrome':bool(candidates),'fresh_anonymous_context':True,'locale':'zh-CN','user_cookie_read':False,'image_exported':False,'pages':[]}
        browser=await engine.chromium.launch(executable_path=executable,chromium_sandbox=True,timeout=12000,args=['--lang=zh-CN'])
        try:
            for address in ('https://www.xiaohongshu.com/explore','https://www.xiaohongshu.com/ai_chat'):
                row={'requested_path':urlsplit(address).path}
                context=await browser.new_context(service_workers='block',accept_downloads=False,locale='zh-CN')
                try:
                    page=await context.new_page()
                    response=await page.goto(address,wait_until='domcontentloaded',timeout=20000)
                    await page.wait_for_timeout(2500)
                    location=urlsplit(page.url)
                    row.update(status=response.status if response else None,final_host=location.hostname,final_path=location.path,
                               upstream_qr_selector_count=await page.locator('.login-container .qrcode-img').count(),
                               login_text_count=await page.get_by_text('登录',exact=True).count())
                    body=(await page.locator('body').inner_text(timeout=3000))[:30000]
                    row['security_gate_text']=any(text in body for text in ('安全验证','人机验证','访问受限'))
                    if row['upstream_qr_selector_count']==0 and row['login_text_count'] and not row['security_gate_text']:
                        login=page.get_by_text('登录',exact=True).first
                        if await login.is_visible():
                            await login.click(timeout=3000)
                            await page.wait_for_timeout(3000)
                            row['after_explicit_login_click_qr_count']=await page.locator('.login-container .qrcode-img').count()
                except Exception as error:
                    row['error_type']=type(error).__name__
                finally:await context.close()
                result['pages'].append(row)
        finally:await browser.close()
        print(json.dumps(result,sort_keys=True),flush=True)


def main():
    if os.geteuid()!=0:raise RuntimeError('Operator required')
    user=pwd.getpwnam('yanluai');base=Path('/var/lib/yanluai/ops-xhs-page')
    if base.is_symlink() or base.exists():raise RuntimeError('Probe directory already exists')
    base.mkdir(mode=0o700);os.chown(base,user.pw_uid,user.pw_gid)
    subprocess.run(['findmnt','-T',str(base)],check=True,capture_output=True)
    os.environ.update(TMPDIR=str(base),TMP=str(base),TEMP=str(base),XDG_CACHE_HOME=str(base/'cache'),
                      XDG_CONFIG_HOME=str(base/'config'),PLAYWRIGHT_BROWSERS_PATH='/srv/yanluai/tools/official-browser')
    os.initgroups(user.pw_name,user.pw_gid);os.setgid(user.pw_gid);os.setuid(user.pw_uid)
    try:asyncio.run(asyncio.wait_for(inspect(),timeout=80))
    finally:shutil.rmtree(base)


if __name__=='__main__':main()
