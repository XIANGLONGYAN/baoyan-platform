import json
import os
import re

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from .inbox import deliver


async def callback(request: Request):
    app_id = os.environ.get("BAOYAN_QQ_APP_ID")
    secret = os.environ.get("BAOYAN_QQ_SECRET")
    if not app_id or not secret:
        return Response(status_code=503)
    if request.headers.get("x-bot-appid") != app_id:
        return Response(status_code=403)
    secret = secret.encode()
    key = Ed25519PrivateKey.from_private_bytes((secret * 32)[:32])
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > 1_000_000:
            return Response(status_code=413)
    try:
        packet = json.loads(body)
        data = packet["d"]
        if packet["op"] == 13:
            token, ts = data["plain_token"], data["event_ts"]
            if not re.fullmatch(r"[a-zA-Z0-9_\-]{1,256}", token) or not re.fullmatch(r"[0-9]{1,16}", ts):
                return Response(status_code=400)
            return JSONResponse({"plain_token": token, "signature": key.sign((ts + token).encode()).hex()})
        timestamp = request.headers.get("x-signature-timestamp", "")
        signature = bytes.fromhex(request.headers.get("x-signature-ed25519", ""))
        key.public_key().verify(signature, timestamp.encode() + body)
        if packet["op"] == 1:
            if type(data) is not int or not 0 <= data <= 0xFFFFFFFF:
                return Response(status_code=400)
            return JSONResponse({"op": 11, "d": data})
        if packet["op"] == 0 and packet.get("t") in {"GROUP_AT_MESSAGE_CREATE", "GROUP_MESSAGE_CREATE"}:
            group, event, content = data["group_openid"], data["id"], data["content"]
            if not isinstance(group, str) or not group or not isinstance(event, str) or not event:
                return Response(status_code=400)
            if not isinstance(content, str) or (packet["t"] == "GROUP_AT_MESSAGE_CREATE" and not content):
                return Response(status_code=400)
            if packet["t"] == "GROUP_MESSAGE_CREATE":
                groups = json.loads(os.environ.get("BAOYAN_QQ_FULL_MESSAGE_GROUPS", "[]"))
                if not isinstance(groups, list) or group not in groups:
                    return JSONResponse({"op": 12, "d": 0})
            if content.strip():
                await run_in_threadpool(deliver, "qq:" + group, event, content,
                                        path=getattr(request.app.state, "message_path", None))
    except InvalidSignature:
        return Response(status_code=403)
    except (KeyError, ValueError, TypeError):
        return Response(status_code=400)
    return JSONResponse({"op": 12, "d": 0})


app = Starlette(routes=[Route("/qq/events", callback, methods=["POST"])])
