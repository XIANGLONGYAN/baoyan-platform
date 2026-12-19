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
            for address in ('https://www.xiaohongshu.com/explore','https://www.xiaohongshu.com/ai_chat','https://www.xiaohongshu.com/login'):
                row={'requested_path':urlsplit(address).path}
                context=await browser.new_context(service_workers='block',accept_downloads=False,locale='zh-CN')
                try:
                    page=await context.new_page()
                    response=await page.goto(address,wait_until='domcontentloaded',timeout=20000)
                    await page.wait_for_timeout(2500)
                    location=urlsplit(page.url)
                    summary=await page.evaluate('''() => {
                      const visible=el=>{if(!el)return false;if(!Array.from(el.getClientRects()).some(r=>r.width>0&&r.height>0))return false;for(let n=el;n;n=n.parentElement){const s=getComputedStyle(n);if(s.display==='none'||s.visibility==='hidden'||s.visibility==='collapse'||s.opacity==='0')return false}return true};
                      const info=el=>{const i=el||{};return {tag:i.tagName||'',cls:String(i.className||'').slice(0,80),vis:visible(el),src:(i.getAttribute&&i.getAttribute('src')||'').slice(0,24)}};
                      const deepVisible=el=>{if(!el||!Array.from(el.getClientRects()).some(r=>r.width>0&&r.height>0))return false;for(let n=el;n;n=n.parentElement||(n.getRootNode&&n.getRootNode().host)){const s=getComputedStyle(n);if(s.display==='none'||s.visibility==='hidden'||s.visibility==='collapse'||s.opacity==='0')return false}return true};
                      const deepAll=(root,selector)=>{let found=Array.from(root.querySelectorAll(selector));for(const element of root.querySelectorAll('*')){if(element.shadowRoot)found=found.concat(deepAll(element.shadowRoot,selector))}return found};
                      const deepQr=deepAll(document,'.login-container .qrcode-img');
                      return {
                        deep_qr_count:deepQr.length,
                        deep_qr_visible:deepQr.filter(deepVisible).length,
                        deep_qr_visible_src:deepQr.some(e=>deepVisible(e)&&(e.getAttribute('src')||'')!==''),
                        qr_candidates:[...document.querySelectorAll('[class*="qrcode"],[class*="qrcode" i],[class*="qr" i],img[src*="qr"]')].slice(0,10).map(info),
                        login_candidates:[...document.querySelectorAll('[class*="login" i],[id*="login" i]')].slice(0,12).map(info),
                        imgs:[...document.querySelectorAll('img')].slice(0,8).map(info),
                        buttons:[...document.querySelectorAll('button,[role="button"],a')].filter(visible).slice(0,12).map(e=>String(e.innerText||'').trim().slice(0,24))
                      };
                    }''')
                    qr = page.locator('.login-container .qrcode-img')
                    qr_count=await qr.count()
                    row.update(status=response.status if response else None,final_host=location.hostname,final_path=location.path,
                               upstream_qr_selector_count=qr_count,
                               upstream_qr_visible=await qr.first.is_visible() if qr_count else False,
                               login_text_count=await page.get_by_text('登录',exact=True).count(),dom=summary)
                    if qr_count:
                        row['upstream_qr_chain']=await qr.first.evaluate('''el=>{const out=[];let n=el;while(n){const s=getComputedStyle(n);out.push({tag:n.tagName,cls:String(n.className||'').slice(0,60),display:s.display,vis:s.visibility,opacity:s.opacity,rects:Array.from(n.getClientRects()).filter(r=>r.width>0&&r.height>0).length});n=n.parentElement||(n.getRootNode&&n.getRootNode().host)}return out.slice(0,8)}''')
                        row['upstream_qr_src_present']=await qr.first.evaluate('el=>(el.getAttribute(\'src\')||\'\')!==\'\'')
                    if address.endswith('/explore'):
                        follow={'target':'/login','same_context':True}
                        try:
                            import time as _time
                            started=_time.monotonic()
                            follow_resp=await page.goto('https://www.xiaohongshu.com/login',wait_until='load',timeout=12000)
                            follow['load_elapsed_ms']=int((_time.monotonic()-started)*1000)
                            follow['status']=follow_resp.status if follow_resp else None
                            await page.wait_for_timeout(2500)
                            fl=urlsplit(page.url)
                            follow.update(final_host=fl.hostname,final_path=fl.path)
                            follow['deep']=await page.evaluate("""() => {
                              const deepVisible=el=>{if(!el||!Array.from(el.getClientRects()).some(r=>r.width>0&&r.height>0))return false;for(let n=el;n;n=n.parentElement||(n.getRootNode&&n.getRootNode().host)){const s=getComputedStyle(n);if(s.display==='none'||s.visibility==='hidden'||s.visibility==='collapse'||s.opacity==='0')return false}return true};
                              const deepAll=(root,selector)=>{let found=Array.from(root.querySelectorAll(selector));for(const element of root.querySelectorAll('*')){if(element.shadowRoot)found=found.concat(deepAll(element.shadowRoot,selector))}return found};
                              const all=deepAll(document,'.login-container .qrcode-img');
                              return {count:all.length,visible:all.filter(deepVisible).length,has_src:all.some(e=>deepVisible(e)&&(e.getAttribute('src')||'')!=='')};
                            }""")
                        except Exception as error:
                            follow['error_type']=type(error).__name__
                        result['followup_login']=follow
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
