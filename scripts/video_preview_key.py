"""Local preview only: validate an official DeepSeek key, keep it in process memory."""
import os
import httpx
from fastapi import Depends, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, SecretStr

class Connection(BaseModel):
    key: SecretStr

PAGE = """<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>连接本机 DeepSeek</title>
<style>body{max-width:34rem;margin:10vh auto;padding:1rem;font:16px/1.7 system-ui;color:#243c31}input,button{padding:.65em;font:inherit}input{box-sizing:border-box;width:100%}button{margin-top:1em}a{color:#265e48}</style>
<h1>连接本机 DeepSeek</h1><p>密钥只保存在这次本地服务的内存中。验证和追问均访问 api.deepseek.com。</p>
<form><label>DeepSeek API Key<input id="key" type="password" autocomplete="off" required maxlength="512"></label><button>验证并连接</button></form>
<p id="status" role="status"></p><a href="/interview/video">返回视频面试</a>
<script>document.querySelector('form').onsubmit=async e=>{e.preventDefault();const field=document.querySelector('#key'),msg=document.querySelector('#status'),b=e.target.querySelector('button');b.disabled=true;msg.textContent='正在验证…';
try{const value=field.value.trim();field.value='';const r=await fetch('/web-api/local-preview/deepseek',{method:'POST',headers:{'Content-Type':'application/json','X-Workspace-Client':'web'},body:JSON.stringify({key:value})});
msg.textContent=r.ok?'已连接，可以返回视频面试。':r.status===401?'请先返回视频面试，登录本地预览账号。':r.status===503?'暂时连不上 DeepSeek，请稍后重试。':'验证失败，请检查密钥与模型访问权限。';}catch{msg.textContent='连接失败，请重试。'}finally{b.disabled=false}};</script></html>"""


def install(app, email, on_connected=None):
    @app.get('/preview/deepseek', include_in_schema=False)
    def form():
        return HTMLResponse(PAGE, headers={'Cache-Control':'no-store','Referrer-Policy':'no-referrer'})
    @app.post('/web-api/local-preview/deepseek', include_in_schema=False, status_code=204)
    async def connect(body: Connection, user=Depends(app.state.accounts.current_user)):
        if user.email != email:
            raise HTTPException(403)
        key = body.key.get_secret_value().strip()
        if not key or len(key)>512 or not key.isascii() or not key.isprintable():
            raise HTTPException(400)
        try:
            async with httpx.AsyncClient(timeout=12, follow_redirects=False) as client:
                result = await client.get('https://api.deepseek.com/v1/models',
                                          headers={'Authorization':'Bearer '+key})
            if result.status_code in (401,403): raise HTTPException(400)
            result.raise_for_status()
            if 'deepseek-flash' not in {item.get('id') for item in result.json()['data']}:
                raise HTTPException(400)
        except (httpx.HTTPError, ValueError, KeyError):
            raise HTTPException(503) from None
        config = dict(MODEL_API_KEY=key,MODEL_API_BASE='https://api.deepseek.com/v1',MODEL_NAME='deepseek-flash')
        if on_connected is not None:
            on_connected(config)
        os.environ.update(config)
