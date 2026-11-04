from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - Python 3.10
    import tomli as tomllib


SUPPORTED_PROVIDERS = (
    "sciencedirect",
    "springer",
    "ieee",
    "wiley",
    "cnki",
    "informs",
    "generic",
)
DEFAULT_SETTINGS: dict[str, Any] = {
    "max_attempts": 3,
    "retry_base_seconds": 3.0,
    "retry_max_seconds": 30.0,
    "verification_wait_seconds": 600,
    "verification_poll_seconds": 5,
    "min_request_delay_seconds": 3.0,
    "max_delay_seconds": 6.0,
    "page_action_min_interval_seconds": 1.0,
    "page_action_max_interval_seconds": 2.0,
    "post_verification_pause_seconds": 3.0,
    "preflight_settle_seconds": 4.0,
    "preflight_max_age_seconds": 1200,
}
_ACCOUNT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_ENV_REF_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")
_CREDENTIAL_FIELDS = ("username", "password", "username_env", "password_env")
_DEPRECATED_FIELDS = {
    "fallback_skill",
    "fallback_route",
    "school_json",
    "browser_proxy_url",
    "proxy_target_id",
    "profile_dir",
    "debug_port",
    "browser_executable",
    "attach_existing",
}


class ConfigError(ValueError):
    """Raised when the private account configuration is missing or unsafe."""


def environment_value(name: str) -> str | None:
    value = os.environ.get(name)
    if value is not None:
        return value
    if os.name != "nt":
        return None
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
            persistent, _ = winreg.QueryValueEx(key, name)
        return str(persistent)
    except (FileNotFoundError, OSError):
        return None


def default_config_path() -> Path:
    explicit = os.environ.get("PAPER_SCRAPER_CONFIG")
    if explicit:
        return Path(os.path.expandvars(os.path.expanduser(explicit))).resolve()
    if os.name == "nt" and os.environ.get("APPDATA"):
        return Path(os.environ["APPDATA"]) / "paper-scraper" / "accounts.toml"
    return Path.home() / ".config" / "paper-scraper" / "accounts.toml"


def load_config(
    path: str | os.PathLike[str] | None = None,
) -> tuple[dict[str, Any], Path]:
    config_path = Path(path).expanduser() if path else default_config_path()
    config_path = config_path.resolve()
    if not config_path.is_file():
        raise ConfigError(
            f"Config file not found: {config_path}. Copy assets/accounts.example.toml "
            "to this private path and edit it."
        )
    try:
        with config_path.open("rb") as handle:
            data = tomllib.load(handle)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"Invalid TOML in {config_path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError("The config root must be a TOML table.")
    return data, config_path


def expand_value(value: str, *, field: str) -> str:
    missing: list[str] = []

    def replace(match: re.Match[str]) -> str:
        name = match.group(1)
        current = environment_value(name)
        if current is None:
            missing.append(name)
            return match.group(0)
        return current

    expanded = _ENV_REF_RE.sub(replace, value)
    if missing:
        raise ConfigError(
            f"{field} references unset environment variable(s): "
            f"{', '.join(sorted(set(missing)))}"
        )
    return os.path.expandvars(os.path.expanduser(expanded))


def resolve_path(
    value: str | os.PathLike[str], *, config_path: Path, field: str
) -> Path:
    expanded = Path(expand_value(str(value), field=field))
    if not expanded.is_absolute():
        expanded = config_path.parent / expanded
    return expanded.resolve()


def get_settings(config: dict[str, Any]) -> dict[str, Any]:
    raw = config.get("settings") or {}
    if not isinstance(raw, dict):
        raise ConfigError("[settings] must be a table.")
    result = dict(DEFAULT_SETTINGS)
    result.update(raw)
    # Legacy delay spelling remains readable during migration.
    if "min_request_delay_seconds" not in raw and "min_delay_seconds" in raw:
        result["min_request_delay_seconds"] = raw["min_delay_seconds"]
    return result


def get_accounts(config: dict[str, Any]) -> list[dict[str, Any]]:
    raw = config.get("accounts") or {}
    result: list[dict[str, Any]] = []
    if isinstance(raw, list):
        for index, value in enumerate(raw, 1):
            if not isinstance(value, dict):
                raise ConfigError(f"accounts entry {index} must be a table.")
            result.append(dict(value))
        return result
    if isinstance(raw, dict):
        for account_id, value in raw.items():
            if not isinstance(value, dict):
                raise ConfigError(f"[accounts.{account_id}] must be a table.")
            current = dict(value)
            embedded = str(current.get("id") or account_id)
            if embedded != str(account_id):
                raise ConfigError(
                    f"Account key '{account_id}' conflicts with embedded id '{embedded}'."
                )
            current["id"] = str(account_id)
            result.append(current)
        return result
    raise ConfigError(
        "accounts must be keyed [accounts.<id>] tables or legacy [[accounts]]."
    )


def select_account(config: dict[str, Any], account_id: str | None) -> dict[str, Any]:
    accounts = get_accounts(config)
    if not accounts:
        raise ConfigError("No institutional account is configured.")
    selected = account_id or str(get_settings(config).get("default_account") or "")
    if not selected and len(accounts) == 1:
        return accounts[0]
    for account in accounts:
        if str(account.get("id") or "") == selected:
            return account
    available = ", ".join(str(value.get("id") or "<missing>") for value in accounts)
    raise ConfigError(
        f"Unknown account '{selected}'. Configured account IDs: {available}"
    )


def provider_settings(account: dict[str, Any], provider: str) -> dict[str, Any]:
    providers = account.get("providers") or {}
    if not isinstance(providers, dict):
        raise ConfigError(f"Account '{account.get('id')}' providers must be a table.")
    value = providers.get(provider) or {}
    if not isinstance(value, dict):
        raise ConfigError(f"Provider settings for '{provider}' must be a table.")
    return dict(value)


def credential_value(
    account: dict[str, Any],
    provider: dict[str, Any],
    name: str,
    *,
    required: bool = False,
) -> str | None:
    env_key = f"{name}_env"
    # Account-level identity always wins. Provider-level values are accepted
    # solely so a legacy private file can be migrated without losing access.
    source = account
    if account.get(name) in (None, "") and account.get(env_key) in (None, ""):
        source = provider
    direct = source.get(name)
    env_name = source.get(env_key)
    if direct not in (None, "") and env_name not in (None, ""):
        raise ConfigError(
            f"Set only one of '{name}' and '{env_key}' for account "
            f"'{account.get('id', '<missing>')}'."
        )
    value: str | None = None
    if env_name not in (None, ""):
        value = environment_value(str(env_name))
        if value is None:
            raise ConfigError(
                f"Environment variable '{env_name}' required by account "
                f"'{account.get('id', '<missing>')}' is not set."
            )
    elif direct not in (None, ""):
        value = expand_value(str(direct), field=name)
    if required and not value:
        raise ConfigError(
            f"Account '{account.get('id', '<missing>')}' requires '{name}' or '{env_key}'."
        )
    return value


def state_dir(config: dict[str, Any], config_path: Path) -> Path:
    raw = get_settings(config).get("state_dir")
    if raw:
        return resolve_path(raw, config_path=config_path, field="settings.state_dir")
    if os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        return Path(os.environ["LOCALAPPDATA"]) / "paper-scraper"
    return Path.home() / ".local" / "state" / "paper-scraper"


def output_dir(config: dict[str, Any], config_path: Path) -> Path:
    raw = get_settings(config).get("output_dir") or "./downloads"
    return resolve_path(raw, config_path=config_path, field="settings.output_dir")


def local_doi_api_settings(config: dict[str, Any]) -> dict[str, Any]:
    raw = config.get("local_doi_api") or {}
    if not isinstance(raw, dict):
        raise ConfigError("[local_doi_api] must be a table.")
    result = {
        "enabled": True,
        "url": "http://127.0.0.1:8800/v1/downloads/dois",
        "timeout_seconds": 180,
        "verify_cache": True,
        "force": False,
    }
    result.update(raw)
    legacy = config.get("settings") or {}
    if "url" not in raw and legacy.get("local_doi_api_url"):
        result["url"] = legacy["local_doi_api_url"]
    if "enabled" not in raw and "local_doi_api_enabled" in legacy:
        result["enabled"] = bool(legacy["local_doi_api_enabled"])
    return result


def browseract_settings(config: dict[str, Any]) -> dict[str, Any]:
    raw = config.get("browseract") or {}
    if not isinstance(raw, dict):
        raise ConfigError("[browseract] must be a table.")
    result = {
        "command_timeout_seconds": 120,
        "public": {},
    }
    result.update(raw)
    if not isinstance(result.get("public"), dict):
        raise ConfigError("[browseract.public] must be a table.")
    return result


def auth_mode(provider: dict[str, Any]) -> str:
    return str(provider.get("auth_mode") or "browseract").strip().lower()


def delay_range(config: dict[str, Any]) -> tuple[float, float]:
    settings = get_settings(config)
    low = float(settings.get("min_request_delay_seconds", 3.0))
    high = float(settings.get("max_delay_seconds", max(low, 6.0)))
    if low < 1 or high < low:
        raise ConfigError("Request delays must satisfy 1 <= minimum <= maximum.")
    return low, high


def config_warnings(config: dict[str, Any]) -> list[str]:
    warnings: list[str] = []
    if int(config.get("version") or 1) < 2 or isinstance(config.get("accounts"), list):
        warnings.append("legacy account layout detected; run migrate-config")
    for account in get_accounts(config):
        providers = account.get("providers") or {}
        for provider_name, provider in (
            providers.items() if isinstance(providers, dict) else []
        ):
            if isinstance(provider, dict) and any(
                provider.get(field) not in (None, "") for field in _CREDENTIAL_FIELDS
            ):
                warnings.append(
                    f"{account.get('id')}/{provider_name} contains legacy duplicate credentials; "
                    "account-level credentials take priority"
                )
            if isinstance(provider, dict) and any(
                field in provider for field in _DEPRECATED_FIELDS
            ):
                warnings.append(
                    f"{account.get('id')}/{provider_name} contains deprecated fields"
                )
            if isinstance(provider, dict):
                baseline = str(provider.get("preflight_doi") or "").strip()
                mapping = provider.get("preflight_dois") or {}
                if not baseline and not mapping:
                    warnings.append(
                        f"{account.get('id')}/{provider_name} has no baseline DOI; "
                        "institutional retrieval will stop before opening target papers"
                    )
                elif "replace_with" in baseline.lower() or (
                    isinstance(mapping, dict)
                    and any(
                        "replace_with" in str(value).lower()
                        for value in mapping.values()
                    )
                ):
                    warnings.append(
                        f"{account.get('id')}/{provider_name} contains a placeholder "
                        "baseline DOI"
                    )
    return warnings


def validate_config(config: dict[str, Any], *, check_secrets: bool = True) -> list[str]:
    errors: list[str] = []
    try:
        accounts = get_accounts(config)
        settings = get_settings(config)
        local_api = local_doi_api_settings(config)
        browseract = browseract_settings(config)
    except ConfigError as exc:
        return [str(exc)]
    seen: set[str] = set()
    public_browser_id = str((browseract.get("public") or {}).get("browser_id") or "")
    if not public_browser_id:
        errors.append("browseract.public.browser_id is required")
    for account in accounts:
        account_id = str(account.get("id") or "")
        if not _ACCOUNT_ID_RE.fullmatch(account_id):
            errors.append(f"invalid account id: {account_id!r}")
        if account_id in seen:
            errors.append(f"duplicate account id: {account_id}")
        seen.add(account_id)
        if not str(account.get("institution") or "").strip():
            errors.append(f"account '{account_id}' requires institution")
        providers = account.get("providers") or {}
        if not isinstance(providers, dict):
            errors.append(f"account '{account_id}' providers must be a table")
            continue
        unknown = sorted(set(providers) - set(SUPPORTED_PROVIDERS))
        if unknown:
            errors.append(
                f"account '{account_id}' has unsupported providers: {', '.join(unknown)}"
            )
        if check_secrets:
            try:
                credential_value(account, {}, "username", required=False)
                credential_value(account, {}, "password", required=False)
            except ConfigError as exc:
                errors.append(str(exc))
        account_browser_id = str((account.get("browser") or {}).get("browser_id") or "")
        for provider_name, provider in providers.items():
            if not isinstance(provider, dict):
                continue
            provider_browser_id = str(provider.get("browser_id") or account_browser_id)
            if not provider_browser_id:
                errors.append(
                    f"account '{account_id}' provider '{provider_name}' requires browser_id"
                )
            elif provider_browser_id == public_browser_id:
                errors.append(
                    f"account '{account_id}' provider '{provider_name}' must not reuse "
                    "the clean public BrowserAct browser_id"
                )
    try:
        max_attempts = int(settings["max_attempts"])
        retry_base = float(settings["retry_base_seconds"])
        retry_max = float(settings["retry_max_seconds"])
        if max_attempts < 1 or retry_base < 0 or retry_max < retry_base:
            errors.append(
                "retry settings must satisfy attempts >= 1 and 0 <= base <= max"
            )
    except (TypeError, ValueError, KeyError):
        errors.append("retry settings must be numeric")
    try:
        delay_range(config)
    except (ConfigError, TypeError, ValueError) as exc:
        errors.append(str(exc))
    try:
        preflight_settle = float(settings["preflight_settle_seconds"])
        preflight_max_age = float(settings["preflight_max_age_seconds"])
        if not 0 <= preflight_settle <= 30:
            errors.append("preflight_settle_seconds must be between 0 and 30")
        if preflight_max_age <= 0:
            errors.append("preflight_max_age_seconds must be greater than zero")
    except (TypeError, ValueError, KeyError):
        errors.append("preflight timing settings must be numeric")
    try:
        action_low = float(settings["page_action_min_interval_seconds"])
        action_high = float(settings["page_action_max_interval_seconds"])
        post_verification = float(settings["post_verification_pause_seconds"])
        if action_low < 0 or action_high < action_low:
            errors.append("page action timing must satisfy 0 <= minimum <= maximum")
        if not 0 <= post_verification <= 30:
            errors.append("post_verification_pause_seconds must be between 0 and 30")
    except (TypeError, ValueError, KeyError):
        errors.append("page action and post-verification timing must be numeric")
    for account in accounts:
        providers = account.get("providers") or {}
        if not isinstance(providers, dict):
            continue
        for provider_name, provider in providers.items():
            if not isinstance(provider, dict):
                continue
            mode = str(provider.get("auth_mode") or "").strip().lower()
            auth_routes = provider.get("auth_routes") or {}
            if auth_routes and not isinstance(auth_routes, dict):
                errors.append(
                    f"{account.get('id')}/{provider_name}.auth_routes must be a table"
                )
                auth_routes = {}
            if mode == "form":
                routes_to_check: list[tuple[str, dict[str, Any]]] = [
                    ("default", dict(provider))
                ]
                if isinstance(auth_routes, dict):
                    for domain, route in auth_routes.items():
                        if not isinstance(route, dict):
                            errors.append(
                                f"{account.get('id')}/{provider_name}.auth_routes."
                                f"{domain} must be a table"
                            )
                            continue
                        merged = dict(provider)
                        merged.update(route)
                        routes_to_check.append((str(domain), merged))
                for route_name, route in routes_to_check:
                    prefix = (
                        f"{account.get('id')}/{provider_name} authentication route "
                        f"{route_name}"
                    )
                    if not str(
                        route.get("login_url")
                        or route.get("institution_entry_url")
                        or ""
                    ).strip():
                        errors.append(f"{prefix} requires login_url")
                    has_steps = isinstance(route.get("steps"), list) and bool(
                        route.get("steps")
                    )
                    has_selectors = all(
                        route.get(field)
                        for field in (
                            "username_selector",
                            "password_selector",
                            "submit_selector",
                        )
                    )
                    if not has_steps and not has_selectors:
                        errors.append(
                            f"{prefix} requires declarative steps or credential selectors"
                        )
                    if not any(
                        route.get(field) not in (None, "", [], {})
                        for field in (
                            "success_selector",
                            "success_text_contains",
                            "success_cookie_names",
                            "success_cookie_domains",
                        )
                    ):
                        errors.append(
                            f"{prefix} requires institution-specific success evidence; "
                            "a publisher URL alone is insufficient"
                        )
            mapping = provider.get("preflight_dois") or {}
            if mapping and not isinstance(mapping, dict):
                errors.append(
                    f"{account.get('id')}/{provider_name}.preflight_dois must be a table"
                )
            prefix_mapping = provider.get("preflight_hosts_by_doi_prefix") or {}
            if prefix_mapping and not isinstance(prefix_mapping, dict):
                errors.append(
                    f"{account.get('id')}/{provider_name}."
                    "preflight_hosts_by_doi_prefix must be a table"
                )
    if local_api.get("enabled"):
        from .local_doi_api import LocalDoiApiError, validate_endpoint_url

        try:
            validate_endpoint_url(str(local_api.get("url") or ""), allow_remote=False)
        except LocalDoiApiError as exc:
            errors.append(str(exc))
    try:
        from .ftqq import ftqq_settings, resolve_sendkey

        notification = ftqq_settings(config)
        resolve_sendkey(notification)
    except ConfigError as exc:
        errors.append(str(exc))
    return errors
