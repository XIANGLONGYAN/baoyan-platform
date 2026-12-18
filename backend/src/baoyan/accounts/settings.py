"""Account configuration. Production never falls back to development mail or keys."""
from dataclasses import dataclass, field
import ipaddress
import os
from pathlib import Path
from urllib.parse import urlsplit

from baoyan.paths import PROJECT_ROOT


@dataclass(frozen=True)
class AccountSettings:
    data_dir: Path
    public_origin: str = "http://127.0.0.1:18080"
    environment: str = "development"
    registration_mode: str = "open"
    invite_code: str | None = field(default=None, repr=False)
    secret: str | None = field(default=None, repr=False)
    mail_backend: str = "local"
    smtp_host: str | None = None
    smtp_port: int = 465
    smtp_username: str | None = field(default=None, repr=False)
    smtp_password: str | None = field(default=None, repr=False)
    smtp_from: str | None = None
    smtp_security: str = "ssl"
    session_lifetime_seconds: int = 7 * 24 * 3600

    def __post_init__(self):
        object.__setattr__(self, "data_dir", Path(self.data_dir).expanduser().absolute())
        origin = urlsplit(self.public_origin)
        if (origin.scheme not in {"http", "https"} or not origin.hostname or
                origin.username is not None or origin.password is not None or origin.path or origin.query or origin.fragment):
            raise ValueError("ACCOUNT_PUBLIC_ORIGIN 必须是无路径和用户信息的 http(s) 来源。")
        try:
            origin.port
        except ValueError as error:
            raise ValueError("ACCOUNT_PUBLIC_ORIGIN 端口无效。") from error
        try:
            local = origin.hostname == "localhost" or ipaddress.ip_address(origin.hostname).is_loopback
        except ValueError:
            local = origin.hostname == "localhost"
        if self.environment not in {"development", "production"}:
            raise ValueError("ACCOUNT_ENVIRONMENT 必须为 development 或 production。")
        if self.mail_backend not in {"local", "smtp", "disabled"}:
            raise ValueError("ACCOUNT_MAIL_BACKEND 必须为 local、smtp 或 disabled。")
        if self.registration_mode not in {"open", "invite", "closed"}:
            raise ValueError("ACCOUNT_REGISTRATION_MODE 必须为 open、invite 或 closed。")
        if self.mail_backend == "disabled" and self.registration_mode != "closed":
            raise ValueError("停用邮件时必须关闭公众注册，由管理员开通账号。")
        if self.registration_mode == "invite" and not self.invite_code:
            raise ValueError("邀请注册必须配置 ACCOUNT_INVITE_CODE。")
        if self.secret is not None and len(self.secret.encode()) < 32:
            raise ValueError("ACCOUNT_SECRET 至少需要 32 字节。")
        if not 300 <= self.session_lifetime_seconds <= 30 * 24 * 3600:
            raise ValueError("会话时长必须在 5 分钟至 30 天之间。")
        if self.environment == "development" and not local:
            raise ValueError("开发模式只允许本机来源；公开部署请使用 production。")
        if self.environment == "production":
            if origin.scheme != "https" or local:
                raise ValueError("生产环境必须配置公开 HTTPS 来源。")
            if not self.secret or self.mail_backend == "local":
                raise ValueError("生产环境必须显式配置 ACCOUNT_SECRET；邮件使用 SMTP，或在关闭注册时停用。")
            if self.registration_mode not in {"open", "invite", "closed"}:
                raise ValueError("生产环境注册模式无效。")
            if self.registration_mode == "open" and self.mail_backend != "smtp":
                raise ValueError("公开注册必须使用 SMTP 邮件，以完成邮箱验证。")
            if self.registration_mode == "invite" and len(self.invite_code or "") < 16:
                raise ValueError("生产内测必须使用至少 16 字符的邀请码。")
        if self.mail_backend == "smtp":
            if not all([self.smtp_host, self.smtp_username, self.smtp_password, self.smtp_from]):
                raise ValueError("SMTP 必须配置主机、用户名、密码和发件地址。")
            if self.smtp_security not in {"ssl", "starttls"} or not 1 <= self.smtp_port <= 65535:
                raise ValueError("SMTP 必须使用 ssl 或 starttls 和有效端口。")
            if any("\n" in value or "\r" in value for value in [self.smtp_host, self.smtp_from]):
                raise ValueError("SMTP 配置无效。")

    @property
    def database(self) -> Path:
        return self.data_dir / "accounts.sqlite3"

    @property
    def outbox(self) -> Path:
        return self.data_dir / "outbox"

    @classmethod
    def from_env(cls):
        def env(name, default=None):
            return os.environ.get("ACCOUNT_" + name, default)
        return cls(
            data_dir=Path(env("DATA_DIR", str(PROJECT_ROOT / "var/accounts"))),
            public_origin=env("PUBLIC_ORIGIN", "http://127.0.0.1:18080"),
            environment=env("ENVIRONMENT", "development"),
            registration_mode=env("REGISTRATION_MODE", "open"),
            invite_code=env("INVITE_CODE"), secret=env("SECRET"),
            mail_backend=env("MAIL_BACKEND", "local"), smtp_host=env("SMTP_HOST"),
            smtp_port=int(env("SMTP_PORT", "465")), smtp_username=env("SMTP_USERNAME"),
            smtp_password=env("SMTP_PASSWORD"), smtp_from=env("SMTP_FROM"),
            smtp_security=env("SMTP_SECURITY", "ssl"),
        )
