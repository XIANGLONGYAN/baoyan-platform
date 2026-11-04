from __future__ import annotations

# Independent browser-session probing must survive closed tabs and browser challenges.
# ruff: noqa: BLE001, S110
import html
import re
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from .account_context import AccountContext
from .browser_act_session import (
    PROVIDER_HOME,
    BrowserActHumanVerificationPending,
    BrowserActSession,
    open_institutional_session,
)
from .config import ConfigError, load_config
from .human_verification import (
    assess_human_verification,
    handle_human_verification,
)
from .manifest import atomic_json, load_json, utc_now
from .metadata import crossref_record, crossref_url, normalize_doi
from .security import redact_url
from .verification import detect_file_type, validate_pdf_bytes


@dataclass
class SessionPreflightResult:
    doi: str
    provider: str
    account_id: str
    institution: str
    status: str
    checked_at: str = field(default_factory=utc_now)
    source_page: str = ""
    pdf_url: str = ""
    pages: int = 0
    size_bytes: int = 0
    sha256: str = ""
    doi_verified: bool = False
    bibliographic_match: bool = False
    reason: str = ""
    manual_action: str = ""
    scope: str = ""
    trigger: str = ""
    valid_until: str = ""
    institutional_access_verified: bool = False
    access_evidence: str = ""
    browser_id: str = ""
    browseract_session: str = ""
    human_verification: dict[str, Any] = field(default_factory=dict)

    @property
    def passed(self) -> bool:
        return self.status == "passed"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class PreflightTarget:
    """One provider or provider-domain session boundary and its known PDF DOI."""

    provider: str
    scope: str
    doi: str
    target_host: str = ""
    configured_by: str = "preflight_doi"

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


@dataclass
class _PreflightLease:
    result: SessionPreflightResult
    passed_at: float


class PreflightGate:
    """Maintain independent, renewable login/PDF leases per provider scope."""

    def __init__(
        self,
        max_age_seconds: float,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if float(max_age_seconds) <= 0:
            raise ConfigError("preflight_max_age_seconds must be greater than zero")
        self.max_age_seconds = float(max_age_seconds)
        self._clock = clock
        self._leases: dict[str, _PreflightLease] = {}

    @property
    def active_scope(self) -> str:
        return ""

    def requirement(self, scope: str) -> str:
        lease = self._leases.get(scope)
        if lease is None:
            return "first_use"
        if not lease.result.passed:
            return "previous_preflight_failed"
        if self._clock() - lease.passed_at >= self.max_age_seconds:
            return "max_age_expired"
        return ""

    def current(self, scope: str) -> SessionPreflightResult | None:
        lease = self._leases.get(scope)
        return lease.result if lease is not None else None

    def record(self, scope: str, result: SessionPreflightResult) -> None:
        if result.passed:
            self._leases[scope] = _PreflightLease(result, self._clock())
        else:
            self._leases.pop(scope, None)

    def restore(self, scope: str, result: SessionPreflightResult) -> bool:
        """Restore an unexpired on-disk lease without extending its lifetime."""
        if not result.passed or not result.valid_until:
            return False
        try:
            valid_until = datetime.fromisoformat(result.valid_until)
            if valid_until.tzinfo is None:
                valid_until = valid_until.replace(tzinfo=UTC)
        except ValueError:
            return False
        remaining = (valid_until - datetime.now(UTC)).total_seconds()
        if remaining <= 0:
            return False
        age = max(0.0, self.max_age_seconds - min(remaining, self.max_age_seconds))
        self._leases[scope] = _PreflightLease(result, self._clock() - age)
        return True

    def invalidate(self, scope: str) -> None:
        self._leases.pop(scope, None)


def _host(value: str) -> str:
    raw = str(value or "").strip().lower()
    parsed = urlparse(raw if "://" in raw else f"https://{raw}")
    host = str(parsed.hostname or "").strip(".").lower()
    return host.removeprefix("www.")


def _baseline_doi(value: Any, *, field_name: str) -> str:
    raw = str(value or "").strip()
    if not raw or "replace_with" in raw.lower():
        raise ConfigError(f"{field_name} must contain a real, known-downloadable DOI")
    normalized = normalize_doi(raw)
    if not normalized.startswith("10.") or "/" not in normalized:
        raise ConfigError(f"{field_name} is not a valid DOI: {raw!r}")
    return normalized


def resolve_preflight_target(
    account: AccountContext,
    provider: str,
    *,
    target_url: str = "",
    target_host: str = "",
    target_doi: str = "",
    explicit_doi: str = "",
) -> PreflightTarget:
    """Resolve a provider-specific baseline; never fall back to the target paper DOI."""
    config = account.provider_config(provider)
    host = _host(target_host or target_url)
    raw_prefixes = config.get("preflight_hosts_by_doi_prefix") or {}
    if not isinstance(raw_prefixes, dict):
        raise ConfigError(
            f"{account.account_id}/{provider}.preflight_hosts_by_doi_prefix must be a "
            "TOML table"
        )
    normalized_target = normalize_doi(target_doi) if target_doi else ""
    if not host and normalized_target and raw_prefixes:
        prefix_matches = [
            (len(str(prefix)), str(prefix), value)
            for prefix, value in raw_prefixes.items()
            if normalized_target.startswith(str(prefix).lower())
        ]
        if prefix_matches:
            _, _, mapped_host = max(prefix_matches)
            host = _host(str(mapped_host))
    if explicit_doi:
        scope = f"{provider}:{host}" if host else provider
        return PreflightTarget(
            provider=provider,
            scope=scope,
            doi=_baseline_doi(explicit_doi, field_name="explicit preflight DOI"),
            target_host=host,
            configured_by="explicit",
        )

    raw_mapping = config.get("preflight_dois") or {}
    if not isinstance(raw_mapping, dict):
        raise ConfigError(
            f"{account.account_id}/{provider}.preflight_dois must be a TOML table"
        )
    matches: list[tuple[int, str, Any]] = []
    for raw_domain, raw_doi in raw_mapping.items():
        domain = _host(str(raw_domain))
        if domain and host and (host == domain or host.endswith(f".{domain}")):
            matches.append((len(domain), domain, raw_doi))
    if matches:
        _, domain, raw_doi = max(matches)
        return PreflightTarget(
            provider=provider,
            scope=f"{provider}:{domain}",
            doi=_baseline_doi(
                raw_doi,
                field_name=f"accounts.{account.account_id}.providers.{provider}.preflight_dois.{domain}",
            ),
            target_host=host,
            configured_by=f"preflight_dois.{domain}",
        )

    if provider == "generic" and host and host != "doi.org":
        raise ConfigError(
            f"No baseline DOI is configured for generic publisher host '{host}'. Add "
            f"[accounts.{account.account_id}.providers.generic.preflight_dois] and map "
            "that host to a known-downloadable DOI."
        )
    configured = config.get("preflight_doi")
    if configured not in (None, ""):
        return PreflightTarget(
            provider=provider,
            scope=provider,
            doi=_baseline_doi(
                configured,
                field_name=f"accounts.{account.account_id}.providers.{provider}.preflight_doi",
            ),
            target_host=host,
        )
    raise ConfigError(
        f"No baseline DOI is configured for {account.account_id}/{provider}. Configure "
        "preflight_doi before institutional retrieval; the target DOI is never used as "
        "an implicit baseline."
    )


def apply_preflight_lease(
    result: SessionPreflightResult,
    target: PreflightTarget,
    *,
    trigger: str,
    max_age_seconds: float,
) -> SessionPreflightResult:
    result.scope = target.scope
    result.trigger = trigger
    if result.passed:
        result.valid_until = (
            datetime.now(UTC) + timedelta(seconds=float(max_age_seconds))
        ).isoformat()
    return result


def preflight_result_path(
    state_dir: Path, account_id: str, provider: str, scope: str = ""
) -> Path:
    suffix = ""
    if scope and scope != provider:
        safe_scope = re.sub(r"[^A-Za-z0-9._-]+", "_", scope).strip("_")
        suffix = f"__{safe_scope}"
    return state_dir / "preflight" / account_id / f"{provider}{suffix}.json"


def load_preflight_result(
    state_dir: Path,
    *,
    account: AccountContext,
    target: PreflightTarget,
) -> SessionPreflightResult | None:
    """Load only an exact, institution-verified lease for this account/scope."""
    path = preflight_result_path(
        state_dir, account.account_id, target.provider, target.scope
    )
    value = load_json(path)
    if not value:
        return None
    allowed = SessionPreflightResult.__dataclass_fields__.keys()
    try:
        result = SessionPreflightResult(
            **{name: value[name] for name in allowed if name in value}
        )
    except (TypeError, ValueError):
        return None
    if not (
        result.account_id == account.account_id
        and result.institution == account.institution
        and result.provider == target.provider
        and result.scope == target.scope
        and normalize_doi(result.doi) == normalize_doi(target.doi)
        and result.institutional_access_verified
    ):
        return None
    return result


def _manual_action(doi: str, provider: str) -> str:
    return (
        f"Open the BrowserAct remote-assistance URL for {provider}/{doi}, complete the "
        "visible verification in the retained tab, then rerun with --resume."
    )


def manual_preflight_action(doi: str, provider: str) -> str:
    return _manual_action(normalize_doi(doi), provider)


def manual_login_action(provider: str, provider_config: dict[str, Any]) -> str:
    entry = str(
        provider_config.get("login_url")
        or provider_config.get("institution_entry_url")
        or provider_config.get("institution_login_source")
        or PROVIDER_HOME[provider]
    )
    return (
        f"Use the configured BrowserAct session for {entry}. Complete institutional "
        f"login for {provider}; visible challenges will be routed through remote assistance."
    )


def manual_target_action(doi: str, provider: str, baseline_doi: str) -> str:
    return (
        f"Complete the BrowserAct remote-assistance step for {provider}/{normalize_doi(doi)} "
        f"and rerun with --resume; baseline {normalize_doi(baseline_doi)} is rechecked."
    )


def _result(
    *,
    doi: str,
    provider: Any,
    account: AccountContext,
    session: BrowserActSession,
    status: str,
    reason: str = "",
    source_page: str = "",
    manual: bool = False,
    manual_action: str = "",
    **values: Any,
) -> SessionPreflightResult:
    return SessionPreflightResult(
        doi=doi,
        provider=provider.name,
        account_id=account.account_id,
        institution=account.institution,
        status=status,
        source_page=redact_url(source_page),
        reason=reason,
        manual_action=(
            manual_action or (_manual_action(doi, provider.name) if manual else "")
        ),
        browser_id=session.browser_id,
        browseract_session=session.runner.session_name,
        **{
            key: (redact_url(str(value)) if key == "pdf_url" else value)
            for key, value in values.items()
        },
    )


def _validate_response(
    response: dict[str, Any], doi: str, metadata: dict[str, Any]
) -> tuple[Any, str]:
    content_type = str(response.get("headers", {}).get("content-type") or "")
    payload = response.get("body") or b""
    detected = detect_file_type(payload, str(response.get("url") or ""), content_type)
    if detected != "pdf":
        return (
            None,
            f"response is {detected}, not a PDF ({content_type or 'unknown MIME type'})",
        )
    verification = validate_pdf_bytes(payload, doi, metadata)
    if not verification.valid:
        return None, verification.message
    return verification, ""


def _signed_pdf_expiry(url: str) -> datetime | None:
    """Return an AWS-style signed URL expiry without retaining any token value."""
    try:
        query = parse_qs(urlparse(html.unescape(url)).query)
        signed_at = (query.get("X-Amz-Date") or query.get("x-amz-date") or [""])[0]
        lifetime = (query.get("X-Amz-Expires") or query.get("x-amz-expires") or [""])[0]
        if not signed_at or not lifetime:
            return None
        issued = datetime.strptime(signed_at, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
        return issued + timedelta(seconds=max(0, int(lifetime)))
    except (TypeError, ValueError, OverflowError):
        return None


def _existing_verified_pdf(
    session: BrowserActSession, provider: Any, doi: str, metadata: dict[str, Any]
) -> tuple[tuple[dict[str, Any], Any] | None, str]:
    """Validate an already-open user-created PDF tab without navigating it."""
    expired_candidate = False
    seen: set[str] = set()
    provider_config = getattr(session, "provider_config", {}) or {}
    max_tabs = int(provider_config.get("max_existing_pdf_tabs", 4))
    timeout_ms = int(provider_config.get("existing_pdf_probe_timeout_ms", 5_000))
    pdf_pages = []
    browser_viewer_attempted = False
    for page in reversed(session.context.pages):
        url = str(page.url or "")
        lowered = url.lower()
        if not (
            ".pdf" in lowered
            or "pdf.sciencedirectassets.com" in lowered
            or any(pattern in lowered for pattern in ("/pdf/", "/doi/pdf", "pdfft"))
        ):
            continue
        if url in seen:
            continue
        seen.add(url)
        pdf_pages.append(page)
        if len(pdf_pages) >= max(0, max_tabs):
            break
    for page in pdf_pages:
        url = str(page.url or "")
        expiry = _signed_pdf_expiry(url)
        if not browser_viewer_attempted and provider.matches_existing_pdf_page(
            page, metadata
        ):
            browser_viewer_attempted = True
            try:
                browser_response = provider.browser_existing_pdf_page_fallback(
                    session,
                    page=page,
                    doi=doi,
                    metadata=metadata,
                )
                if browser_response is not None:
                    verification, _ = _validate_response(
                        browser_response, doi, metadata
                    )
                    if verification is not None:
                        return (browser_response, verification), ""
            except Exception:
                pass
        if expiry is not None and expiry <= datetime.now(UTC):
            expired_candidate = True
            continue
        try:
            response = session.fetch(url, timeout_ms=timeout_ms)
            verification, _ = _validate_response(response, doi, metadata)
        except Exception:
            expired_candidate = expired_candidate or bool(
                expiry is not None and expiry <= datetime.now(UTC)
            )
            continue
        if verification is not None:
            return (response, verification), ""
        expired_candidate = expired_candidate or bool(
            expiry is not None and expiry <= datetime.now(UTC)
        )
    if expired_candidate:
        return (
            None,
            (
                "an already-open publisher PDF tab uses an expired signed asset URL; "
                "the cached browser view is not reusable download evidence"
            ),
        )
    return None, ""


def _leave_safe_manual_page(
    session: BrowserActSession, provider_name: str, test_page: Any
) -> None:
    """Remove an automation-created error page and leave a neutral page for manual use."""
    try:
        if not test_page.is_closed():
            test_page.close()
    except Exception:
        pass
    usable = [page for page in session.context.pages if not page.is_closed()]
    if usable:
        session.page = usable[-1]
        return
    page = session.context.new_page()
    session.page = page
    try:
        page.goto(
            PROVIDER_HOME[provider_name], wait_until="domcontentloaded", timeout=60_000
        )
    except Exception:
        pass


def run_session_preflight(
    *,
    account: AccountContext,
    provider: Any,
    doi: str,
    state_dir: Path,
    config_path: Path,
    settle_seconds: float = 4.0,
    keep_browser: bool = True,
    target_host: str = "",
) -> SessionPreflightResult:
    """Prove that one BrowserAct session can fetch a known entitled PDF."""
    normalized = normalize_doi(doi)
    runtime_config, _ = load_config(config_path)
    session = open_institutional_session(
        account=account,
        provider=provider.name,
        state_dir=state_dir,
        config_path=config_path,
        doi=normalized,
        stage="session_preflight_browser_open",
    )
    session.set_task_context(doi=normalized, stage="session_preflight")
    test_page = None
    result: SessionPreflightResult
    try:
        metadata = crossref_record(session.request_json(crossref_url(normalized)))
        provider_config = provider.authentication_config(
            account, session=session, target_host=target_host
        )
        auth_mode = str(provider_config.get("auth_mode") or "").strip().lower()
        authentication_configured = auth_mode not in {"", "none"} or any(
            provider_config.get(name) not in (None, "", [])
            for name in (
                "login_url",
                "institution_entry_url",
                "steps",
                "username_selector",
                "password_selector",
                "submit_selector",
                "success_url_contains",
                "success_selector",
                "success_text_contains",
                "success_cookie_names",
                "success_cookie_domains",
                "reuse_success_url_contains",
                "reuse_success_selector",
                "reuse_success_text_contains",
                "reuse_success_cookie_names",
                "reuse_success_cookie_domains",
            )
        )
        institutional_verified = False
        access_evidence = "institutional authentication is not configured"
        if authentication_configured:
            auth_page = session.context.new_page()
            session.page = auth_page
            auth_status, auth_reason = provider.ensure_authenticated(
                session,
                account,
                verification_wait_seconds=0,
                verification_poll_seconds=5,
                stage="session_preflight_login",
                target_host=target_host,
            )
            handoff = None
            if auth_status == "waiting_for_human_verification":
                assessment = assess_human_verification(
                    session.snapshot(), expected_detail=True
                )
                handoff = handle_human_verification(
                    session=session,
                    config=runtime_config,
                    state_dir=state_dir,
                    account_id=account.account_id,
                    institution=account.institution,
                    provider=provider.name,
                    doi=normalized,
                    stage="session_preflight_login",
                    assessment=assessment,
                )
                if handoff.solve_succeeded and not handoff.remote_assist_started:
                    # The challenge was cleared in the same BrowserAct page.
                    # Re-evaluate the SSO checkpoint once and continue normally
                    # instead of reporting a manual-verification pause.
                    auth_status, auth_reason = provider.ensure_authenticated(
                        session,
                        account,
                        verification_wait_seconds=0,
                        verification_poll_seconds=5,
                        stage="session_preflight_login_after_captcha",
                        target_host=target_host,
                    )
            if auth_status != "ready":
                login_action = manual_login_action(provider.name, provider_config)
                result = _result(
                    doi=normalized,
                    provider=provider,
                    account=account,
                    session=session,
                    status=(
                        "preflight_human_verification_required"
                        if auth_status == "waiting_for_human_verification"
                        else "preflight_login_required"
                    ),
                    reason=auth_reason or "institutional login did not complete",
                    source_page=str(auth_page.url or ""),
                    manual_action=login_action,
                    institutional_access_verified=False,
                    access_evidence=auth_reason,
                    human_verification=(handoff.to_dict() if handoff else {}),
                )
                if handoff is None or not handoff.remote_assist_started:
                    _leave_safe_manual_page(session, provider.name, auth_page)
                return result
            institutional_verified, access_evidence = (
                provider.institutional_access_evidence(
                    session, account, target_host=target_host
                )
            )
            if not institutional_verified:
                login_action = manual_login_action(provider.name, provider_config)
                result = _result(
                    doi=normalized,
                    provider=provider,
                    account=account,
                    session=session,
                    status="preflight_login_required",
                    reason=access_evidence,
                    source_page=str(auth_page.url or ""),
                    manual_action=login_action,
                    institutional_access_verified=False,
                    access_evidence=access_evidence,
                )
                _leave_safe_manual_page(session, provider.name, auth_page)
                return result
            try:
                auth_page.close()
            except Exception:
                pass
        existing, existing_failure = _existing_verified_pdf(
            session, provider, normalized, metadata
        )
        if existing is not None:
            response, verification = existing
            result = _result(
                doi=normalized,
                provider=provider,
                account=account,
                session=session,
                status="passed",
                source_page=str(response.get("url") or ""),
                pdf_url=str(response.get("url") or ""),
                pages=verification.pages,
                size_bytes=verification.size_bytes,
                sha256=verification.sha256,
                doi_verified=verification.doi_verified,
                bibliographic_match=verification.bibliographic_match,
                institutional_access_verified=institutional_verified,
                access_evidence=access_evidence,
            )
            return result
        # Never reuse or navigate the user's manual tab for the automated probe.
        auth_values = {
            "institutional_access_verified": institutional_verified,
            "access_evidence": access_evidence,
        }
        test_page = session.context.new_page()
        session.page = test_page
        try:
            provider.open_article(session, normalized, metadata)
            session.settle(settle_seconds)
        except BrowserActHumanVerificationPending:
            raise
        except Exception as exc:
            snapshot = session.snapshot(test_page)
            assessment = assess_human_verification(snapshot, expected_detail=True)
            if assessment.detected:
                handoff = handle_human_verification(
                    session=session,
                    config=runtime_config,
                    state_dir=state_dir,
                    account_id=account.account_id,
                    institution=account.institution,
                    provider=provider.name,
                    doi=normalized,
                    stage="session_preflight_navigation",
                    assessment=assessment,
                )
                result = _result(
                    doi=normalized,
                    provider=provider,
                    account=account,
                    session=session,
                    status="preflight_human_verification_required",
                    reason=assessment.reason,
                    source_page=str(snapshot.get("url") or ""),
                    manual=True,
                    human_verification=handoff.to_dict(),
                    **auth_values,
                )
                return result
            result = _result(
                doi=normalized,
                provider=provider,
                account=account,
                session=session,
                status="failed_transient",
                reason=f"baseline DOI navigation was abnormal: {type(exc).__name__}: {exc}",
                source_page=str(test_page.url or ""),
                manual=True,
                **auth_values,
            )
            _leave_safe_manual_page(session, provider.name, test_page)
            return result

        access_status, access_reason = provider.detect_access_state(session)
        if access_status in {
            "waiting_for_human_verification",
            "login_required",
            "login_failed",
        }:
            handoff = None
            if access_status == "waiting_for_human_verification":
                assessment = assess_human_verification(
                    session.snapshot(), expected_detail=True
                )
                handoff = handle_human_verification(
                    session=session,
                    config=runtime_config,
                    state_dir=state_dir,
                    account_id=account.account_id,
                    institution=account.institution,
                    provider=provider.name,
                    doi=normalized,
                    stage="session_preflight_article",
                    assessment=assessment,
                )
                if handoff.solve_succeeded and not handoff.remote_assist_started:
                    access_status, access_reason = provider.detect_access_state(session)
                    if access_status == "ready":
                        handoff = None
            if access_status == "ready":
                pass
            else:
                result = _result(
                    doi=normalized,
                    provider=provider,
                    account=account,
                    session=session,
                    status=(
                        "preflight_login_required"
                        if access_status in {"login_required", "login_failed"}
                        else "preflight_human_verification_required"
                    ),
                    reason=access_reason,
                    source_page=str(test_page.url or ""),
                    manual=True,
                    human_verification=handoff.to_dict() if handoff else {},
                    **auth_values,
                )
                if handoff is None or not handoff.remote_assist_started:
                    _leave_safe_manual_page(session, provider.name, test_page)
                return result
        if access_status in {"library_no_permission", "rate_limited"}:
            result = _result(
                doi=normalized,
                provider=provider,
                account=account,
                session=session,
                status=access_status,
                reason=access_reason,
                source_page=str(test_page.url or ""),
                **auth_values,
            )
            _leave_safe_manual_page(session, provider.name, test_page)
            return result

        landing = str(test_page.url or "")
        candidates = provider.discover_pdf_candidates(session, normalized, metadata)
        # A stale signed tab is only one failed candidate. It must not block a
        # fresh article probe when the current institutional browser session can
        # still obtain the baseline through the publisher UI.
        failures: list[str] = [existing_failure] if existing_failure else []
        for candidate in candidates:
            try:
                response = provider.acquire_pdf_candidate(
                    session, candidate=candidate, referer=landing
                )
            except BrowserActHumanVerificationPending:
                raise
            except Exception as exc:
                failures.append(f"{type(exc).__name__}: {exc}")
                continue
            status = int(response.get("status") or 0)
            if status in {401, 403}:
                response_status, response_reason = provider.detect_pdf_response_state(
                    response
                )
                page_status, page_reason = provider.detect_access_state(session)
                if response_status != "ready":
                    page_status, page_reason = response_status, response_reason
                if page_status in {
                    "waiting_for_human_verification",
                    "login_required",
                    "login_failed",
                }:
                    handoff = None
                    if page_status == "waiting_for_human_verification":
                        assessment = assess_human_verification(
                            session.snapshot(),
                            http_status=status,
                            expected_pdf=True,
                        )
                        handoff = handle_human_verification(
                            session=session,
                            config=runtime_config,
                            state_dir=state_dir,
                            account_id=account.account_id,
                            institution=account.institution,
                            provider=provider.name,
                            doi=normalized,
                            stage="session_preflight_pdf",
                            assessment=assessment,
                        )
                    result = _result(
                        doi=normalized,
                        provider=provider,
                        account=account,
                        session=session,
                        status=(
                            "preflight_human_verification_required"
                            if page_status == "waiting_for_human_verification"
                            else "preflight_login_required"
                        ),
                        reason=page_reason
                        or f"baseline browser path returned HTTP {status}",
                        source_page=landing,
                        pdf_url=candidate,
                        manual=True,
                        human_verification=handoff.to_dict() if handoff else {},
                        **auth_values,
                    )
                    if handoff is None or not handoff.remote_assist_started:
                        _leave_safe_manual_page(session, provider.name, test_page)
                    return result
                if page_status in {"library_no_permission", "rate_limited"}:
                    return _result(
                        doi=normalized,
                        provider=provider,
                        account=account,
                        session=session,
                        status=page_status,
                        reason=page_reason
                        or f"baseline browser path returned HTTP {status}",
                        source_page=landing,
                        pdf_url=candidate,
                        **auth_values,
                    )
                failures.append(
                    f"HTTP {status} from direct PDF request; no explicit challenge was visible"
                )
                continue
            if status == 429:
                result = _result(
                    doi=normalized,
                    provider=provider,
                    account=account,
                    session=session,
                    status="rate_limited",
                    reason="baseline PDF probe returned HTTP 429",
                    source_page=landing,
                    pdf_url=candidate,
                    **auth_values,
                )
                _leave_safe_manual_page(session, provider.name, test_page)
                return result
            verification, failure = _validate_response(response, normalized, metadata)
            if verification is None:
                failures.append(failure)
                continue
            result = _result(
                doi=normalized,
                provider=provider,
                account=account,
                session=session,
                status="passed",
                source_page=landing,
                pdf_url=str(response.get("url") or candidate),
                pages=verification.pages,
                size_bytes=verification.size_bytes,
                sha256=verification.sha256,
                doi_verified=verification.doi_verified,
                bibliographic_match=verification.bibliographic_match,
                **auth_values,
            )
            try:
                test_page.close()
            except Exception:
                pass
            return result

        result = _result(
            doi=normalized,
            provider=provider,
            account=account,
            session=session,
            status="preflight_failed",
            reason="; ".join(failures)[:1200]
            or "publisher page exposed no PDF candidate",
            source_page=landing,
            **auth_values,
        )
        _leave_safe_manual_page(session, provider.name, test_page)
        return result
    finally:
        # Remote-assist keeps the BrowserAct session in lockdown; close() is a
        # deliberate no-op in that state so the retained tab stays available.
        session.close(keep_browser=keep_browser)


def save_preflight_result(state_dir: Path, result: SessionPreflightResult) -> Path:
    path = preflight_result_path(
        state_dir, result.account_id, result.provider, result.scope
    )
    atomic_json(path, result.to_dict())
    return path
