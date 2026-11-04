from __future__ import annotations

import argparse
import json
import sys

from lib.account_context import build_account_context
from lib.config import ConfigError, get_settings, load_config, select_account, state_dir
from lib.session_preflight import (
    apply_preflight_lease,
    resolve_preflight_target,
    run_session_preflight,
    save_preflight_result,
)
from providers import get_provider


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Institutional BrowserAct session preflight."
    )
    parser.add_argument("--config")
    parser.add_argument("--account", required=True)
    parser.add_argument("--provider", required=True)
    parser.add_argument("--doi")
    parser.add_argument("--host")
    parser.add_argument("--settle-seconds", type=float)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    config, config_path = load_config(args.config)
    account = build_account_context(select_account(config, args.account))
    provider = get_provider(args.provider)
    try:
        target = resolve_preflight_target(
            account,
            provider.name,
            target_host=str(args.host or ""),
            explicit_doi=str(args.doi or ""),
        )
    except ConfigError as exc:
        print(
            str(exc),
            file=sys.stderr,
        )
        return 2
    settings = get_settings(config)
    settle_seconds = (
        float(args.settle_seconds)
        if args.settle_seconds is not None
        else float(settings.get("preflight_settle_seconds", 4))
    )
    max_age_seconds = float(settings.get("preflight_max_age_seconds", 1200))
    root = state_dir(config, config_path)
    result = run_session_preflight(
        account=account,
        provider=provider,
        doi=target.doi,
        state_dir=root,
        config_path=config_path,
        settle_seconds=settle_seconds,
        keep_browser=True,
    )
    apply_preflight_lease(
        result,
        target,
        trigger="manual_diagnose",
        max_age_seconds=max_age_seconds,
    )
    path = save_preflight_result(root, result)
    output = result.to_dict()
    output["result_path"] = str(path)
    print(json.dumps(output, ensure_ascii=False, indent=2))
    if result.manual_action:
        print(f"\nACTION REQUIRED: {result.manual_action}", file=sys.stderr)
    if result.passed:
        return 0
    if result.status in {
        "preflight_human_verification_required",
        "preflight_login_required",
    }:
        return 4
    return 5


if __name__ == "__main__":
    raise SystemExit(main())
