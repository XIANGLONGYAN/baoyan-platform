from __future__ import annotations

import copy
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any

from .config import SUPPORTED_PROVIDERS, ConfigError, get_accounts, get_settings

PROVIDER_DEFAULTS: dict[str, dict[str, Any]] = {
    "sciencedirect": {
        "entry_url": "https://www.sciencedirect.com",
        "preflight_doi": "10.1016/j.jfineco.2026.104335",
    },
    "springer": {"entry_url": "https://link.springer.com"},
    "ieee": {"entry_url": "https://ieeexplore.ieee.org"},
    "wiley": {"entry_url": "https://onlinelibrary.wiley.com"},
    "cnki": {"entry_url": "https://www.cnki.net"},
    "informs": {"entry_url": "https://pubsonline.informs.org"},
    "generic": {"entry_url": "https://doi.org"},
}
CREDENTIAL_FIELDS = ("username", "password", "username_env", "password_env")
DEPRECATED_KEY_PARTS = (
    ("fallback", "skill"),
    ("fallback", "route"),
    ("school", "json"),
    ("browser", "proxy"),
    ("proxy", "target"),
)
LEGACY_PROVIDER_FIELDS = {
    "automatic_wait_seconds",
    "direct_capture_timeout_seconds",
    "retry_capture_timeout_seconds",
    "preflight_access_check",
    "reuse_check_seconds",
    "profile_dir",
    "debug_port",
    "browser_executable",
    "attach_existing",
}


def _is_deprecated(key: str) -> bool:
    lowered = key.lower()
    return any(all(part in lowered for part in parts) for parts in DEPRECATED_KEY_PARTS)


def migrate_config_data(config: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    output: dict[str, Any] = {"version": 2}
    messages: list[str] = []
    source_settings = get_settings(config)
    migrated_settings: dict[str, Any] = {
        "default_account": source_settings.get("default_account", ""),
        "output_dir": source_settings.get("output_dir", "./downloads"),
        "max_attempts": int(source_settings.get("max_attempts", 3)),
        "retry_base_seconds": float(source_settings.get("retry_base_seconds", 3)),
        "retry_max_seconds": float(source_settings.get("retry_max_seconds", 30)),
        "verification_wait_seconds": int(
            source_settings.get("verification_wait_seconds", 600)
        ),
        "verification_poll_seconds": int(
            source_settings.get("verification_poll_seconds", 5)
        ),
        "min_request_delay_seconds": float(
            source_settings.get("min_request_delay_seconds", 3)
        ),
        "max_delay_seconds": float(source_settings.get("max_delay_seconds", 6)),
        "preflight_settle_seconds": float(
            source_settings.get("preflight_settle_seconds", 4)
        ),
        "preflight_max_age_seconds": int(
            source_settings.get("preflight_max_age_seconds", 1200)
        ),
        "page_action_min_interval_seconds": float(
            source_settings.get("page_action_min_interval_seconds", 1)
        ),
        "page_action_max_interval_seconds": float(
            source_settings.get("page_action_max_interval_seconds", 2)
        ),
        "post_verification_pause_seconds": float(
            source_settings.get("post_verification_pause_seconds", 3)
        ),
    }
    if source_settings.get("state_dir"):
        migrated_settings["state_dir"] = source_settings["state_dir"]
    output["settings"] = migrated_settings
    accounts: dict[str, Any] = {}
    for source in get_accounts(config):
        account_id = str(source.get("id") or "").strip()
        current: dict[str, Any] = {
            key: copy.deepcopy(value)
            for key, value in source.items()
            if key not in {"id", "providers", "browser"} and not _is_deprecated(key)
        }
        browser = source.get("browser") or {}
        current["browser"] = {
            key: copy.deepcopy(value)
            for key, value in (browser.items() if isinstance(browser, dict) else [])
            if key in {"browser_id"}
        }
        providers = source.get("providers") or {}
        providers = providers if isinstance(providers, dict) else {}

        # Promote one consistent legacy credential to the account table.
        for field in CREDENTIAL_FIELDS:
            legacy = [
                (name, value.get(field))
                for name, value in providers.items()
                if isinstance(value, dict) and value.get(field) not in (None, "")
            ]
            values = {str(value) for _, value in legacy}
            top = current.get(field)
            if top not in (None, ""):
                values.add(str(top))
            if len(values) > 1:
                raise ConfigError(
                    f"Account '{account_id}' has conflicting {field} definitions; "
                    "migration refuses to rotate or guess institutional identities."
                )
            if top in (None, "") and legacy:
                current[field] = legacy[0][1]
                messages.append(f"promoted {field} to account '{account_id}'")

        current_providers: dict[str, Any] = {}
        for provider_name in SUPPORTED_PROVIDERS:
            old = providers.get(provider_name) or {}
            old = old if isinstance(old, dict) else {}
            clean = {
                key: copy.deepcopy(value)
                for key, value in old.items()
                if key not in CREDENTIAL_FIELDS
                and key not in LEGACY_PROVIDER_FIELDS
                and not _is_deprecated(key)
            }
            for key, value in PROVIDER_DEFAULTS[provider_name].items():
                clean.setdefault(key, value)
            current_providers[provider_name] = clean
        current["providers"] = current_providers
        accounts[account_id] = current
    output["accounts"] = accounts

    old_browseract = config.get("browseract") or {}
    migrated_browseract = (
        copy.deepcopy(old_browseract) if isinstance(old_browseract, dict) else {}
    )
    migrated_browseract.setdefault("command_timeout_seconds", 120)
    migrated_browseract.setdefault(
        "public", {"browser_id": "REPLACE_WITH_CLEAN_PUBLIC_BROWSER_ID"}
    )
    output["browseract"] = migrated_browseract
    output["notifications"] = copy.deepcopy(config.get("notifications") or {})

    old_local = config.get("local_doi_api") or {}
    old_local = old_local if isinstance(old_local, dict) else {}
    output["local_doi_api"] = {
        "enabled": bool(
            old_local.get("enabled", source_settings.get("local_doi_api_enabled", True))
        ),
        "url": str(
            old_local.get("url")
            or source_settings.get("local_doi_api_url")
            or "http://127.0.0.1:8800/v1/downloads/dois"
        ),
        "timeout_seconds": int(
            old_local.get(
                "timeout_seconds",
                source_settings.get("local_doi_api_timeout_seconds", 180),
            )
        ),
        "verify_cache": bool(
            old_local.get(
                "verify_cache", source_settings.get("local_doi_api_verify_cache", True)
            )
        ),
        "force": bool(
            old_local.get("force", source_settings.get("local_doi_api_force", False))
        ),
    }
    return output, messages


def migrate_config_file(path: Path) -> tuple[Path, Path, list[str]]:
    try:
        import tomli_w
    except ImportError as exc:  # pragma: no cover - dependency diagnostic
        raise ConfigError("tomli-w is required for migrate-config") from exc
    from .config import load_config

    config, resolved = load_config(path)
    migrated, messages = migrate_config_data(config)
    stamp = datetime.now().astimezone().strftime("%Y%m%d-%H%M%S")
    backup = resolved.with_suffix(resolved.suffix + f".{stamp}.bak")
    shutil.copy2(resolved, backup)
    temporary = resolved.with_suffix(resolved.suffix + ".tmp")
    temporary.write_text(tomli_w.dumps(migrated), encoding="utf-8")
    temporary.replace(resolved)
    return resolved, backup, messages
