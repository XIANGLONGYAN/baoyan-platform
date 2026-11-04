"""Disposable browser preview. Synthetic accounts only; no .env, model or collector."""
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient
import uvicorn

from baoyan.accounts import AccountSettings
from baoyan.modules.xiaohongshu.settings import Settings
from baoyan.web import create_web_app


def main():
    origin = "http://127.0.0.1:18083"
    with TemporaryDirectory(prefix="yanlu-profile-preview-") as directory:
        root = Path(directory)
        app = create_web_app(Settings(root / "state", "synthetic-profile-preview-internal-key", collection_enabled=False),
                             account_settings=AccountSettings(root / "accounts", public_origin=origin,
                                 secret="synthetic-profile-preview-secret-at-least-32-chars"),
                             enqueue=lambda _: None)
        with TestClient(app, base_url=origin, client=("127.0.0.1", 12345)) as client:
            import re
            from email import policy
            from email.parser import BytesParser
            from urllib.parse import unquote
            headers = {"X-Workspace-Client": "web", "Origin": origin}
            for email in ("profile-preview@example.com", "profile-second@example.com"):
                response = client.post("/web-api/auth/register", headers=headers, json={
                    "email": email, "password": "synthetic-account-password", "display_name": "合成画像测试用户"})
                response.raise_for_status()
                mail = max((root / "accounts/outbox").glob("*.eml"), key=lambda p: p.stat().st_mtime_ns)
                content = BytesParser(policy=policy.default).parsebytes(mail.read_bytes()).get_body(preferencelist=("plain",)).get_content()
                token = unquote(re.search(r"#token=([^\s<>]+)", content).group(1))
                client.post("/web-api/auth/verify", headers=headers, json={"token": token}).raise_for_status()
        print("合成画像验收：http://127.0.0.1:18083；数据仅存在临时目录，不调用外部服务。", flush=True)
        uvicorn.run(app, host="127.0.0.1", port=18083, access_log=False, proxy_headers=False)


if __name__ == "__main__":
    main()
