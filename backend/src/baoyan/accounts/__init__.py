"""Reusable accounts, sessions and student profile, built on FastAPI Users.

Mount ``Accounts.router`` behind the web entrypoint's Origin/Host/CSRF and rate
limits. Call ``init``/``close`` in the app lifespan. No files are written merely
by constructing this object, so schema generation needs no live account database.
"""
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager, closing, contextmanager
from datetime import datetime, timedelta, timezone
import os
import secrets
import sqlite3
import uuid

from email_validator import validate_email, EmailNotValidError
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import OAuth2PasswordRequestForm
from fastapi_users import BaseUserManager, FastAPIUsers, UUIDIDMixin, exceptions
from fastapi_users.authentication import AuthenticationBackend, CookieTransport
from fastapi_users.authentication.strategy.db import DatabaseStrategy
from fastapi_users.db import SQLAlchemyBaseUserTableUUID, SQLAlchemyUserDatabase
from fastapi_users_db_sqlalchemy.access_token import SQLAlchemyAccessTokenDatabase, SQLAlchemyBaseAccessTokenTableUUID
from sqlalchemy import Integer, String, Text, delete, event, insert, literal, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from .mail import deliver
from .schemas import AuthConfig, ProfileRead, ProfileUpdate, UserCreate, UserRead
from .settings import AccountSettings

__all__ = ["Accounts", "AccountSettings", "User"]


class Base(DeclarativeBase):
    pass


class User(SQLAlchemyBaseUserTableUUID, Base):
    display_name: Mapped[str] = mapped_column(String(80), nullable=False)
    university: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    major: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    graduation_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    target_direction: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    bio: Mapped[str] = mapped_column(Text, default="", nullable=False)


class AccessToken(SQLAlchemyBaseAccessTokenTableUUID, Base):
    pass


def can_run_background_job(account_id: str, settings: AccountSettings | None = None) -> bool:
    """Check the same active/verified boundary as session auth without creating or writing the account DB."""
    try:
        identifier = str(uuid.UUID(account_id))
    except ValueError:
        return False
    database = (settings or AccountSettings.from_env()).database
    with closing(sqlite3.connect(database.as_uri() + '?mode=ro', uri=True, timeout=5)) as db:
        return db.execute('SELECT 1 FROM "user" WHERE id=? AND is_active=1 AND is_verified=1',
                          (identifier,)).fetchone() is not None


class UserDatabase(SQLAlchemyUserDatabase[User, uuid.UUID]):
    async def get_by_email(self, email):
        try:
            email = validate_email(str(email).strip(), check_deliverability=False).normalized.casefold()
        except EmailNotValidError:
            return None
        return await super().get_by_email(email)

    async def create(self, create_dict):
        try:
            return await super().create(create_dict)
        except IntegrityError:
            await self.session.rollback()
            # A concurrent registration can win after the initial existence check.
            raise exceptions.UserAlreadyExists() from None

    async def update(self, user, update_dict):
        if "hashed_password" in update_dict or update_dict.get("is_verified") is True:
            statement = update(User).where(User.id == user.id, User.is_active.is_(True))
            if "hashed_password" in update_dict:
                statement = statement.where(User.hashed_password == user.hashed_password)
            if update_dict.get("is_verified") is True:
                statement = statement.where(User.is_verified.is_(False))
            result = await self.session.execute(statement.values(**update_dict).execution_options(synchronize_session=False))
            if result.rowcount != 1:
                await self.session.rollback()
                if "hashed_password" in update_dict:
                    raise exceptions.InvalidResetPasswordToken()
                raise exceptions.InvalidVerifyToken()
            if "hashed_password" in update_dict:
                # Same transaction as the password change: all prior sessions expire.
                await self.session.execute(delete(AccessToken).where(AccessToken.user_id == user.id))
            await self.session.commit()
            await self.session.refresh(user)
            return user
        return await super().update(user, update_dict)


class Accounts:
    @contextmanager
    def session_commit_guard(self, request, owner):
        # Serialize the short task commit/enqueue with logout, reset and disable.
        with closing(sqlite3.connect(self.settings.database, timeout=10)) as db:
            db.execute("BEGIN IMMEDIATE")
            cutoff = datetime.now(timezone.utc) - timedelta(seconds=self.settings.session_lifetime_seconds)
            row = db.execute(
                'SELECT 1 FROM accesstoken t JOIN "user" u ON u.id=t.user_id '
                'WHERE t.token=? AND u.id=? AND u.is_active=1 AND u.is_verified=1 AND t.created_at>=?',
                (request.cookies.get("baoyan_session"), owner, cutoff.replace(tzinfo=None).isoformat(" ")),
            ).fetchone()
            if row is None:
                raise HTTPException(401, detail={"code": "SESSION_REVOKED", "message": "请重新登录工作台。"})
            yield

    def __init__(self, settings: AccountSettings):
        self.settings = settings
        self.secret = settings.secret
        self.engine = create_async_engine(f"sqlite+aiosqlite:///{settings.database}", connect_args={"timeout": 15})
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)
        self._ready = False

        @event.listens_for(self.engine.sync_engine, "connect")
        def configure_sqlite(connection, _):
            cursor = connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA busy_timeout=15000")
            cursor.close()

        async def get_session() -> AsyncGenerator[AsyncSession, None]:
            async with self.sessions() as session:
                yield session

        async def get_user_db(session=Depends(get_session)):
            yield UserDatabase(session, User)

        accounts = self

        class Manager(UUIDIDMixin, BaseUserManager[User, uuid.UUID]):
            def __init__(self, database):
                super().__init__(database)
                if not accounts.secret:
                    raise RuntimeError("Accounts.init() must run before accepting requests")
                self.verification_token_secret = accounts.secret
                self.reset_password_token_secret = accounts.secret

            async def validate_password(self, password, user):
                if not 10 <= len(password) <= 128:
                    raise exceptions.InvalidPasswordException(reason="密码长度需为 10 至 128 个字符。")

            async def create(self, user_create, safe=False, request=None):
                if settings.registration_mode == "closed":
                    raise HTTPException(403, "REGISTRATION_CLOSED")
                if settings.registration_mode == "invite":
                    supplied = (user_create.invite_code or "").encode()
                    if not secrets.compare_digest(supplied, settings.invite_code.encode()):
                        raise HTTPException(400, "INVITE_CODE_INVALID")
                return await super().create(user_create, safe=True, request=request)

            async def authenticate(self, credentials: OAuth2PasswordRequestForm):
                if not 10 <= len(credentials.password) <= 128 or len(credentials.username) > 320:
                    return None
                return await super().authenticate(credentials)

            async def on_after_register(self, user, request=None):
                await self.request_verify(user, request)

            async def on_after_request_verify(self, user, token, request=None):
                await deliver(settings, user.email, token, "verify")

            async def on_after_forgot_password(self, user, token, request=None):
                await deliver(settings, user.email, token, "reset")

        # Operator-only CLI reuses the library's password hashing and reset flow.
        self.manager_type = Manager

        async def get_manager(database=Depends(get_user_db)):
            yield Manager(database)

        async def get_token_db(session=Depends(get_session)):
            yield SQLAlchemyAccessTokenDatabase(session, AccessToken)

        class SessionStrategy(DatabaseStrategy):
            async def write_token(self, user):
                # The password can be reset between authentication and issuance.
                # One conditional INSERT serializes against password changes; a
                # reset before this rejects the stale login, a reset after deletes it.
                values = self._create_access_token_dict(user)
                source = select(literal(values["token"]), User.id, literal(datetime.now(timezone.utc))).where(
                    User.id == user.id, User.hashed_password == user.hashed_password,
                    User.is_active.is_(True), User.is_verified.is_(True),
                )
                statement = insert(AccessToken).from_select(["token", "user_id", "created_at"], source)
                result = await self.database.session.execute(statement)
                if result.rowcount != 1:
                    await self.database.session.rollback()
                    raise HTTPException(400, "LOGIN_BAD_CREDENTIALS")
                await self.database.session.commit()
                return values["token"]

        def get_strategy(database=Depends(get_token_db)):
            return SessionStrategy(database, lifetime_seconds=settings.session_lifetime_seconds)

        transport = CookieTransport(
            cookie_name="baoyan_session", cookie_max_age=settings.session_lifetime_seconds,
            cookie_path="/web-api", cookie_secure=settings.environment == "production",
            cookie_httponly=True, cookie_samesite="lax",
        )
        backend = AuthenticationBackend(name="cookie", transport=transport, get_strategy=get_strategy)
        self.users = FastAPIUsers[User, uuid.UUID](get_manager, [backend])
        # Whoever the cookie belongs to; only /auth/me uses it, so a tab can always learn its real identity.
        self.session_user = self.users.current_user(active=True, verified=True)

        async def current_user(request: Request, user: User = Depends(self.session_user)) -> User:
            # A page sends the account it last confirmed. If another tab has since signed in as someone
            # else, the shared cookie must not act on the new account with the old page's data.
            expected = request.headers.getlist("x-workspace-user")
            if expected and expected != [str(user.id)]:
                raise HTTPException(409, {"code": "SESSION_CHANGED", "message": "登录账号已变化，请重新确认后继续。"})
            return user

        self.current_user = current_user
        self.router = APIRouter(prefix="/web-api")
        self.router.include_router(self.users.get_register_router(UserRead, UserCreate), prefix="/auth", tags=["accounts"])
        self.router.include_router(self.users.get_auth_router(backend, requires_verification=True), prefix="/auth", tags=["accounts"])
        self.router.include_router(self.users.get_verify_router(UserRead), prefix="/auth", tags=["accounts"])
        self.router.include_router(self.users.get_reset_password_router(), prefix="/auth", tags=["accounts"])

        @self.router.get("/auth/config", response_model=AuthConfig, tags=["accounts"])
        async def auth_config():
            return AuthConfig(registration_mode=settings.registration_mode, email_delivery=settings.mail_backend)

        @self.router.get("/auth/me", response_model=UserRead, tags=["accounts"])
        async def me(user=Depends(self.session_user)):
            return user

        @self.router.get("/account/profile", response_model=ProfileRead, tags=["accounts"])
        async def profile(user=Depends(self.current_user)):
            return user

        @self.router.patch("/account/profile", response_model=ProfileRead, tags=["accounts"])
        async def update_profile(payload: ProfileUpdate, user=Depends(self.current_user), database=Depends(get_user_db)):
            return await database.update(user, payload.model_dump(exclude_unset=True))

    async def init(self):
        if self._ready:
            return
        directory = self.settings.data_dir
        if directory.is_symlink():
            raise ValueError("账号数据目录不能是符号链接。")
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        directory.chmod(0o700)
        for private_path in [self.settings.database, directory / "secret", self.settings.outbox]:
            if private_path.is_symlink():
                raise ValueError("账号私有文件不能是符号链接。")
        if self.secret is None:
            secret_file = directory / "secret"
            try:
                fd = os.open(secret_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            except FileExistsError:
                self.secret = secret_file.read_text().strip()
                secret_file.chmod(0o600)
            else:
                self.secret = secrets.token_urlsafe(48)
                with os.fdopen(fd, "w") as handle:
                    handle.write(self.secret + "\n")
            if len(self.secret.encode()) < 32:
                raise ValueError("账号签名密钥无效，请检查私有配置。")
        # Pre-create with 0600 so there is no world-readable SQLite creation window.
        fd = os.open(self.settings.database, os.O_WRONLY | os.O_CREAT, 0o600)
        os.close(fd)
        self.settings.database.chmod(0o600)
        async with self.engine.begin() as connection:
            await connection.execute(text("PRAGMA journal_mode=WAL"))
            version = (await connection.execute(text("PRAGMA user_version"))).scalar_one()
            if version not in {0, 1}:
                raise RuntimeError("账号数据库版本不兼容，必须先迁移。")
            if version == 0:
                tables = (await connection.execute(text("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"))).all()
                if tables:
                    raise RuntimeError("未识别的账号数据库，拒绝自动覆盖。")
                await connection.run_sync(Base.metadata.create_all)
                await connection.execute(text("PRAGMA user_version=1"))
            # Sessions have fixed expiry; startup cleanup bounds historical rows.
            cutoff = datetime.now(timezone.utc) - timedelta(seconds=self.settings.session_lifetime_seconds)
            await connection.execute(delete(AccessToken).where(AccessToken.created_at < cutoff))
        self._ready = True

    async def close(self):
        await self.engine.dispose()
        self._ready = False

    @asynccontextmanager
    async def lifespan(self, app):
        await self.init()
        try:
            yield
        finally:
            await self.close()
