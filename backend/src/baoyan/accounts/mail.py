"""Verification/reset mail; local outbox is private and never served over HTTP."""
import logging
import os
import smtplib
import ssl
import uuid
from email.message import EmailMessage
from urllib.parse import urlencode

import anyio
from .settings import AccountSettings

logger = logging.getLogger(__name__)


async def deliver(settings: AccountSettings, email: str, token: str, kind: str):
    """Keep request responses generic, even if delivery fails; log no secrets or PII."""
    if settings.mail_backend == "disabled":
        return
    path = "verify-email" if kind == "verify" else "reset-password"
    purpose = "验证邮箱" if kind == "verify" else "重置密码"
    message = EmailMessage()
    message["From"] = settings.smtp_from or "development@localhost"
    message["To"] = email
    message["Subject"] = f"保研工作台 — {purpose}"
    url = f"{settings.public_origin}/{path}#{urlencode({'token': token})}"
    message.set_content(f"请打开以下链接{purpose}，链接在 1 小时后失效。\n\n{url}\n\n如果这不是你的操作，请忽略这封邮件。\n")
    try:
        await anyio.to_thread.run_sync(_send, settings, message)
    except (OSError, smtplib.SMTPException, ValueError):
        # Returning a different result for an existing account would leak registration.
        logger.error("Account email delivery failed; check configured mail service or private outbox permissions.")


def _send(settings: AccountSettings, message: EmailMessage):
    if settings.mail_backend == "local":
        if settings.outbox.is_symlink():
            raise ValueError("Private outbox cannot be a symlink")
        settings.outbox.mkdir(mode=0o700, exist_ok=True)
        settings.outbox.chmod(0o700)
        path = settings.outbox / f"{uuid.uuid4().hex}.eml"
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(message.as_bytes())
        return
    context = ssl.create_default_context()
    if settings.smtp_security == "ssl":
        client = smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=15, context=context)
    else:
        client = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15)
    with client:
        if settings.smtp_security == "starttls":
            client.ehlo()
            client.starttls(context=context)
            client.ehlo()
        client.login(settings.smtp_username, settings.smtp_password)
        client.send_message(message)
