from __future__ import annotations

# Retry callbacks are invoked synchronously before the enclosing DOI loop can advance.
# ruff: noqa: B023
import hashlib
import json
import os
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

from providers import detect_provider

from lib.account_context import AccountContext
from lib.browser_act_session import (
    BrowserActHumanVerificationPending,
    open_institutional_session,
    open_public_session,
)
from lib.config import (
    ConfigError,
    browseract_settings,
    delay_range,
    get_settings,
    local_doi_api_settings,
)
from lib.human_verification import (
    assess_human_verification,
    handle_human_verification,
)
from lib.local_doi_api import call_local_doi_api
from lib.manifest import (
    atomic_json,
    doi_manifest_path,
    load_json,
    safe_doi,
    summarize,
    utc_now,
    write_doi_manifest,
)
from lib.metadata import crossref_record, crossref_url, normalize_doi
from lib.public_version_resolver import resolve_public_version
from lib.request_pacing import ProviderPacer
from lib.resume_state import clear_resume_state, load_resume_state, save_resume_state
from lib.retry import RetryExhausted, redact_exception_message, run_with_retry
from lib.session_preflight import (
    PreflightGate,
    SessionPreflightResult,
    apply_preflight_lease,
    load_preflight_result,
    manual_preflight_action,
    manual_target_action,
    resolve_preflight_target,
    run_session_preflight,
    save_preflight_result,
)
from lib.verification import validate_pdf_file


class PipelineStageError(RuntimeError):
    def __init__(self, message: str, status: str = "failed_transient"):
        super().__init__(message)
        self.status = status


def parse_doi_values(
    values: list[str] | None, doi_file: str | None = None
) -> list[str]:
    candidates: list[str] = []
    for value in values or []:
        candidates.extend(
            str(value).replace("\r", "\n").replace(",", "\n").splitlines()
        )
    if doi_file:
        path = normalize_windows_path(doi_file)
        if not path.is_file():
            raise ConfigError(f"DOI file not found: {path}")
        candidates.extend(
            path.read_text(encoding="utf-8-sig").replace(",", "\n").splitlines()
        )
    result: list[str] = []
    for candidate in candidates:
        doi = normalize_doi(candidate)
        if doi and doi not in result:
            result.append(doi)
    if not result:
        raise ConfigError(
            "retrieve requires --dois or --doi-file with at least one DOI"
        )
    return result


def normalize_windows_path(value: str | os.PathLike[str]) -> Path:
    text = os.path.expandvars(os.path.expanduser(str(value)))
    if os.name == "nt" and text.startswith("/") and len(text) > 3 and text[2] == ":":
        text = text[1:]
    return Path(text).resolve()


def load_metadata(path_value: str | None) -> dict[str, dict[str, Any]]:
    if not path_value:
        return {}
    path = normalize_windows_path(path_value)
    if not path.is_file():
        raise ConfigError(f"Metadata JSON not found: {path}")
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, TypeError) as exc:
        raise ConfigError(f"Invalid metadata JSON: {path}") from exc
    records = value.get("records") if isinstance(value, dict) else value
    if not isinstance(records, list):
        raise ConfigError("Metadata JSON must be a list or an object with records[]")
    output: dict[str, dict[str, Any]] = {}
    for record in records:
        if isinstance(record, dict):
            doi = normalize_doi(record.get("doi") or record.get("DOI") or "")
            if doi:
                output[doi] = dict(record)
    return output


def _base_result(doi: str, account: AccountContext) -> dict[str, Any]:
    return {
        "doi": doi,
        "title": "",
        "authors": [],
        "year": "",
        "journal": "",
        "provider": "",
        "account_id": account.account_id,
        "institution": account.institution,
        "access_route": "",
        "version_type": "",
        "source_page": "",
        "pdf_url": "",
        "pdf_path": "",
        "si_path": "",
        "doi_verified": False,
        "bibliographic_match": False,
        "title_score": 0.0,
        "size_bytes": 0,
        "pages": 0,
        "sha256": "",
        "attempts": 0,
        "retry_records": [],
        "human_verification": {},
        "downloaded_at": "",
        "status": "failed_permanent",
        "failure_reason": "",
        "si": {},
    }


def _cache_result(
    *, doi: str, destination: Path, metadata: dict[str, Any]
) -> tuple[dict[str, Any] | None, str]:
    manifest = load_json(doi_manifest_path(destination, doi))
    if normalize_doi(manifest.get("doi") or "") != doi:
        return None, "cache manifest is missing or its DOI does not match"
    path_value = str(manifest.get("pdf_path") or "")
    path = (
        Path(path_value)
        if path_value
        else destination / "pdfs" / f"{safe_doi(doi)}.pdf"
    )
    if not path.is_absolute():
        path = destination / path
    if not path.is_file():
        return None, "cache manifest PDF is missing"
    verification = validate_pdf_file(path, doi, metadata)
    if not verification.valid:
        return None, verification.message
    return {
        **manifest,
        "status": "verified_cached",
        "pdf_path": str(path.resolve()),
        "pages": verification.pages,
        "size_bytes": verification.size_bytes,
        "sha256": verification.sha256,
        "doi_verified": verification.doi_verified,
        "bibliographic_match": verification.bibliographic_match,
        "title_score": verification.title_score,
    }, ""


def _metadata_for(
    session: Any, doi: str, supplied: dict[str, dict[str, Any]]
) -> dict[str, Any]:
    current = dict(supplied.get(doi) or {})
    if not current:
        current = crossref_record(session.request_json(crossref_url(doi)))
    current["doi"] = doi
    return current


def _apply_provider_result(item: dict[str, Any], result: Any) -> None:
    values = result.to_dict()
    if not values.get("account_id"):
        values.pop("account_id", None)
    if not values.get("institution"):
        values.pop("institution", None)
    item.update(values)
    item["attempts"] = int(item.get("attempts") or 0) + 1
    if values.get("pdf_path"):
        item["downloaded_at"] = utc_now()


def _inherit_preflight_access_evidence(result: Any, preflight: Any) -> None:
    """Promote a profile download when the matching session gate proved access.

    Some publishers move a target onto a journal subdomain that does not expose
    the same institution marker as the configured baseline. The public route
    has already failed at this point, and the target is acquired from the same
    account, Provider BrowserAct identity, and unexpired institutional preflight lease.
    """
    if (
        not getattr(result, "pdf_path", "")
        or getattr(result, "institutional_access_verified", False)
        or not getattr(preflight, "passed", False)
        or not getattr(preflight, "institutional_access_verified", False)
    ):
        return
    result.status = "institutional_download"
    result.access_route = "institutional_browseract"
    result.institutional_access_verified = True
    result.access_evidence = (
        "same account/provider BrowserAct session passed the unexpired institutional "
        "baseline preflight before target retrieval"
    )


def _call_with_retry(
    operation: Callable[[int], Any],
    *,
    doi: str,
    provider: str,
    stage: str,
    account: AccountContext,
    settings: dict[str, Any],
) -> tuple[Any | None, list[dict[str, Any]], str]:
    try:
        value, records = run_with_retry(
            operation,
            doi=doi,
            provider=provider,
            stage=stage,
            account_id=account.account_id,
            max_attempts=int(settings["max_attempts"]),
            base_seconds=float(settings["retry_base_seconds"]),
            max_seconds=float(settings["retry_max_seconds"]),
            classify=lambda exc: (
                exc.status
                if isinstance(
                    exc, (PipelineStageError, BrowserActHumanVerificationPending)
                )
                else "failed_transient"
            ),
        )
        return value, [record.to_dict() for record in records], ""
    except RetryExhausted as exc:
        if isinstance(exc.__cause__, BrowserActHumanVerificationPending):
            return (
                exc.__cause__,
                [record.to_dict() for record in exc.records],
                "",
            )
        return None, [record.to_dict() for record in exc.records], str(exc)


def _promote_local_api(
    run: dict[str, Any], *, doi: str, destination: Path, metadata: dict[str, Any]
) -> dict[str, Any]:
    response = run.get("response") or {}
    matches = [
        value
        for value in response.get("results") or []
        if isinstance(value, dict)
        and normalize_doi(value.get("doi") or value.get("input_value") or "") == doi
    ]
    if not matches:
        return {
            "status": "failed_permanent",
            "failure_reason": "local API did not return target DOI",
        }
    record = next((value for value in matches if value.get("success")), matches[0])
    if not record.get("success"):
        return {
            "status": "failed_permanent",
            "failure_reason": str(
                record.get("error") or record.get("status") or "local API failed"
            ),
        }
    access = str(record.get("authorized_access") or "").lower()
    license_value = str(record.get("license") or "").lower()
    authorized = (
        access
        in {
            "institutional",
            "institutional_access",
            "licensed",
            "open_access",
            "public_domain",
            "subscription",
            "user_authorized",
        }
        or license_value in {"open_access", "public_domain"}
        or license_value.startswith("cc-")
    )
    if not authorized:
        return {
            "status": "failed_permanent",
            "failure_reason": "local API authorization evidence missing",
        }
    candidate_values = [
        record.get(name)
        for name in ("local_path", "pdf_path", "file_path", "path")
        if record.get(name)
    ]
    failures: list[str] = []
    for value in candidate_values:
        candidate = Path(str(value))
        if not candidate.is_absolute() or not candidate.is_file():
            failures.append("local API path is absent or not absolute")
            continue
        payload = candidate.read_bytes()
        if record.get("file_size") not in (None, "") and len(payload) != int(
            record["file_size"]
        ):
            failures.append("local API file size mismatch")
            continue
        expected_hash = str(record.get("sha256") or "").lower()
        if expected_hash and hashlib.sha256(payload).hexdigest() != expected_hash:
            failures.append("local API SHA-256 mismatch")
            continue
        from lib.verification import validate_pdf_bytes

        verification = validate_pdf_bytes(payload, doi, metadata)
        if not verification.valid:
            failures.append(verification.message)
            continue
        target = destination / "pdfs" / f"{safe_doi(doi)}.pdf"
        target.parent.mkdir(parents=True, exist_ok=True)
        if candidate.resolve() != target.resolve():
            shutil.copy2(candidate, target)
        return {
            "status": "local_api_download",
            "access_route": "local_doi_api",
            "version_type": "publisher_version",
            "source_page": f"https://doi.org/{doi}",
            "pdf_path": str(target),
            "pages": verification.pages,
            "size_bytes": verification.size_bytes,
            "sha256": verification.sha256,
            "doi_verified": verification.doi_verified,
            "bibliographic_match": verification.bibliographic_match,
            "title_score": verification.title_score,
            "downloaded_at": utc_now(),
        }
    return {
        "status": "pdf_verification_failed",
        "failure_reason": "; ".join(failures)[:1200],
    }


def _save(item: dict[str, Any], destination: Path) -> None:
    write_doi_manifest(destination, item)


def _save_human_resume(
    item: dict[str, Any], *, state_root: Path, preflight: Any
) -> None:
    path = save_resume_state(
        state_root,
        doi=item["doi"],
        provider=item["provider"],
        account_id=item["account_id"],
        institution=item["institution"],
        current_url=preflight.source_page,
        stage="provider_session_preflight",
        browser_id=preflight.browser_id,
        browseract_session=preflight.browseract_session,
    )
    item["resume_state"] = path


def _apply_pending_handoff(
    item: dict[str, Any],
    *,
    state_root: Path,
    pending: BrowserActHumanVerificationPending,
) -> None:
    session = pending.session
    item["status"] = "waiting_for_human_verification"
    item["failure_reason"] = str(pending)
    item["human_verification"] = pending.result.to_dict(redact_assist_url=True)
    path = save_resume_state(
        state_root,
        doi=item["doi"],
        provider=item["provider"],
        account_id=item["account_id"],
        institution=item["institution"],
        current_url=pending.current_url,
        stage=pending.stage,
        browser_id=session.browser_id,
        browseract_session=session.runner.session_name,
    )
    item["resume_state"] = path


def _run_final_fallbacks(
    item: dict[str, Any],
    *,
    doi: str,
    provider: Any,
    account: AccountContext,
    config: dict[str, Any],
    config_path: Path,
    state_root: Path,
    destination: Path,
    metadata: dict[str, Any],
    settings: dict[str, Any],
    unpaywall_email: str,
) -> BrowserActHumanVerificationPending | None:
    """Run the non-publisher fallbacks in their fixed order."""

    local_api = local_doi_api_settings(config)
    if bool(local_api.get("enabled")):

        def local_operation(_: int) -> dict[str, Any]:
            return call_local_doi_api(
                [doi],
                endpoint_url=str(local_api["url"]),
                force=bool(local_api.get("force", False)),
                verify_cache=bool(local_api.get("verify_cache", True)),
                timeout_seconds=int(local_api.get("timeout_seconds", 180)),
                allow_remote=False,
                audit_dir=state_root / "local_doi_api" / safe_doi(doi),
            )

        local_run, retry_records, local_error = _call_with_retry(
            local_operation,
            doi=doi,
            provider=provider.name,
            stage="local_doi_api",
            account=account,
            settings=settings,
        )
        item["retry_records"].extend(retry_records)
        if local_run is not None:
            promoted = _promote_local_api(
                local_run,
                doi=doi,
                destination=destination,
                metadata=metadata,
            )
            if promoted.get("pdf_path"):
                item.update(promoted)
                clear_resume_state(state_root, doi)
                return None
            item["local_api_failure"] = promoted.get("failure_reason")
        elif local_error:
            item["local_api_failure"] = redact_exception_message(local_error)

    try:
        public_alt = open_public_session(
            config_path=config_path,
            state_dir=state_root,
            account=account,
            doi=doi,
            provider=provider.name,
            stage="public_version_browser_open",
        )
    except BrowserActHumanVerificationPending as exc:
        return exc
    pending: BrowserActHumanVerificationPending | None = None
    try:
        public_alt.set_task_context(
            doi=doi,
            stage="public_version_fallback",
            provider=provider.name,
        )
        try:
            alternative = resolve_public_version(
                public_alt,
                doi=doi,
                metadata=metadata,
                destination=destination,
                unpaywall_email=unpaywall_email,
            )
        except BrowserActHumanVerificationPending as exc:
            pending = exc
            return pending
    finally:
        public_alt.close()
    if alternative.pdf_path:
        item.update(alternative.to_dict())
        item["access_route"] = "public_version_browseract"
        item["downloaded_at"] = utc_now()
        clear_resume_state(state_root, doi)
    elif item.get("status") not in {
        "waiting_for_human_verification",
        "library_no_permission",
        "login_failed",
        "rate_limited",
    }:
        item["status"] = "public_version_not_found"
        item["failure_reason"] = (
            alternative.failure_reason
            or item.get("failure_reason")
            or "no verified version found"
        )
    return None


def run_retrieve(
    *,
    dois: list[str],
    account: AccountContext,
    config: dict[str, Any],
    config_path: Path,
    state_root: Path,
    destination: Path,
    include_si: bool,
    provider_override: str = "auto",
    metadata: dict[str, dict[str, Any]] | None = None,
    resume: bool = False,
    refresh: bool = False,
    keep_browser: bool = True,
    dry_run: bool = False,
    unpaywall_email: str = "",
    max_attempts: int | None = None,
) -> dict[str, Any]:
    destination = destination.resolve()
    destination.mkdir(parents=True, exist_ok=True)
    settings = get_settings(config)
    browseract = browseract_settings(config)
    if max_attempts is not None:
        settings["max_attempts"] = int(max_attempts)
    local_api = local_doi_api_settings(config)
    supplied = metadata or {}
    output: dict[str, Any] = {
        "request": {
            "dois": dois,
            "include_si": include_si,
            "provider": provider_override,
            "account_id": account.account_id,
            "institution": account.institution,
            "resume": resume,
            "dry_run": dry_run,
        },
        "results": [],
        "started_at": utc_now(),
    }
    preflight_max_age = float(settings.get("preflight_max_age_seconds", 1200))
    minimum_delay, maximum_delay = delay_range(config)
    provider_pacer = ProviderPacer(minimum_delay, maximum_delay)
    preflight_gate = PreflightGate(preflight_max_age)
    blocked_preflight_scopes: dict[str, dict[str, str]] = {}
    stopped_providers: dict[str, str] = {}

    for doi in dois:
        item = _base_result(doi, account)
        cached_main = False
        provisional_provider = detect_provider(
            doi, metadata=supplied.get(doi) or {}, override=provider_override
        )
        item["provider"] = provisional_provider.name
        # Metadata discovery runs in the same clean public context used for the
        # DOI access check; it never inherits the institutional profile.
        try:
            public = (
                open_public_session(
                    config_path=config_path,
                    state_dir=state_root,
                    account=account,
                    doi=doi,
                    provider=provisional_provider.name,
                    stage="public_doi_browser_open",
                )
                if not dry_run
                else None
            )
        except BrowserActHumanVerificationPending as pending:
            item["provider"] = detect_provider(
                doi, metadata=supplied.get(doi) or {}, override=provider_override
            ).name
            _apply_pending_handoff(item, state_root=state_root, pending=pending)
            _save(item, destination)
            output["results"].append(item)
            continue
        try:
            current_metadata = supplied.get(doi) or {}
            if public is not None:
                public.set_task_context(doi=doi, stage="public_doi_access")
                current_metadata = _metadata_for(public, doi, supplied)
            item.update(
                {
                    key: current_metadata.get(key, item.get(key))
                    for key in ("title", "authors", "year", "journal")
                }
            )
            initial_provider = detect_provider(
                doi,
                metadata=current_metadata,
                override=provider_override,
            )
            item["provider"] = initial_provider.name
            item["source_page"] = f"https://doi.org/{doi}"
            if public is not None:
                public.set_task_context(
                    doi=doi,
                    stage="public_doi_access",
                    provider=initial_provider.name,
                )

            if dry_run:
                provider_config = account.provider_config(initial_provider.name)
                try:
                    dry_preflight = resolve_preflight_target(
                        account,
                        initial_provider.name,
                        target_url=str(current_metadata.get("URL") or ""),
                        target_doi=doi,
                    ).to_dict()
                    dry_preflight["configured"] = True
                except ConfigError as exc:
                    dry_preflight = {
                        "configured": False,
                        "reason": str(exc),
                    }
                item.update(
                    {
                        "status": "dry_run",
                        "access_route": "public_browseract -> institutional_browseract -> local_doi_api -> public_version",
                        "browser_id": str(
                            provider_config.get("browser_id")
                            or account.browser.get("browser_id")
                            or ""
                        ),
                        "public_browser_id": str(
                            (browseract.get("public") or {}).get("browser_id") or ""
                        ),
                        "local_doi_api_enabled": bool(local_api.get("enabled")),
                        "include_si": include_si,
                        "session_preflight": {
                            **dry_preflight,
                            "renew_on_provider_switch": False,
                            "max_age_seconds": preflight_max_age,
                            "settle_seconds": float(
                                settings.get("preflight_settle_seconds", 4)
                            ),
                        },
                    }
                )
                output["results"].append(item)
                continue

            cached, cache_reason = _cache_result(
                doi=doi, destination=destination, metadata=current_metadata
            )
            if cached and not refresh:
                cached_main = True
                item.update(cached)
                item["account_id"] = account.account_id
                item["institution"] = account.institution
                if (
                    not include_si
                    or str((item.get("si") or {}).get("status")) == "si_complete"
                ):
                    output["results"].append(item)
                    _save(item, destination)
                    continue
            elif cache_reason:
                item["retry_records"].append(
                    {
                        "doi": doi,
                        "provider": initial_provider.name,
                        "stage": "cache_validation",
                        "attempt": 1,
                        "exception_type": "CacheValidation",
                        "exception_message": cache_reason,
                        "elapsed_seconds": 0,
                        "backoff_seconds": 0,
                        "account_id": account.account_id,
                        "final_status": "cache_invalid",
                    }
                )

            # Clean public DOI navigation and publisher PDF retrieval.
            public_result = None

            def public_operation(_: int) -> tuple[Any, Any]:
                provider_pacer.wait(initial_provider.name)
                initial_provider.open_article(public, doi, current_metadata)
                resolved = detect_provider(
                    doi,
                    url=public.page.url,
                    metadata=current_metadata,
                    override=provider_override,
                )
                if cached_main:
                    from providers.base import ProviderResult

                    result = ProviderResult(
                        doi=doi,
                        provider=resolved.name,
                        status="verified_cached",
                        account_id=account.account_id,
                        institution=account.institution,
                        access_route=str(item.get("access_route") or "verified_cache"),
                        version_type=str(
                            item.get("version_type") or "publisher_version"
                        ),
                        source_page=public.page.url,
                        pdf_path=str(item["pdf_path"]),
                        pages=int(item.get("pages") or 0),
                        size_bytes=int(item.get("size_bytes") or 0),
                        sha256=str(item.get("sha256") or ""),
                        doi_verified=bool(item.get("doi_verified")),
                        bibliographic_match=bool(item.get("bibliographic_match")),
                        title_score=float(item.get("title_score") or 0),
                    )
                    result.si = resolved.download_si(
                        public,
                        doi=doi,
                        account=None,
                        destination=destination,
                        main_pdf=result.pdf_path,
                        institutional=False,
                    )
                else:
                    result = resolved.download_pdf(
                        public,
                        doi=doi,
                        metadata=current_metadata,
                        destination=destination,
                        access_route="public_browseract",
                    )
                if result.status == "waiting_for_human_verification":
                    assessment = assess_human_verification(
                        public.snapshot(), expected_pdf=True
                    )
                    handoff = handle_human_verification(
                        session=public,
                        config=config,
                        state_dir=state_root,
                        account_id=account.account_id,
                        institution=account.institution,
                        provider=resolved.name,
                        doi=doi,
                        stage="public_browseract",
                        assessment=assessment,
                    )
                    if (
                        handoff.solve_succeeded
                        and not handoff.remote_assist_started
                        and not cached_main
                    ):
                        resolved.open_article(public, doi, current_metadata)
                        result = resolved.download_pdf(
                            public,
                            doi=doi,
                            metadata=current_metadata,
                            destination=destination,
                            access_route="public_browseract",
                        )
                    result.human_verification = handoff.to_dict()
                if result.status == "rate_limited":
                    raise PipelineStageError(
                        result.failure_reason or "publisher rate limit", "rate_limited"
                    )
                return resolved, result

            public_value, retry_records, public_error = _call_with_retry(
                public_operation,
                doi=doi,
                provider=initial_provider.name,
                stage="public_browseract",
                account=account,
                settings=settings,
            )
            provider_pacer.mark_completed(initial_provider.name)
            item["retry_records"].extend(retry_records)
            if isinstance(public_value, BrowserActHumanVerificationPending):
                _apply_pending_handoff(
                    item, state_root=state_root, pending=public_value
                )
                _save(item, destination)
                output["results"].append(item)
                continue
            if public_value is not None:
                resolved_provider, public_result = public_value
                item["provider"] = resolved_provider.name
                if public_result and public_result.source_page:
                    item["publisher_landing_page"] = public_result.source_page
            elif public_error:
                item["failure_reason"] = redact_exception_message(public_error)
            if public_result and public_result.pdf_path and not cached_main:
                _apply_provider_result(item, public_result)
                if include_si:
                    item["si"] = resolved_provider.download_si(
                        public,
                        doi=doi,
                        account=None,
                        destination=destination,
                        main_pdf=item["pdf_path"],
                        institutional=False,
                    )
                    item["si_path"] = str(destination / "si" / safe_doi(doi))
                clear_resume_state(state_root, doi)
                _save(item, destination)
                output["results"].append(item)
                continue
            if public_result and cached_main and public_result.si:
                item["si"] = public_result.si
                item["si_path"] = str(destination / "si" / safe_doi(doi))
                if public_result.si.get("status") in {"si_complete", "si_partial"}:
                    item["status"] = "verified_cached"
                    _save(item, destination)
                    output["results"].append(item)
                    continue
        finally:
            if public is not None:
                public.close()

        provider = detect_provider(
            doi,
            url=item.get("source_page") or "",
            metadata=current_metadata,
            override=item["provider"],
        )
        if provider.name in stopped_providers:
            item["status"] = "rate_limited"
            item["failure_reason"] = stopped_providers[provider.name]
            _save(item, destination)
            output["results"].append(item)
            continue

        target_url = str(
            item.get("publisher_landing_page") or item.get("source_page") or ""
        )
        try:
            preflight_target = resolve_preflight_target(
                account,
                provider.name,
                target_url=target_url,
                target_doi=doi,
            )
        except ConfigError as exc:
            item["status"] = "preflight_not_configured"
            item["failure_reason"] = str(exc)
            item["human_verification"] = {
                "status": "preflight_not_configured",
                "manual_action": (
                    f"Configure one known-downloadable baseline DOI for {provider.name}, "
                    "then rerun retrieval. The target paper is not used as a baseline."
                ),
            }
            _save(item, destination)
            output["results"].append(item)
            continue

        scope = preflight_target.scope
        item["preflight_target"] = preflight_target.to_dict()
        if scope in blocked_preflight_scopes:
            blocked = blocked_preflight_scopes[scope]
            reason = blocked["reason"]
            item["status"] = "verified_cached" if cached_main else blocked["status"]
            item["failure_reason"] = "" if cached_main else reason
            if cached_main:
                item["si"] = {
                    "status": blocked["status"],
                    "failure_reason": reason,
                    "requested": True,
                }
            if blocked["status"] == "waiting_for_human_verification":
                item["human_verification"] = {
                    "status": "preflight_human_verification_required",
                    "manual_action": blocked.get("manual_action")
                    or manual_preflight_action(preflight_target.doi, provider.name),
                    "scope": scope,
                }
            else:
                pending = _run_final_fallbacks(
                    item,
                    doi=doi,
                    provider=provider,
                    account=account,
                    config=config,
                    config_path=config_path,
                    state_root=state_root,
                    destination=destination,
                    metadata=current_metadata,
                    settings=settings,
                    unpaywall_email=unpaywall_email,
                )
                if pending is not None:
                    _apply_pending_handoff(item, state_root=state_root, pending=pending)
            _save(item, destination)
            output["results"].append(item)
            continue

        # Each Provider/domain keeps its own lease. Switching away and back does
        # not repeat a valid institution check; expiry or an access anomaly does.
        if preflight_gate.current(scope) is None:
            saved_preflight = load_preflight_result(
                state_root,
                account=account,
                target=preflight_target,
            )
            if saved_preflight is not None:
                preflight_gate.restore(scope, saved_preflight)
        preflight_trigger = preflight_gate.requirement(scope)
        if preflight_trigger:
            last_preflight: SessionPreflightResult | None = None

            def preflight_operation(_: int) -> SessionPreflightResult:
                nonlocal last_preflight
                provider_pacer.wait(provider.name)
                last_preflight = run_session_preflight(
                    account=account,
                    provider=provider,
                    doi=preflight_target.doi,
                    state_dir=state_root,
                    config_path=config_path,
                    settle_seconds=float(settings.get("preflight_settle_seconds", 4)),
                    keep_browser=True,
                    target_host=preflight_target.target_host,
                )
                if last_preflight.status == "failed_transient":
                    raise PipelineStageError(
                        last_preflight.reason or "transient baseline preflight failure",
                        "failed_transient",
                    )
                return last_preflight

            preflight_value, preflight_retries, preflight_error = _call_with_retry(
                preflight_operation,
                doi=preflight_target.doi,
                provider=provider.name,
                stage="session_preflight",
                account=account,
                settings=settings,
            )
            provider_pacer.mark_completed(provider.name)
            item["retry_records"].extend(preflight_retries)
            if isinstance(preflight_value, BrowserActHumanVerificationPending):
                pending = preflight_value
                preflight = SessionPreflightResult(
                    doi=preflight_target.doi,
                    provider=provider.name,
                    account_id=account.account_id,
                    institution=account.institution,
                    status="preflight_human_verification_required",
                    reason=str(pending),
                    source_page=pending.current_url,
                    scope=scope,
                    browser_id=pending.session.browser_id,
                    browseract_session=pending.session.runner.session_name,
                    human_verification=pending.result.to_dict(redact_assist_url=True),
                )
            else:
                preflight = preflight_value or last_preflight
            if preflight is None:
                preflight = SessionPreflightResult(
                    doi=preflight_target.doi,
                    provider=provider.name,
                    account_id=account.account_id,
                    institution=account.institution,
                    status="failed_transient",
                    reason=preflight_error or "baseline preflight failed",
                )
            apply_preflight_lease(
                preflight,
                preflight_target,
                trigger=preflight_trigger,
                max_age_seconds=preflight_max_age,
            )
            save_preflight_result(state_root, preflight)
            preflight_gate.record(scope, preflight)
        else:
            preflight = preflight_gate.current(scope)
            if preflight is None:  # defensive; requirement() normally prevents this
                raise RuntimeError(f"preflight lease missing for {scope}")
        item["session_preflight"] = {
            **preflight.to_dict(),
            "gate_decision": preflight_trigger or "lease_reused",
            "max_age_seconds": preflight_max_age,
        }
        if not preflight.passed:
            preflight_status = preflight.status
            if preflight.status == "preflight_human_verification_required":
                preflight_status = "waiting_for_human_verification"
            elif preflight.status == "preflight_login_required":
                preflight_status = "login_failed"
            if preflight_status == "preflight_failed":
                preflight_status = "failed_permanent"
            blocked_preflight_scopes[scope] = {
                "status": preflight_status,
                "reason": preflight.reason,
                "manual_action": preflight.manual_action,
            }
            item["status"] = "verified_cached" if cached_main else preflight_status
            item["failure_reason"] = "" if cached_main else preflight.reason
            if cached_main:
                item["si"] = {
                    "status": preflight_status,
                    "failure_reason": preflight.reason,
                    "requested": True,
                }
            item["human_verification"] = {
                "status": preflight.status,
                "manual_action": preflight.manual_action,
                "browser_id": preflight.browser_id,
                "browseract_session": preflight.browseract_session,
                "scope": scope,
                "baseline_doi": preflight_target.doi,
            }
            if preflight_status == "waiting_for_human_verification":
                _save_human_resume(item, state_root=state_root, preflight=preflight)
            if item["status"] == "rate_limited":
                stopped_providers[provider.name] = preflight.reason
            if preflight_status != "waiting_for_human_verification":
                pending = _run_final_fallbacks(
                    item,
                    doi=doi,
                    provider=provider,
                    account=account,
                    config=config,
                    config_path=config_path,
                    state_root=state_root,
                    destination=destination,
                    metadata=current_metadata,
                    settings=settings,
                    unpaywall_email=unpaywall_email,
                )
                if pending is not None:
                    _apply_pending_handoff(item, state_root=state_root, pending=pending)
            _save(item, destination)
            output["results"].append(item)
            continue

        def institutional_operation(_: int) -> Any:
            provider_pacer.wait(provider.name)
            session = open_institutional_session(
                account=account,
                provider=provider.name,
                state_dir=state_root,
                config_path=config_path,
                resume=load_resume_state(state_root, doi) if resume else None,
                doi=doi,
                stage="institutional_target_browser_open",
            )
            session.set_task_context(doi=doi, stage="institutional_doi_access")
            try:
                article_page = session.context.new_page()
                session.page = article_page
                provider.open_article(session, doi, current_metadata)
                access_status, access_reason = provider.detect_access_state(session)
                if access_status != "ready":
                    from providers.base import ProviderResult

                    result = ProviderResult(
                        doi,
                        provider.name,
                        access_status,
                        account_id=account.account_id,
                        institution=account.institution,
                        access_route="institutional_browseract",
                        source_page=session.page.url,
                        failure_reason=access_reason,
                    )
                elif cached_main:
                    from providers.base import ProviderResult

                    result = ProviderResult(
                        doi=doi,
                        provider=provider.name,
                        status="verified_cached",
                        account_id=account.account_id,
                        institution=account.institution,
                        access_route=str(item.get("access_route") or "verified_cache"),
                        version_type=str(
                            item.get("version_type") or "publisher_version"
                        ),
                        source_page=session.page.url,
                        pdf_path=str(item["pdf_path"]),
                        pages=int(item.get("pages") or 0),
                        size_bytes=int(item.get("size_bytes") or 0),
                        sha256=str(item.get("sha256") or ""),
                        doi_verified=bool(item.get("doi_verified")),
                        bibliographic_match=bool(item.get("bibliographic_match")),
                        title_score=float(item.get("title_score") or 0),
                    )
                    result.si = provider.download_si(
                        session,
                        doi=doi,
                        account=account,
                        destination=destination,
                        main_pdf=result.pdf_path,
                        institutional=True,
                    )
                else:
                    result = provider.download_pdf(
                        session,
                        doi=doi,
                        metadata=current_metadata,
                        destination=destination,
                        access_route="institutional_browseract",
                        account=account,
                    )
                    if result.pdf_path and include_si:
                        session.page = article_page
                        result.si = provider.download_si(
                            session,
                            doi=doi,
                            account=account,
                            destination=destination,
                            main_pdf=result.pdf_path,
                            institutional=True,
                        )
                if result.status == "waiting_for_human_verification":
                    assessment = assess_human_verification(
                        session.snapshot(), expected_pdf=True
                    )
                    if assessment.detected:
                        handoff = handle_human_verification(
                            session=session,
                            config=config,
                            state_dir=state_root,
                            account_id=account.account_id,
                            institution=account.institution,
                            provider=provider.name,
                            doi=doi,
                            stage="institutional_browseract",
                            assessment=assessment,
                        )
                        if (
                            handoff.solve_succeeded
                            and not handoff.remote_assist_started
                        ):
                            provider.open_article(session, doi, current_metadata)
                            article_page = session.page
                            result = provider.download_pdf(
                                session,
                                doi=doi,
                                metadata=current_metadata,
                                destination=destination,
                                access_route="institutional_browseract",
                                account=account,
                            )
                            if result.pdf_path and include_si:
                                session.page = article_page
                                result.si = provider.download_si(
                                    session,
                                    doi=doi,
                                    account=account,
                                    destination=destination,
                                    main_pdf=result.pdf_path,
                                    institutional=True,
                                )
                        result.human_verification = handoff.to_dict()
                if result.status == "rate_limited":
                    raise PipelineStageError(
                        result.failure_reason or "publisher rate limit", "rate_limited"
                    )
                return result
            finally:
                session.close(keep_browser=keep_browser)

        institutional, retry_records, institutional_error = _call_with_retry(
            institutional_operation,
            doi=doi,
            provider=provider.name,
            stage="institutional_browseract",
            account=account,
            settings=settings,
        )
        provider_pacer.mark_completed(provider.name)
        item["retry_records"].extend(retry_records)
        if isinstance(institutional, BrowserActHumanVerificationPending):
            _apply_pending_handoff(item, state_root=state_root, pending=institutional)
            _save(item, destination)
            output["results"].append(item)
            continue
        if (
            institutional is not None
            and not institutional.pdf_path
            and institutional.status
            in {
                "login_required",
                "login_failed",
                "library_no_permission",
                "pdf_verification_failed",
            }
        ):
            # A stale SSO session can look like no entitlement or a missing PDF.
            # Invalidate exactly this Provider scope, prove institution access
            # once more on its baseline, then retry the target once. No account
            # switching or repeated login loop is permitted.
            preflight_gate.invalidate(scope)
            renewal_result: SessionPreflightResult | None = None

            def renewal_operation(_: int) -> SessionPreflightResult:
                nonlocal renewal_result
                provider_pacer.wait(provider.name)
                renewal_result = run_session_preflight(
                    account=account,
                    provider=provider,
                    doi=preflight_target.doi,
                    state_dir=state_root,
                    config_path=config_path,
                    settle_seconds=float(settings.get("preflight_settle_seconds", 4)),
                    keep_browser=True,
                    target_host=preflight_target.target_host,
                )
                if renewal_result.status == "failed_transient":
                    raise PipelineStageError(
                        renewal_result.reason
                        or "transient login lease renewal failure",
                        "failed_transient",
                    )
                return renewal_result

            renewed, renewal_retries, renewal_error = _call_with_retry(
                renewal_operation,
                doi=preflight_target.doi,
                provider=provider.name,
                stage="session_preflight_access_anomaly",
                account=account,
                settings=settings,
            )
            provider_pacer.mark_completed(provider.name)
            item["retry_records"].extend(renewal_retries)
            if isinstance(renewed, BrowserActHumanVerificationPending):
                _apply_pending_handoff(item, state_root=state_root, pending=renewed)
                _save(item, destination)
                output["results"].append(item)
                continue
            renewed_preflight = renewed or renewal_result
            if renewed_preflight is not None:
                apply_preflight_lease(
                    renewed_preflight,
                    preflight_target,
                    trigger="target_access_anomaly",
                    max_age_seconds=preflight_max_age,
                )
                save_preflight_result(state_root, renewed_preflight)
                preflight_gate.record(scope, renewed_preflight)
                item["session_preflight_renewal"] = renewed_preflight.to_dict()
            elif renewal_error:
                item["session_preflight_renewal"] = {
                    "status": "failed_transient",
                    "reason": redact_exception_message(renewal_error),
                }
            if renewed_preflight is not None and renewed_preflight.passed:
                preflight = renewed_preflight
                institutional, renewed_retries, renewed_error = _call_with_retry(
                    institutional_operation,
                    doi=doi,
                    provider=provider.name,
                    stage="institutional_browseract_after_login_renewal",
                    account=account,
                    settings=settings,
                )
                provider_pacer.mark_completed(provider.name)
                item["retry_records"].extend(renewed_retries)
                if isinstance(institutional, BrowserActHumanVerificationPending):
                    _apply_pending_handoff(
                        item, state_root=state_root, pending=institutional
                    )
                    _save(item, destination)
                    output["results"].append(item)
                    continue
                if institutional is None and renewed_error:
                    institutional_error = renewed_error
        if institutional is None and institutional_error:
            item["failure_reason"] = redact_exception_message(institutional_error)
        if institutional is not None:
            _inherit_preflight_access_evidence(institutional, preflight)
            _apply_provider_result(item, institutional)
            if institutional.si:
                item["si_path"] = str(destination / "si" / safe_doi(doi))
            if institutional.pdf_path:
                if cached_main:
                    item["status"] = "verified_cached"
                clear_resume_state(state_root, doi)
                _save(item, destination)
                output["results"].append(item)
                continue
            if cached_main:
                item["status"] = "verified_cached"
                item["failure_reason"] = ""
                item["si"] = item.get("si") or {
                    "status": "si_not_found",
                    "failure_reason": institutional.failure_reason,
                    "requested": True,
                }
                _save(item, destination)
                output["results"].append(item)
                continue
            if institutional.status in {
                "waiting_for_human_verification",
                "login_failed",
            }:
                preflight_gate.invalidate(scope)
                target_action = manual_target_action(
                    doi, provider.name, preflight_target.doi
                )
                blocked_preflight_scopes[scope] = {
                    "status": "waiting_for_human_verification",
                    "reason": (
                        institutional.failure_reason
                        or "provider session requires a fresh baseline preflight"
                    ),
                    "manual_action": target_action,
                }
                item["status"] = "waiting_for_human_verification"
                item["human_verification"] = {
                    "status": "preflight_human_verification_required",
                    "manual_action": target_action,
                    "scope": scope,
                    "baseline_doi": preflight_target.doi,
                    "target_doi": doi,
                }
                _save_human_resume(item, state_root=state_root, preflight=preflight)
                _save(item, destination)
                output["results"].append(item)
                continue
            if institutional.status == "rate_limited":
                stopped_providers[provider.name] = institutional.failure_reason

        # The configured loopback service is strictly after institutional access.
        if bool(local_api.get("enabled")):

            def local_operation(_: int) -> dict[str, Any]:
                return call_local_doi_api(
                    [doi],
                    endpoint_url=str(local_api["url"]),
                    force=bool(local_api.get("force", False)),
                    verify_cache=bool(local_api.get("verify_cache", True)),
                    timeout_seconds=int(local_api.get("timeout_seconds", 180)),
                    allow_remote=False,
                    audit_dir=state_root / "local_doi_api" / safe_doi(doi),
                )

            local_run, retry_records, local_error = _call_with_retry(
                local_operation,
                doi=doi,
                provider=provider.name,
                stage="local_doi_api",
                account=account,
                settings=settings,
            )
            item["retry_records"].extend(retry_records)
            if local_run is not None:
                promoted = _promote_local_api(
                    local_run,
                    doi=doi,
                    destination=destination,
                    metadata=current_metadata,
                )
                if promoted.get("pdf_path"):
                    item.update(promoted)
                    clear_resume_state(state_root, doi)
                    _save(item, destination)
                    output["results"].append(item)
                    continue
                item["local_api_failure"] = promoted.get("failure_reason")
            elif local_error:
                item["local_api_failure"] = redact_exception_message(local_error)

        # Legal public alternatives are last and always use a fresh public context.
        try:
            public_alt = open_public_session(
                config_path=config_path,
                state_dir=state_root,
                account=account,
                doi=doi,
                provider=provider.name,
                stage="public_version_browser_open",
            )
        except BrowserActHumanVerificationPending as pending:
            _apply_pending_handoff(item, state_root=state_root, pending=pending)
            _save(item, destination)
            output["results"].append(item)
            continue
        public_pending: BrowserActHumanVerificationPending | None = None
        try:
            public_alt.set_task_context(
                doi=doi,
                stage="public_version_fallback",
                provider=provider.name,
            )
            try:
                alternative = resolve_public_version(
                    public_alt,
                    doi=doi,
                    metadata=current_metadata,
                    destination=destination,
                    unpaywall_email=unpaywall_email,
                )
            except BrowserActHumanVerificationPending as exc:
                public_pending = exc
        finally:
            public_alt.close()
        if public_pending is not None:
            _apply_pending_handoff(item, state_root=state_root, pending=public_pending)
            _save(item, destination)
            output["results"].append(item)
            continue
        if alternative.pdf_path:
            item.update(alternative.to_dict())
            item["access_route"] = "public_version_browseract"
            item["downloaded_at"] = utc_now()
            clear_resume_state(state_root, doi)
        elif item.get("status") not in {
            "waiting_for_human_verification",
            "library_no_permission",
            "login_failed",
            "rate_limited",
        }:
            item["status"] = "public_version_not_found"
            item["failure_reason"] = (
                alternative.failure_reason
                or item.get("failure_reason")
                or "no verified version found"
            )
        _save(item, destination)
        output["results"].append(item)

    output["completed_at"] = utc_now()
    output["summary"] = summarize(output["results"], len(dois))
    manifest_path = destination / "retrieval_manifest.json"
    output["manifest_path"] = str(manifest_path)
    atomic_json(manifest_path, output)
    return output
