from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from dataclasses import replace
from pathlib import Path
from typing import Any
from urllib.parse import quote

from lib.account_context import (
    build_account_context,
    provider_has_duplicate_credentials,
)
from lib.browser_act_session import open_institutional_session
from lib.browser_auth import prepare_manual_profile
from lib.config import (
    SUPPORTED_PROVIDERS,
    ConfigError,
    config_warnings,
    get_accounts,
    get_settings,
    load_config,
    output_dir,
    select_account,
    state_dir,
    validate_config,
)
from lib.config_migration import migrate_config_file
from lib.doi_pipeline import (
    load_metadata,
    normalize_windows_path,
    parse_doi_values,
    run_retrieve,
)
from lib.human_verification import (
    ChallengeAssessment,
    handle_human_verification,
)
from lib.metadata import crossref_record
from lib.session_preflight import (
    apply_preflight_lease,
    resolve_preflight_target,
    run_session_preflight,
    save_preflight_result,
)
from providers import get_provider


def _json(value: Any) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2))


def _load_runtime(args: argparse.Namespace) -> tuple[dict[str, Any], Path, Any, Path]:
    config, config_path = load_config(args.config)
    account = build_account_context(select_account(config, args.account))
    root = state_dir(config, config_path)
    root.mkdir(parents=True, exist_ok=True)
    return config, config_path, account, root


def cmd_validate(args: argparse.Namespace) -> int:
    config, path = load_config(args.config)
    errors = validate_config(config, check_secrets=not args.no_secret_check)
    result = {
        "config": str(path),
        "valid": not errors,
        "errors": errors,
        "warnings": config_warnings(config),
    }
    _json(result)
    return 0 if not errors else 2


def cmd_list_accounts(args: argparse.Namespace) -> int:
    config, path = load_config(args.config)
    results = []
    for raw in get_accounts(config):
        account = build_account_context(raw)
        providers = raw.get("providers") or {}
        results.append(
            {
                "account_id": account.account_id,
                "institution": account.institution,
                "providers": sorted(account.provider_configs),
                "top_level_username_configured": bool(
                    raw.get("username") or raw.get("username_env")
                ),
                "top_level_password_configured": bool(
                    raw.get("password") or raw.get("password_env")
                ),
                "provider_duplicate_credentials": sorted(
                    name
                    for name, value in providers.items()
                    if isinstance(value, dict)
                    and provider_has_duplicate_credentials(value)
                ),
            }
        )
    _json({"config": str(path), "accounts": results})
    return 0


def cmd_migrate(args: argparse.Namespace) -> int:
    path = Path(args.config).resolve() if args.config else load_config(None)[1]
    migrated, backup, messages = migrate_config_file(path)
    config, _ = load_config(migrated)
    errors = validate_config(config, check_secrets=True)
    _json(
        {
            "config": str(migrated),
            "backup": str(backup),
            "messages": messages,
            "valid": not errors,
            "errors": errors,
        }
    )
    return 0 if not errors else 2


def cmd_diagnose(args: argparse.Namespace) -> int:
    config, config_path, account, root = _load_runtime(args)
    provider = get_provider(args.provider)
    if args.prepare_manual:
        result = prepare_manual_profile(
            account=account,
            provider=provider.name,
            state_dir=root,
            config_path=config_path,
        )
        _json(result.to_dict())
        return 0
    target = resolve_preflight_target(
        account,
        provider.name,
        target_host=str(args.preflight_host or ""),
        explicit_doi=str(args.preflight_doi or ""),
    )
    settings = get_settings(config)
    settle_seconds = (
        float(args.settle_seconds)
        if args.settle_seconds is not None
        else float(settings.get("preflight_settle_seconds", 4))
    )
    max_age_seconds = float(settings.get("preflight_max_age_seconds", 1200))
    result = run_session_preflight(
        account=account,
        provider=provider,
        doi=target.doi,
        state_dir=root,
        config_path=config_path,
        settle_seconds=settle_seconds,
        keep_browser=True,
        target_host=target.target_host,
    )
    apply_preflight_lease(
        result,
        target,
        trigger="manual_diagnose",
        max_age_seconds=max_age_seconds,
    )
    path = save_preflight_result(root, result)
    payload = result.to_dict()
    payload["result_path"] = str(path)
    _json(payload)
    if result.manual_action:
        print(f"ACTION REQUIRED: {result.manual_action}", file=sys.stderr)
    return 0 if result.passed else (4 if result.manual_action else 5)


def _resume_dois(root: Path) -> list[str]:
    values: list[str] = []
    for path in (
        sorted((root / "resume").glob("*.json")) if (root / "resume").is_dir() else []
    ):
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        doi = str(value.get("doi") or "") if isinstance(value, dict) else ""
        if doi and doi not in values:
            values.append(doi)
    return values


def cmd_retrieve(args: argparse.Namespace) -> int:
    config, config_path, account, root = _load_runtime(args)
    settings = get_settings(config)
    for name in (
        "max_attempts",
        "retry_base_seconds",
        "retry_max_seconds",
        "verification_wait_seconds",
        "verification_poll_seconds",
        "preflight_settle_seconds",
        "preflight_max_age_seconds",
    ):
        value = getattr(args, name, None)
        if value is not None:
            settings[name] = value
    config = dict(config)
    config["settings"] = settings
    if args.command == "resume" and not args.dois and not args.doi_file:
        dois = _resume_dois(root)
        if not dois:
            raise ConfigError("No saved DOI resume states were found.")
    else:
        dois = parse_doi_values(args.dois, args.doi_file)
    if args.output_dir:
        destination = normalize_windows_path(args.output_dir)
    else:
        configured_output = output_dir(config, config_path)
        destination = (
            configured_output
            if configured_output.name.lower() == account.account_id.lower()
            else configured_output / account.account_id
        )
    result = run_retrieve(
        dois=dois,
        account=account,
        config=config,
        config_path=config_path,
        state_root=root,
        destination=destination,
        include_si=bool(args.si),
        provider_override=args.provider,
        metadata=load_metadata(args.metadata_json),
        resume=args.command == "resume" or bool(args.resume),
        refresh=bool(args.refresh),
        keep_browser=bool(args.keep_browser),
        dry_run=bool(args.dry_run),
        unpaywall_email=str(args.unpaywall_email or ""),
        max_attempts=args.max_attempts,
    )
    _json(result)
    summary = result.get("summary") or {}
    return 0 if not summary.get("main_pdf_failed") or args.dry_run else 3


def cmd_search(args: argparse.Namespace) -> int:
    _load_runtime(args)
    url = (
        "https://api.crossref.org/works?query="
        f"{quote(args.query)}&rows={min(100, max(1, args.limit * 3))}"
    )
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "paper-scraper/2"})
        with urllib.request.urlopen(request, timeout=30) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (OSError, ValueError) as exc:
        raise ConfigError(
            f"Crossref search failed: {type(exc).__name__}: {exc}"
        ) from exc
    records: list[dict[str, Any]] = []
    for raw in (payload.get("message") or {}).get("items") or []:
        record = crossref_record({"message": raw})
        if not record.get("doi"):
            continue
        provider = get_provider(args.provider) if args.provider != "auto" else None
        if provider and not provider.matches(record["doi"], metadata=record):
            continue
        records.append(record)
        if len(records) >= args.limit:
            break
    _json({"query": args.query, "provider": args.provider, "records": records})
    return 0


def cmd_test_verification_notification(args: argparse.Namespace) -> int:
    """Exercise solve-captcha -> remote-assist -> FTQQ on a normal detail page.

    This command intentionally forces the handoff after ``solve-captcha``. The
    production pipeline calls the same coordinator only after the evidence-based
    challenge detector fires.
    """
    config, config_path, account, root = _load_runtime(args)
    if args.browser_id:
        providers = dict(account.provider_configs)
        selected = dict(providers.get(args.provider) or {})
        selected["browser_id"] = args.browser_id
        providers[args.provider] = selected
        account = replace(account, provider_configs=providers)
    session = open_institutional_session(
        account=account,
        provider=args.provider,
        state_dir=root,
        config_path=config_path,
    )
    try:
        session.goto(args.url)
        session.settle(float(args.settle_seconds))
        assessment = ChallengeAssessment(
            detected=False,
            score=0,
            reason="forced notification-flow test on a normal detail page",
            evidence=("test_mode:forced_handoff",),
        )
        result = handle_human_verification(
            session=session,
            config=config,
            state_dir=root,
            account_id=account.account_id,
            institution=account.institution,
            provider=args.provider,
            doi=str(args.doi or "TEST"),
            stage="forced_notification_test",
            assessment=assessment,
            force_remote_assist=True,
        )
        _json(
            {
                "test_mode": True,
                "production_detector_bypassed": True,
                "solve_captcha_attempted": result.solve_attempted,
                "solve_captcha_succeeded": result.solve_succeeded,
                "remote_assist_started": result.remote_assist_started,
                "assist_url": result.assist_url,
                "notification_sent": result.notification_sent,
                "notification_error": result.notification_error,
                "log": str(root / "logs" / "human-verification.jsonl"),
            }
        )
        return 0 if result.remote_assist_started and result.notification_sent else 6
    finally:
        # remote-assist locks this session. BrowserActSession.close is a no-op in
        # lockdown so the user's remote tab remains intact.
        session.close(keep_browser=True)


def _add_runtime(
    parser: argparse.ArgumentParser, *, account_required: bool = True
) -> None:
    parser.add_argument("--config")
    parser.add_argument("--account", required=account_required)


def _add_retrieve_arguments(parser: argparse.ArgumentParser) -> None:
    _add_runtime(parser)
    parser.add_argument("--dois", nargs="*")
    parser.add_argument("--doi-file")
    parser.add_argument("--metadata-json")
    parser.add_argument("--output-dir")
    parser.add_argument(
        "--provider", choices=("auto", *SUPPORTED_PROVIDERS), default="auto"
    )
    parser.add_argument("--si", action="store_true")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--keep-browser", action=argparse.BooleanOptionalAction, default=True
    )
    parser.add_argument("--max-attempts", type=int)
    parser.add_argument("--retry-base-seconds", type=float)
    parser.add_argument("--retry-max-seconds", type=float)
    parser.add_argument("--verification-wait-seconds", type=int)
    parser.add_argument("--verification-poll-seconds", type=int)
    parser.add_argument("--preflight-settle-seconds", type=float)
    parser.add_argument("--preflight-max-age-seconds", type=float)
    parser.add_argument("--unpaywall-email")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Lawful DOI retrieval using Python providers and BrowserAct for every browser operation."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    validate = sub.add_parser("validate-config")
    validate.add_argument("--config")
    validate.add_argument("--no-secret-check", action="store_true")
    validate.set_defaults(func=cmd_validate)

    listing = sub.add_parser("list-accounts")
    listing.add_argument("--config")
    listing.set_defaults(func=cmd_list_accounts)

    migrate = sub.add_parser("migrate-config")
    migrate.add_argument("--config")
    migrate.set_defaults(func=cmd_migrate)

    retrieve = sub.add_parser("retrieve")
    _add_retrieve_arguments(retrieve)
    retrieve.set_defaults(func=cmd_retrieve)

    resume = sub.add_parser("resume")
    _add_retrieve_arguments(resume)
    resume.set_defaults(func=cmd_retrieve)

    diagnose = sub.add_parser("diagnose")
    _add_runtime(diagnose)
    diagnose.add_argument("--provider", choices=SUPPORTED_PROVIDERS, required=True)
    diagnose.add_argument("--preflight-doi")
    diagnose.add_argument(
        "--preflight-host",
        help="Publisher host used to select providers.<name>.preflight_dois mapping.",
    )
    diagnose.add_argument("--prepare-manual", action="store_true")
    diagnose.add_argument("--settle-seconds", type=float)
    diagnose.set_defaults(func=cmd_diagnose)

    search = sub.add_parser("search")
    _add_runtime(search)
    search.add_argument("--query", required=True)
    search.add_argument(
        "--provider", choices=("auto", *SUPPORTED_PROVIDERS), default="auto"
    )
    search.add_argument("--limit", type=int, default=20)
    search.set_defaults(func=cmd_search)

    notify_test = sub.add_parser("test-verification-notification")
    _add_runtime(notify_test)
    notify_test.add_argument("--provider", choices=SUPPORTED_PROVIDERS, required=True)
    notify_test.add_argument("--url", required=True)
    notify_test.add_argument("--doi")
    notify_test.add_argument("--browser-id")
    notify_test.add_argument("--settle-seconds", type=float, default=2.0)
    notify_test.set_defaults(func=cmd_test_verification_notification)
    return parser


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")
    args = build_parser().parse_args(argv)
    try:
        return int(args.func(args))
    except ConfigError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print(
            "Interrupted; current manifest and resume state were preserved.",
            file=sys.stderr,
        )
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
