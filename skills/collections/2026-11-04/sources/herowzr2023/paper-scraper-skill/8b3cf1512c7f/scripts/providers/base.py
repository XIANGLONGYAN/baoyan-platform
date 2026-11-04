from __future__ import annotations

# Provider probing and optional cleanup convert browser-specific failures to states.
# ruff: noqa: BLE001, S112
import hashlib
import re
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

from lib.account_context import AccountContext
from lib.browser_act_session import BrowserActError, BrowserActSession
from lib.human_verification import assess_human_verification
from lib.manifest import atomic_json, safe_doi, utc_now
from lib.metadata import normalize_doi
from lib.retry import redact_exception_message
from lib.security import redact_url
from lib.verification import detect_file_type, validate_pdf_bytes

CAPTCHA_SIGNALS = (
    "are you a robot",
    "are you human",
    "verify you are human",
    "verify that you are human",
    "please verify you are a human",
    "captcha",
    "cloudflare",
    "checking your browser",
    "just a moment",
    "attention required",
    "performing security verification",
    "security check",
    "press and hold",
    "unusual traffic",
    "cf-turnstile",
    "human verification",
    "robot or human",
    "安全验证",
    "人机验证",
    "验证码",
    "滑块验证",
)
CAPTCHA_URL_SIGNALS = (
    "__cf_chl",
    "cf_chl_",
    "/cdn-cgi/challenge-platform/",
    "challenges.cloudflare.com/turnstile",
    "captcha",
    "/challenge",
)
CAPTCHA_FRAME_TEXT_SIGNALS = (
    "are you a robot",
    "verify you are human",
    "human verification",
    "robot or human",
    "complete the security check",
    "press and hold",
    "安全验证",
    "人机验证",
    "滑块验证",
)
CAPTCHA_FRAME_URL_SIGNALS = (
    "challenges.cloudflare.com/turnstile",
    "/cdn-cgi/challenge-platform/",
    "hcaptcha.com/captcha",
)
LOGIN_URL_SIGNALS = (
    "authserver/login",
    "shibboleth",
    "saml",
    "openid",
    "openathens",
    "carsi",
    "wayf",
    "/idp/",
    "/login",
    "/user/router/",
    "router/shib",
)
NO_PERMISSION_SIGNALS = (
    "does not subscribe to this content",
    "your organization does not subscribe",
    "you do not have access to the full text",
    "no access through your organization",
    "institutional access is not available",
    "purchase this article",
    "无权访问",
    "没有订阅",
    "未订购",
)
LOGIN_FAILED_SIGNALS = (
    "incorrect password",
    "invalid username",
    "invalid credentials",
    "account is locked",
    "密码错误",
    "用户名或密码错误",
    "账号已锁定",
)
RATE_LIMIT_SIGNALS = ("too many requests", "rate limit", "请求过于频繁", "访问频繁")
SI_TEXT_SIGNALS = (
    "supporting information",
    "supplementary information",
    "supplementary material",
    "supplementary data",
    "electronic supplementary material",
    "additional files",
    "appendix files",
    "data availability attachments",
    "multimedia",
    "附件",
    "补充材料",
)


@dataclass(frozen=True)
class ProviderSpec:
    name: str
    domains: tuple[str, ...]
    doi_prefixes: tuple[str, ...] = ()
    pdf_templates: tuple[str, ...] = ()
    extra_download_domains: tuple[str, ...] = ()
    pdf_patterns: tuple[str, ...] = (
        r"\.pdf(?:[?#]|$)",
        r"/pdf(?:direct)?/",
        r"/doi/(?:pdf|epdf)/",
        r"pdfft",
        r"download pdf",
    )
    si_patterns: tuple[str, ...] = (
        r"supplement",
        r"supporting",
        r"additional.file",
        r"multimedia",
        r"/suppl",
        r"_si_",
        r"mmc\d",
        r"附件",
        r"补充",
    )


@dataclass
class ProviderResult:
    doi: str
    provider: str
    status: str
    account_id: str = ""
    institution: str = ""
    access_route: str = ""
    version_type: str = "publisher_version"
    source_page: str = ""
    pdf_url: str = ""
    pdf_path: str = ""
    pages: int = 0
    size_bytes: int = 0
    sha256: str = ""
    doi_verified: bool = False
    bibliographic_match: bool = False
    title_score: float = 0.0
    failure_reason: str = ""
    human_verification: dict[str, Any] = field(default_factory=dict)
    institutional_access_verified: bool = False
    access_evidence: str = ""
    si: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def classify_snapshot(snapshot: dict[str, Any]) -> tuple[str, str]:
    primary = "\n".join(
        [str(snapshot.get("title") or ""), str(snapshot.get("text") or "")]
    ).lower()
    frame_texts: list[str] = []
    for value in snapshot.get("frames") or []:
        if isinstance(value, dict):
            frame_texts.append(str(value.get("text") or ""))
        else:
            # Legacy snapshots are accepted, but a bare iframe URL is not
            # evidence that a challenge is currently visible.
            text = str(value or "")
            frame_texts.append(
                "" if text.lstrip().startswith(("http://", "https://")) else text
            )
    frame_text = " ".join(frame_texts).lower()
    url = str(snapshot.get("url") or "").lower()
    assessment = assess_human_verification(snapshot)
    if assessment.detected:
        return (
            "waiting_for_human_verification",
            assessment.reason,
        )
    combined = f"{primary}\n{frame_text}"
    if any(value in combined for value in RATE_LIMIT_SIGNALS):
        return "rate_limited", "publisher explicitly rate limited the session"
    if any(value in combined for value in LOGIN_FAILED_SIGNALS):
        return (
            "login_failed",
            "institutional credentials were rejected or the account is locked",
        )
    if any(value in combined for value in NO_PERMISSION_SIGNALS):
        return (
            "library_no_permission",
            "institution explicitly reports no full-text entitlement",
        )
    if any(value in url for value in LOGIN_URL_SIGNALS):
        return "login_required", "institutional login or federation handoff is visible"
    return "ready", ""


def _safe_name(value: str, fallback: str) -> str:
    value = re.sub(r"[^A-Za-z0-9._-]+", "_", unquote(value)).strip("._-")
    return value[:150] or fallback


def _write_without_overwriting_different_content(target: Path, payload: bytes) -> Path:
    target.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(payload).hexdigest()
    if target.is_file():
        existing = hashlib.sha256(target.read_bytes()).hexdigest()
        if existing == digest:
            return target
        target = target.with_name(
            f"{target.stem}.verified-{digest[:12]}{target.suffix}"
        )
        if (
            target.is_file()
            and hashlib.sha256(target.read_bytes()).hexdigest() == digest
        ):
            return target
    target.write_bytes(payload)
    return target


def redacted_page_url(value: str) -> str:
    return redact_url(value)


def _host_allowed(url: str, landing_url: str, domains: tuple[str, ...]) -> bool:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower().rstrip(".")
    landing = (urlparse(landing_url).hostname or "").lower().rstrip(".")
    if parsed.scheme not in {"http", "https"} or not host:
        return False
    return host == landing or any(
        host == domain or host.endswith(f".{domain}") for domain in domains
    )


class Provider:
    spec: ProviderSpec

    def __init__(self, spec: ProviderSpec):
        self.spec = spec

    @property
    def name(self) -> str:
        return self.spec.name

    def matches(
        self, doi: str, url: str = "", metadata: dict[str, Any] | None = None
    ) -> bool:
        normalized = normalize_doi(doi)
        host = (urlparse(url).hostname or "").lower()
        if any(normalized.startswith(prefix) for prefix in self.spec.doi_prefixes):
            return True
        if any(
            host == domain or host.endswith(f".{domain}")
            for domain in self.spec.domains
        ):
            return True
        publisher = str((metadata or {}).get("publisher") or "").lower()
        return self.name != "generic" and self.name in publisher

    def open_article(
        self,
        session: BrowserActSession,
        doi: str,
        metadata: dict[str, Any] | None = None,
    ) -> Any:
        response = session.goto(f"https://doi.org/{normalize_doi(doi)}")
        session.settle_for("article_settle_seconds", 2.0)
        return response

    def detect_access_state(self, session: BrowserActSession) -> tuple[str, str]:
        current = classify_snapshot(session.snapshot())
        if current[0] == "waiting_for_human_verification":
            return current
        # Publisher challenges sometimes replace the page or open a second tab.
        # Only promote a challenge from background pages; stale login tabs must
        # not override a ready article page.
        for page in reversed(session.context.pages):
            if page is session.page:
                continue
            candidate = classify_snapshot(session.snapshot(page))
            if candidate[0] == "waiting_for_human_verification":
                session.page = page
                return candidate
        return current

    def detect_pdf_response_state(self, response: dict[str, Any]) -> tuple[str, str]:
        """Classify explicit HTML access evidence returned by a PDF endpoint."""
        payload = response.get("body") or b""
        if isinstance(payload, bytes):
            text = payload[:32_000].decode("utf-8", errors="replace")
        else:
            text = str(payload)[:32_000]
        return classify_snapshot(
            {
                "title": "",
                "url": str(response.get("url") or ""),
                "text": text,
                "frames": [],
            }
        )

    def authentication_config(
        self,
        account: AccountContext,
        *,
        session: BrowserActSession | None = None,
        target_host: str = "",
    ) -> dict[str, Any]:
        """Merge an optional publisher-domain CARSI route into provider settings."""
        config = account.provider_config(self.name)
        routes = config.get("auth_routes") or {}
        if not isinstance(routes, dict):
            return config
        raw_host = target_host or (
            urlparse(session.page.url).hostname if session is not None else ""
        )
        host = str(raw_host or "").lower().strip(".")
        matches: list[tuple[int, dict[str, Any]]] = []
        for raw_domain, raw_route in routes.items():
            domain = str(raw_domain or "").lower().strip(".")
            if (
                domain
                and isinstance(raw_route, dict)
                and (host == domain or host.endswith(f".{domain}"))
            ):
                matches.append((len(domain), dict(raw_route)))
        if not matches:
            return config
        _, route = max(matches, key=lambda item: item[0])
        merged = dict(config)
        merged.update(route)
        return merged

    def _success(self, session: BrowserActSession, config: dict[str, Any]) -> bool:
        # Login reuse is evaluated on one candidate publisher page. A stale
        # challenge in an unrelated background tab must not invalidate a valid
        # institution page and force another SSO round trip.
        state, _ = classify_snapshot(session.snapshot())
        if state in {
            "login_required",
            "login_failed",
            "waiting_for_human_verification",
        }:
            return False
        url_part = str(
            config.get("reuse_success_url_contains")
            or config.get("success_url_contains")
            or ""
        ).lower()
        selector = str(
            config.get("reuse_success_selector") or config.get("success_selector") or ""
        )
        raw_text = (
            config.get("reuse_success_text_contains")
            or config.get("success_text_contains")
            or []
        )
        text_values = (
            [str(raw_text)]
            if isinstance(raw_text, str)
            else [str(value) for value in raw_text]
        )
        raw_cookie_names = (
            config.get("reuse_success_cookie_names")
            or config.get("success_cookie_names")
            or []
        )
        cookie_names = (
            [str(raw_cookie_names)]
            if isinstance(raw_cookie_names, str)
            else [str(value) for value in raw_cookie_names]
        )
        raw_cookie_domains = (
            config.get("reuse_success_cookie_domains")
            or config.get("success_cookie_domains")
            or {}
        )
        cookie_domains = (
            {str(name): str(domain) for name, domain in raw_cookie_domains.items()}
            if isinstance(raw_cookie_domains, dict)
            else {}
        )
        checks: list[bool] = []
        if url_part:
            checks.append(url_part in session.page.url.lower())
        if selector:
            try:
                checks.append(session.page.locator(selector).count() > 0)
            except Exception:
                checks.append(False)
        if text_values:
            try:
                body_text = str(
                    session.page.evaluate("() => document.body?.innerText || ''") or ""
                ).casefold()
                checks.append(
                    all(value.casefold() in body_text for value in text_values)
                )
            except Exception:
                checks.append(False)
        if cookie_names:
            try:
                available = {
                    str(cookie.get("name") or "")
                    for cookie in session.context.cookies()
                }
                checks.append(all(name in available for name in cookie_names))
            except Exception:
                checks.append(False)
        if cookie_domains:
            try:
                cookies = session.context.cookies()
                checks.append(
                    all(
                        any(
                            str(cookie.get("name") or "") == name
                            and (
                                str(cookie.get("domain") or "").lstrip(".")
                                == domain.lstrip(".")
                                or str(cookie.get("domain") or "")
                                .lstrip(".")
                                .endswith(f".{domain.lstrip('.')}")
                            )
                            for cookie in cookies
                        )
                        for name, domain in cookie_domains.items()
                    )
                )
            except Exception:
                checks.append(False)
        # A normal publisher page is not proof of an institutional session.
        # Every configured condition must match before a session is reused.
        return bool(checks and all(checks))

    def _reuse_authenticated_page(
        self, session: BrowserActSession, config: dict[str, Any]
    ) -> bool:
        original = session.page
        for page in reversed(session.context.pages):
            try:
                if page.is_closed():
                    continue
                url = str(page.url or "")
                host = (urlparse(url).hostname or "").lower()
                if not any(
                    host == domain or host.endswith(f".{domain}")
                    for domain in self.spec.domains
                ):
                    continue
                session.page = page
                if self._success(session, config):
                    return True
            except Exception:
                continue
        session.page = original
        return False

    def institutional_access_evidence(
        self,
        session: BrowserActSession,
        account: AccountContext,
        *,
        target_host: str = "",
    ) -> tuple[bool, str]:
        config = self.authentication_config(
            account, session=session, target_host=target_host
        )
        url_part = str(config.get("success_url_contains") or "").lower()
        selector = str(config.get("success_selector") or "")
        raw_text = config.get("success_text_contains") or []
        text_values = (
            [str(raw_text)]
            if isinstance(raw_text, str)
            else [str(value) for value in raw_text]
        )
        raw_cookie_names = config.get("success_cookie_names") or []
        cookie_names = (
            [str(raw_cookie_names)]
            if isinstance(raw_cookie_names, str)
            else [str(value) for value in raw_cookie_names]
        )
        raw_cookie_domains = config.get("success_cookie_domains") or {}
        cookie_domains = (
            {str(name): str(domain) for name, domain in raw_cookie_domains.items()}
            if isinstance(raw_cookie_domains, dict)
            else {}
        )
        if (
            not url_part
            and not selector
            and not text_values
            and not cookie_names
            and not cookie_domains
        ):
            return (
                False,
                "no provider-specific institutional success condition is configured",
            )
        checks: list[bool] = []
        if url_part:
            checks.append(url_part in session.page.url.lower())
        if selector:
            try:
                checks.append(session.page.locator(selector).count() > 0)
            except Exception:
                checks.append(False)
        if text_values:
            try:
                body_text = str(
                    session.page.evaluate("() => document.body?.innerText || ''") or ""
                ).casefold()
                checks.append(
                    all(value.casefold() in body_text for value in text_values)
                )
            except Exception:
                checks.append(False)
        if cookie_names:
            try:
                available = {
                    str(cookie.get("name") or "")
                    for cookie in session.context.cookies()
                }
                checks.append(all(name in available for name in cookie_names))
            except Exception:
                checks.append(False)
        if cookie_domains:
            try:
                cookies = session.context.cookies()
                checks.append(
                    all(
                        any(
                            str(cookie.get("name") or "") == name
                            and (
                                str(cookie.get("domain") or "").lstrip(".")
                                == domain.lstrip(".")
                                or str(cookie.get("domain") or "")
                                .lstrip(".")
                                .endswith(f".{domain.lstrip('.')}")
                            )
                            for cookie in cookies
                        )
                        for name, domain in cookie_domains.items()
                    )
                )
            except Exception:
                checks.append(False)
        verified = bool(checks and all(checks))
        return (
            verified,
            "configured institutional success conditions matched"
            if verified
            else "configured institutional success conditions did not all match",
        )

    def _login_steps(self, config: dict[str, Any]) -> list[dict[str, Any]]:
        steps = config.get("steps")
        if isinstance(steps, list):
            return [dict(value) for value in steps if isinstance(value, dict)]
        if all(
            config.get(field)
            for field in ("username_selector", "password_selector", "submit_selector")
        ):
            return [
                {
                    "action": "fill",
                    "selector": config["username_selector"],
                    "value_from": "username",
                },
                {
                    "action": "fill",
                    "selector": config["password_selector"],
                    "value_from": "password",
                },
                {"action": "click", "selector": config["submit_selector"]},
            ]
        return []

    def _credential_form_ready(
        self, session: BrowserActSession, steps: list[dict[str, Any]]
    ) -> bool:
        selectors = [
            str(step.get("selector") or "")
            for step in steps
            if str(step.get("action") or "").lower() == "fill"
        ]
        if not selectors:
            return False
        try:
            return all(
                selector and session.page.locator(selector).count() > 0
                for selector in selectors
            )
        except Exception:
            return False

    def _wait_for_login_checkpoint(
        self,
        session: BrowserActSession,
        config: dict[str, Any],
        steps: list[dict[str, Any]],
        *,
        allow_credential_form: bool,
    ) -> tuple[str, str]:
        timeout_ms = int(config.get("login_completion_timeout_ms", 30_000))
        deadline = time.monotonic() + max(1_000, timeout_ms) / 1000.0
        last_state = "ready"
        last_reason = ""
        while time.monotonic() < deadline:
            if self._success(session, config):
                return "ready", ""
            if allow_credential_form and self._credential_form_ready(session, steps):
                return "credential_form", ""
            last_state, last_reason = self.detect_access_state(session)
            if last_state in {
                "waiting_for_human_verification",
                "login_failed",
                "library_no_permission",
                "rate_limited",
            }:
                return last_state, last_reason
            try:
                session.page.wait_for_timeout(250)
            except Exception as exc:
                return "login_failed", redact_exception_message(exc)
        if last_state == "login_required":
            return "login_required", last_reason
        return (
            "login_failed",
            (
                "institutional SSO did not reach a configured success condition "
                f"within {timeout_ms} ms"
            ),
        )

    def ensure_authenticated(
        self,
        session: BrowserActSession,
        account: AccountContext,
        *,
        verification_wait_seconds: int,
        verification_poll_seconds: int,
        stage: str = "institutional_login",
        target_host: str = "",
    ) -> tuple[str, str]:
        config = self.authentication_config(
            account, session=session, target_host=target_host
        )
        session.settle(float(config.get("initial_settle_seconds", 2.0)))
        reuse = bool(config.get("reuse_session", True))
        if reuse and (
            self._success(session, config)
            or self._reuse_authenticated_page(session, config)
        ):
            return "ready", ""
        session_probe = str(
            config.get("session_check_url") or config.get("entry_url") or ""
        )
        login_entry = str(
            config.get("login_url") or config.get("institution_entry_url") or ""
        )
        if session_probe and session_probe != login_entry:
            try:
                session.goto(
                    session_probe,
                    timeout_ms=int(config.get("navigation_timeout_ms", 60_000)),
                )
            except BrowserActError:
                # A slow publisher can miss DOMContentLoaded while still
                # rendering a usable page or a visible challenge. Inspect the
                # retained page instead of losing the evidence in a traceback.
                session.settle(float(config.get("navigation_error_settle_seconds", 2)))
            session.settle(float(config.get("session_check_settle_seconds", 2.0)))
            if reuse and self._success(session, config):
                return "ready", ""
            probe_status, probe_reason = self.detect_access_state(session)
            if probe_status in {
                "waiting_for_human_verification",
                "login_failed",
                "rate_limited",
            }:
                return probe_status, probe_reason
        steps = self._login_steps(config)
        entry = str(login_entry or config.get("entry_url") or "")
        if entry and session.page.url != entry:
            navigation_error = ""
            try:
                session.goto(
                    entry, timeout_ms=int(config.get("navigation_timeout_ms", 60_000))
                )
            except BrowserActError as exc:
                navigation_error = redact_exception_message(exc)
                session.settle(float(config.get("navigation_error_settle_seconds", 2)))
                if self._success(session, config):
                    return "ready", ""
                page_status, page_reason = self.detect_access_state(session)
                if page_status in {
                    "waiting_for_human_verification",
                    "login_required",
                    "library_no_permission",
                    "rate_limited",
                }:
                    return page_status, page_reason
                return (
                    "login_failed",
                    f"institutional login navigation was incomplete: {navigation_error}",
                )
            checkpoint, checkpoint_reason = self._wait_for_login_checkpoint(
                session,
                config,
                steps,
                allow_credential_form=True,
            )
            # An existing institution SSO session can complete the entire
            # federation round trip without presenting a credential form.
            if checkpoint == "ready" and config.get("reuse_session", True):
                return "ready", ""
            if checkpoint != "credential_form":
                if checkpoint == "waiting_for_human_verification":
                    return (
                        "waiting_for_human_verification",
                        checkpoint_reason
                        or "institutional login requires manual completion",
                    )
                return checkpoint, checkpoint_reason
        for index, step in enumerate(steps, 1):
            action = str(step.get("action") or "").lower()
            timeout = int(
                step.get("timeout_ms") or config.get("step_timeout_ms") or 20_000
            )
            optional = bool(step.get("optional", False))
            try:
                if action == "fill":
                    value = (
                        account.username
                        if step.get("value_from") == "username"
                        else account.password
                    )
                    if not value:
                        return (
                            "login_failed",
                            f"account-level {step.get('value_from')} is not configured",
                        )
                    session.page.locator(str(step["selector"])).fill(
                        value, timeout=timeout
                    )
                elif action == "click":
                    session.page.locator(str(step["selector"])).click(timeout=timeout)
                elif action == "press":
                    session.page.locator(str(step["selector"])).press(
                        str(step["key"]), timeout=timeout
                    )
                elif action == "wait_for":
                    session.page.locator(str(step["selector"])).wait_for(
                        timeout=timeout
                    )
                elif action == "wait_for_url":
                    session.page.wait_for_url(
                        f"**{step['contains']}**", timeout=timeout
                    )
                elif action == "sleep":
                    time.sleep(min(30.0, max(0.0, float(step.get("seconds", 1)))))
            except Exception as exc:
                if not optional:
                    return (
                        "login_failed",
                        (
                            f"login step {index} ({action}) failed: "
                            f"{redact_exception_message(exc)}"
                        ),
                    )
        if steps:
            status, reason = self._wait_for_login_checkpoint(
                session,
                config,
                steps,
                allow_credential_form=False,
            )
            if status != "ready":
                if status == "waiting_for_human_verification":
                    return (
                        "waiting_for_human_verification",
                        reason or "institutional login requires manual completion",
                    )
                return status, reason
        status, reason = self.detect_access_state(session)
        if status == "waiting_for_human_verification":
            return (
                "waiting_for_human_verification",
                (
                    f"{reason}; stop retrieval and pass the independent provider "
                    "session preflight after manual new-tab verification"
                ),
            )
        if status == "login_required":
            return "login_required", reason or "institutional login is required"
        if status == "ready" and not self._success(session, config):
            return (
                "login_failed",
                "configured institutional login success condition was not satisfied",
            )
        return status, reason

    def _page_links(self, session: BrowserActSession) -> dict[str, Any]:
        return session.page.evaluate(
            """() => ({
              title: document.querySelector('meta[name="citation_title"]')?.content ||
                     document.querySelector('meta[property="og:title"]')?.content ||
                     document.querySelector('h1')?.innerText || document.title || '',
              citationPdf: [...document.querySelectorAll('meta[name="citation_pdf_url"],meta[name="eprints.document_url"]')]
                .map(m => m.content).filter(Boolean),
              links: [...document.querySelectorAll('a[href]')].slice(0, 1200).map((a, index) => ({
                href: a.href || '',
                text: (a.innerText || a.getAttribute('aria-label') || a.title || '').trim().slice(0, 200),
                index
              }))
            })"""
        )

    def derived_pdf_candidates(self, doi: str, landing_url: str) -> list[str]:
        return [
            template.format(doi=normalize_doi(doi))
            for template in self.spec.pdf_templates
        ]

    def discover_pdf_candidates(
        self,
        session: BrowserActSession,
        doi: str,
        metadata: dict[str, Any] | None = None,
    ) -> list[str]:
        page = self._page_links(session)
        landing = session.page.url
        values = self.derived_pdf_candidates(doi, landing)
        values.extend(str(value) for value in page.get("citationPdf") or [])
        for link in page.get("links") or []:
            if not isinstance(link, dict):
                continue
            value = f"{link.get('href', '')} {link.get('text', '')}"
            if any(
                re.search(pattern, value, re.IGNORECASE)
                for pattern in self.spec.pdf_patterns
            ):
                values.append(str(link.get("href") or ""))
        trusted = self.spec.domains + self.spec.extra_download_domains
        result: list[str] = []
        for value in values:
            if value and value not in result and _host_allowed(value, landing, trusted):
                result.append(value)
        return result[:40]

    def discover_si(
        self, session: BrowserActSession, metadata: dict[str, Any] | None = None
    ) -> list[dict[str, str]]:
        page = self._page_links(session)
        landing = session.page.url
        trusted = self.spec.domains + self.spec.extra_download_domains
        result: list[dict[str, str]] = []
        for link in page.get("links") or []:
            if not isinstance(link, dict):
                continue
            url = str(link.get("href") or "")
            text = str(link.get("text") or "")
            combined = f"{url} {text}".lower()
            if not (
                any(signal in combined for signal in SI_TEXT_SIGNALS)
                or any(
                    re.search(pattern, combined, re.IGNORECASE)
                    for pattern in self.spec.si_patterns
                )
            ):
                continue
            if _host_allowed(url, landing, trusted) and all(
                item["url"] != url for item in result
            ):
                result.append({"url": url, "label": text})
        return result[:60]

    def _visible_pdf_tab(
        self,
        session: BrowserActSession,
        *,
        referer: str,
        metadata: dict[str, Any],
    ) -> dict[str, Any] | None:
        """Reuse a signed PDF tab created after manual publisher verification."""
        original = session.page
        for page in reversed(session.context.pages):
            url = str(page.url or "")
            lowered = url.lower()
            if not (
                ".pdf" in lowered
                or "pdf.sciencedirectassets.com" in lowered
                or any(
                    re.search(pattern, url, re.IGNORECASE)
                    for pattern in self.spec.pdf_patterns
                )
            ):
                continue
            if not self.matches_existing_pdf_page(page, metadata):
                continue
            try:
                response = session.fetch(url, referer=referer)
            except Exception:
                session.page = original
                continue
            content_type = str(response["headers"].get("content-type") or "")
            if (
                int(response["status"]) < 400
                and detect_file_type(response["body"], url, content_type) == "pdf"
            ):
                response["capture_method"] = "browseract_verified_pdf_tab"
                session.page = page
                return response
            session.page = original
        session.page = original
        return None

    def browser_pdf_fallback(
        self,
        session: BrowserActSession,
        *,
        candidate: str,
        referer: str,
    ) -> dict[str, Any] | None:
        """Provider hook for downloads that require a real browser gesture.

        Providers such as ScienceDirect override this hook when a publisher
        requires a browser gesture before the PDF response is emitted.
        """
        return None

    def browser_existing_pdf_page_fallback(
        self,
        session: BrowserActSession,
        *,
        page: Any,
        doi: str,
        metadata: dict[str, Any],
    ) -> dict[str, Any] | None:
        """Provider hook for a user-opened browser PDF viewer."""
        return None

    def matches_existing_pdf_page(self, page: Any, metadata: dict[str, Any]) -> bool:
        """Return true only when a viewer can be bound safely to this paper."""
        return False

    def acquire_pdf_candidate(
        self,
        session: BrowserActSession,
        *,
        candidate: str,
        referer: str,
    ) -> dict[str, Any]:
        response = session.fetch(candidate, referer=referer)
        if int(response.get("status") or 0) in {401, 403} and not session.public:
            browser_response = self.browser_pdf_fallback(
                session, candidate=candidate, referer=referer
            )
            if browser_response is not None:
                return browser_response
        content_type = str((response.get("headers") or {}).get("content-type") or "")
        if (
            int(response.get("status") or 0) < 400
            and detect_file_type(response.get("body") or b"", candidate, content_type)
            != "pdf"
        ):
            # IEEE and several other publishers open a Chromium PDF viewer
            # whose document bytes are not exposed as a normal response body.
            # Use the BrowserAct state index for the local download control and
            # accept only the newly emitted PDF file.
            viewer_response = session.capture_local_pdf_viewer_download(
                wait_seconds=float(
                    session.provider_config.get("local_download_wait_seconds", 30)
                )
            )
            if viewer_response is not None:
                return viewer_response
        return response

    def download_pdf(
        self,
        session: BrowserActSession,
        *,
        doi: str,
        metadata: dict[str, Any],
        destination: Path,
        access_route: str,
        account: AccountContext | None = None,
        verification_wait_seconds: int = 0,
        verification_poll_seconds: int = 5,
    ) -> ProviderResult:
        session.settle_for("download_settle_seconds", 2.0)
        landing = session.page.url
        institutional_evidence = (
            self.institutional_access_evidence(session, account)
            if account is not None and access_route != "public_browseract"
            else (False, "public context returned a verified publisher PDF")
        )
        failures: list[str] = []
        visible = self._visible_pdf_tab(session, referer=landing, metadata=metadata)
        candidates: list[tuple[str, dict[str, Any] | None]] = []
        if visible is not None:
            candidates.append((str(visible["url"]), visible))
        candidates.extend(
            (candidate, None)
            for candidate in self.discover_pdf_candidates(session, doi, metadata)
            if visible is None or candidate != str(visible["url"])
        )
        for candidate, preloaded in candidates:
            response = preloaded or self.acquire_pdf_candidate(
                session, candidate=candidate, referer=landing
            )
            status = int(response["status"])
            content_type = str(response["headers"].get("content-type") or "")
            payload = response["body"]
            if status == 429:
                return ProviderResult(
                    doi, self.name, "rate_limited", failure_reason="HTTP 429"
                )
            human_state: dict[str, Any] = {}
            if status in {401, 403} and not session.public:
                response_status, response_reason = self.detect_pdf_response_state(
                    response
                )
                page_status, page_reason = self.detect_access_state(session)
                if response_status != "ready":
                    page_status, page_reason = response_status, response_reason
                if page_status in {
                    "waiting_for_human_verification",
                    "login_required",
                    "login_failed",
                }:
                    # Main retrieval is intentionally non-interactive. Only
                    # explicit page evidence, rather than an API-only 403, opens
                    # the manual verification boundary.
                    return ProviderResult(
                        doi,
                        self.name,
                        (
                            "waiting_for_human_verification"
                            if page_status == "waiting_for_human_verification"
                            else page_status
                        ),
                        access_route=access_route,
                        source_page=landing,
                        pdf_url=candidate,
                        failure_reason=page_reason or f"HTTP {status}",
                        human_verification=(
                            {
                                "status": "preflight_human_verification_required",
                                "stage": "publisher_pdf_access",
                                "url": redacted_page_url(landing),
                                "detected_at": utc_now(),
                            }
                            if page_status == "waiting_for_human_verification"
                            else {}
                        ),
                    )
                if page_status in {"library_no_permission", "rate_limited"}:
                    return ProviderResult(
                        doi,
                        self.name,
                        page_status,
                        access_route=access_route,
                        source_page=landing,
                        pdf_url=candidate,
                        failure_reason=page_reason or f"HTTP {status}",
                    )
                failures.append(
                    f"HTTP {status} from direct PDF request; no explicit challenge was visible: {candidate}"
                )
                continue
            elif status in {401, 403}:
                failures.append(f"HTTP {status}: {candidate}")
                continue
            if detect_file_type(payload, candidate, content_type) != "pdf":
                failures.append(
                    f"non-PDF response ({content_type or 'unknown'}): {candidate}"
                )
                continue
            verification = validate_pdf_bytes(payload, doi, metadata)
            if not verification.valid:
                failures.append(verification.message)
                continue
            target = _write_without_overwriting_different_content(
                destination / "pdfs" / f"{safe_doi(doi)}.pdf", payload
            )
            institutional_verified = False
            evidence = "public context returned a verified publisher PDF"
            final_status = "publisher_open_access"
            final_route = access_route
            version_type = (
                "preprint"
                if normalize_doi(doi).startswith("10.48550/arxiv.")
                or (urlparse(landing).hostname or "").lower().endswith("arxiv.org")
                else "publisher_version"
            )
            if version_type == "preprint" and access_route == "public_browseract":
                final_status = "preprint_download"
            if access_route != "public_browseract" and account is not None:
                institutional_verified, evidence = institutional_evidence
                if institutional_verified:
                    final_status = "institutional_download"
                    final_route = "institutional_browseract"
                else:
                    final_status = "provider_browseract_download"
                    final_route = "provider_browseract_unclassified"
            return ProviderResult(
                doi=doi,
                provider=self.name,
                status=final_status,
                account_id=account.account_id if account else "",
                institution=account.institution if account else "",
                access_route=final_route,
                version_type=version_type,
                source_page=redacted_page_url(landing),
                pdf_url=redacted_page_url(str(response["url"])),
                pdf_path=str(target),
                pages=verification.pages,
                size_bytes=verification.size_bytes,
                sha256=verification.sha256,
                doi_verified=verification.doi_verified,
                bibliographic_match=verification.bibliographic_match,
                title_score=verification.title_score,
                human_verification=human_state,
                institutional_access_verified=institutional_verified,
                access_evidence=evidence,
            )
        status, reason = self.detect_access_state(session)
        if status == "ready":
            status = "pdf_verification_failed"
            reason = (
                "; ".join(failures)[:1200] or "publisher page exposed no verified PDF"
            )
        return ProviderResult(
            doi,
            self.name,
            status,
            access_route=access_route,
            source_page=landing,
            failure_reason=reason,
        )

    def download_si(
        self,
        session: BrowserActSession,
        *,
        doi: str,
        account: AccountContext | None,
        destination: Path,
        main_pdf: str,
        institutional: bool,
    ) -> dict[str, Any]:
        candidates = self.discover_si(session)
        root = destination / "si" / safe_doi(doi)
        files: list[dict[str, Any]] = []
        failures: list[dict[str, str]] = []
        for index, candidate in enumerate(candidates, 1):
            response = session.fetch(candidate["url"], referer=session.page.url)
            payload = response["body"]
            content_type = str(response["headers"].get("content-type") or "")
            disposition = str(response["headers"].get("content-disposition") or "")
            detected = detect_file_type(payload, candidate["url"], content_type)
            if (
                int(response["status"]) >= 400
                or detected in {"html", "invalid"}
                or not payload
            ):
                failures.append(
                    {
                        "url": candidate["url"],
                        "reason": f"HTTP {response['status']} or {detected}",
                    }
                )
                continue
            raw_name = Path(urlparse(str(response["url"])).path).name
            ext_map = {
                "pdf": ".pdf",
                "xlsx": ".xlsx",
                "docx": ".docx",
                "zip": ".zip",
                "json": ".json",
                "xml": ".xml",
                "text": ".txt",
            }
            name = _safe_name(
                raw_name, f"supplementary_{index:02d}{ext_map.get(detected, '.bin')}"
            )
            if "." not in name and detected in ext_map:
                name += ext_map[detected]
            root.mkdir(parents=True, exist_ok=True)
            target = _write_without_overwriting_different_content(root / name, payload)
            files.append(
                {
                    "doi": doi,
                    "provider": self.name,
                    "account_id": account.account_id if account else "",
                    "institution": account.institution if account else "",
                    "main_pdf_path": main_pdf,
                    "source_page": redacted_page_url(session.page.url),
                    "original_url": redacted_page_url(candidate["url"]),
                    "final_url": redacted_page_url(response["url"]),
                    "filename": name,
                    "path": str(target),
                    "mime_type": content_type,
                    "content_disposition": disposition,
                    "detected_type": detected,
                    "bytes": len(payload),
                    "sha256": hashlib.sha256(payload).hexdigest(),
                    "download_status": "downloaded",
                    "downloaded_at": utc_now(),
                    "institutional_access": institutional,
                    "failure_reason": "",
                }
            )
        status = "si_not_found"
        if files and failures:
            status = "si_partial"
        elif files:
            status = "si_complete"
        manifest = {
            "doi": doi,
            "provider": self.name,
            "account_id": account.account_id if account else "",
            "institution": account.institution if account else "",
            "main_pdf_path": main_pdf,
            "status": status,
            "found": len(candidates),
            "downloaded": len(files),
            "files": files,
            "failures": failures,
        }
        atomic_json(root / "manifest.json", manifest)
        manifest["manifest_path"] = str(root / "manifest.json")
        return manifest
