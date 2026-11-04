from __future__ import annotations

import warnings
from dataclasses import dataclass, field
from typing import Any

from .config import ConfigError, credential_value

_CREDENTIAL_FIELDS = {"username", "password", "username_env", "password_env"}


@dataclass(frozen=True)
class AccountContext:
    """One immutable institutional identity shared by every provider in a task."""

    account_id: str
    institution: str
    username: str | None
    password: str | None = field(repr=False)
    username_env: str | None = None
    password_env: str | None = field(default=None, repr=False)
    browser: dict[str, Any] = field(default_factory=dict)
    provider_configs: dict[str, dict[str, Any]] = field(default_factory=dict)
    migration_warnings: tuple[str, ...] = ()

    def provider_config(self, provider: str) -> dict[str, Any]:
        """Return non-credential provider settings without changing identity."""
        value = self.provider_configs.get(provider, {})
        if not isinstance(value, dict):
            raise ConfigError(
                f"Provider settings for '{self.account_id}/{provider}' must be a table."
            )
        return dict(value)


def _legacy_credential_source(
    account: dict[str, Any], name: str
) -> tuple[dict[str, Any] | None, list[str]]:
    providers = account.get("providers") or {}
    sources: list[tuple[str, dict[str, Any]]] = []
    if isinstance(providers, dict):
        for provider_name, provider in providers.items():
            if not isinstance(provider, dict):
                continue
            if provider.get(name) not in (None, "") or provider.get(
                f"{name}_env"
            ) not in (
                None,
                "",
            ):
                sources.append((str(provider_name), provider))
    if not sources:
        return None, []
    signatures = {
        (str(source.get(name) or ""), str(source.get(f"{name}_env") or ""))
        for _, source in sources
    }
    if len(signatures) > 1:
        names = ", ".join(provider for provider, _ in sources)
        raise ConfigError(
            f"Account '{account.get('id', '<missing>')}' has conflicting legacy "
            f"provider-level {name} credentials in: {names}. Move one institutional "
            "credential to the account table; account rotation is not allowed."
        )
    provider_name, source = sources[0]
    return source, [
        (
            f"legacy provider-level {name} was read from {provider_name}; "
            "move it to the account table"
        )
    ]


def _resolve_top_credential(
    account: dict[str, Any], name: str
) -> tuple[str | None, list[str]]:
    if account.get(name) not in (None, "") or account.get(f"{name}_env") not in (
        None,
        "",
    ):
        return credential_value(account, {}, name, required=False), []
    legacy, messages = _legacy_credential_source(account, name)
    if legacy is None:
        return None, messages
    return credential_value(account, legacy, name, required=False), messages


def build_account_context(account: dict[str, Any]) -> AccountContext:
    account_id = str(account.get("id") or "").strip()
    institution = str(account.get("institution") or "").strip()
    if not account_id or not institution:
        raise ConfigError("The selected account requires id and institution.")
    username, username_warnings = _resolve_top_credential(account, "username")
    password, password_warnings = _resolve_top_credential(account, "password")
    messages = tuple(username_warnings + password_warnings)
    for message in messages:
        warnings.warn(message, DeprecationWarning, stacklevel=2)

    providers = account.get("providers") or {}
    if not isinstance(providers, dict):
        raise ConfigError(f"Account '{account_id}' providers must be a table.")
    sanitized: dict[str, dict[str, Any]] = {}
    for name, provider in providers.items():
        if not isinstance(provider, dict):
            raise ConfigError(f"Provider '{account_id}/{name}' must be a table.")
        sanitized[str(name)] = {
            key: value
            for key, value in provider.items()
            if key not in _CREDENTIAL_FIELDS
        }
    browser = account.get("browser") or {}
    if not isinstance(browser, dict):
        raise ConfigError(f"Account '{account_id}' browser must be a table.")
    return AccountContext(
        account_id=account_id,
        institution=institution,
        username=username,
        password=password,
        username_env=(
            str(account.get("username_env")) if account.get("username_env") else None
        ),
        password_env=(
            str(account.get("password_env")) if account.get("password_env") else None
        ),
        browser=dict(browser),
        provider_configs=sanitized,
        migration_warnings=messages,
    )


def provider_has_duplicate_credentials(provider: dict[str, Any]) -> bool:
    return any(provider.get(field) not in (None, "") for field in _CREDENTIAL_FIELDS)
