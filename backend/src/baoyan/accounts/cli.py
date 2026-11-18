"""Local operator account provisioning. No HTTP admin or public signup bypass."""
import argparse
import asyncio
import json
import os
import secrets
import uuid
from urllib.parse import urlencode

from fastapi_users import BaseUserManager

from . import Accounts, User, UserDatabase
from .schemas import UserCreate
from .settings import AccountSettings


async def issue_setup_link(settings: AccountSettings, email: str, *, display_name: str | None = None) -> dict:
    """Create a verified team member, or issue a reset link for an existing one.

    The reset token is produced by FastAPI Users, expires after one hour, and is
    invalidated by the existing atomic password-change/session-revocation flow.
    Its URL is written only to a private file; callers receive the file path.
    """
    accounts = Accounts(settings)
    await accounts.init()
    try:
        directory = settings.data_dir / "operator-links"
        if directory.is_symlink():
            raise ValueError("账号链接目录不能是符号链接。")
        directory.mkdir(mode=0o700, exist_ok=True)
        directory.chmod(0o700)
        token_holder: list[str] = []

        class OperatorManager(accounts.manager_type):
            async def on_after_register(self, user, request=None):
                pass

            async def on_after_forgot_password(self, user, token, request=None):
                token_holder.append(token)

        async with accounts.sessions() as session:
            database = UserDatabase(session, User)
            manager = OperatorManager(database)
            user = await database.get_by_email(email)
            if display_name is not None:
                if user is not None:
                    raise ValueError("账号已存在；需要新链接时使用 reset-link。")
                payload = UserCreate(email=email, password=secrets.token_urlsafe(48), display_name=display_name)
                # Only this local operator command bypasses the public signup gate.
                user = await BaseUserManager.create(manager, payload, safe=True)
                user = await database.update(user, {"is_verified": True})
            elif user is None or not user.is_active or not user.is_verified:
                raise ValueError("未找到已启用的团队账号。")
            await manager.forgot_password(user)
            if len(token_holder) != 1:
                raise RuntimeError("未生成账号设置链接。")
            url = settings.public_origin + "/reset-password#" + urlencode({"token": token_holder[0]})
            path = directory / f"{uuid.uuid4().hex}.txt"
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
            fd = os.open(path, flags, 0o600)
            with os.fdopen(fd, "w") as handle:
                handle.write(url + "\n")
            return {"user_id": str(user.id), "link_file": str(path),
                    "expires_in_seconds": manager.reset_password_token_lifetime_seconds}
    finally:
        await accounts.close()


async def set_platform_admin(settings: AccountSettings, email: str, enabled: bool):
    """Privilege changes are available only to the server operator CLI."""
    accounts = Accounts(settings)
    await accounts.init()
    try:
        async with accounts.sessions() as session:
            database = UserDatabase(session, User)
            user = await database.get_by_email(email)
            if not user or not user.is_active or not user.is_verified:
                raise ValueError('未找到已启用且已验证的账号')
            await database.update(user, {'is_superuser': enabled})
            return {'user_id': str(user.id), 'platform_admin': enabled}
    finally:
        await accounts.close()


def main():
    parser = argparse.ArgumentParser(description="本机管理员开通团队账号；设置链接只写入私有文件。")
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create", help="新建团队账号并生成一次性密码设置链接")
    create.add_argument("--email", required=True)
    create.add_argument("--name", required=True)
    reset = commands.add_parser("reset-link", help="为已有团队账号重新生成密码设置链接")
    reset.add_argument("--email", required=True)
    for command in ('grant-admin', 'revoke-admin'):
        role = commands.add_parser(command, help='授予/撤销平台通知管理员权限（仅服务器操作员）')
        role.add_argument('--email', required=True)
    args = parser.parse_args()
    try:
        if args.command in ('grant-admin', 'revoke-admin'):
            result = asyncio.run(set_platform_admin(AccountSettings.from_env(), args.email, args.command == 'grant-admin'))
        else:
            result = asyncio.run(issue_setup_link(AccountSettings.from_env(), args.email,
                                display_name=args.name if args.command == "create" else None))
    except Exception as error:
        # Do not print exception payloads that could contain account data or tokens.
        parser.exit(1, f"账号操作失败（{type(error).__name__}），请检查输入、私有配置及数据目录。\n")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
