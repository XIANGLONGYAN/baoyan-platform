from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .browser_act_session import BrowserActError, BrowserActSession
from .ftqq import append_notification_log, ftqq_settings, send_ftqq
from .manifest import utc_now
from .security import redact_url

EXPLICIT_TEXT_SIGNALS = (
    "are you a robot",
    "are you human",
    "verify you are human",
    "verify that you are human",
    "please verify you are a human",
    "human verification",
    "complete the security check",
    "performing security verification",
    "checking your browser",
    "just a moment",
    "checking if the site connection is secure",
    "enable javascript and cookies to continue",
    "attention required",
    "unusual traffic",
    "press and hold",
    "机器人验证",
    "人机验证",
    "安全验证",
    "滑块验证",
    "验证码",
    "请完成验证",
    "请验证您是真人",
    "确认您不是机器人",
)
TECHNICAL_CHALLENGE_SIGNALS = (
    "captcha",
    "recaptcha",
    "hcaptcha",
    "turnstile",
    "cf-turnstile",
)
EXPLICIT_URL_SIGNALS = (
    "__cf_chl",
    "cf_chl_",
    "/cdn-cgi/challenge-platform/",
    "challenges.cloudflare.com/turnstile",
    "hcaptcha.com/captcha",
    "recaptcha/api",
    "/captcha",
    "/challenge",
)
BOT_BLOCK_SIGNALS = (
    "access denied",
    "request blocked",
    "automated requests",
    "bot detection",
    "bot protection",
    "temporarily blocked",
    "reference error",
    "被阻止",
    "访问异常",
    "请求异常",
)
ARTICLE_MARKERS = (
    "citation_title",
    "citation_doi",
    "article-title",
    "document-title",
    "full-text",
    "view pdf",
    "download pdf",
    "abstract",
)


@dataclass(frozen=True)
class ChallengeAssessment:
    detected: bool
    score: int
    reason: str
    evidence: tuple[str, ...] = ()
    probable_transport_failure: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def assess_human_verification(
    snapshot: dict[str, Any],
    *,
    http_status: int | None = None,
    expected_detail: bool = False,
    expected_pdf: bool = False,
) -> ChallengeAssessment:
    title = str(snapshot.get("title") or "")
    text = str(snapshot.get("text") or "")
    url = str(snapshot.get("url") or "")
    frames = snapshot.get("frames") or []
    challenge_elements = snapshot.get("challenge_elements") or []
    frame_text = " ".join(
        str(value.get("text") or "")
        for value in frames
        if isinstance(value, dict) and value.get("visible") is True
    )
    frame_urls = " ".join(
        str(value.get("url") or "")
        for value in frames
        if isinstance(value, dict) and value.get("visible") is True
    )
    primary = f"{title}\n{text}".lower()
    combined = f"{primary}\n{frame_text.lower()}"
    lowered_url = f"{url}\n{frame_urls}".lower()
    evidence: list[str] = []
    score = 0

    visible_challenge_elements = [
        value
        for value in challenge_elements
        if isinstance(value, dict) and value.get("visible") is True
    ]
    if visible_challenge_elements:
        score += 6
        selectors = sorted(
            {
                str(value.get("selector") or "challenge")
                for value in visible_challenge_elements
            }
        )
        evidence.append(f"visible_challenge_element:{','.join(selectors[:4])}")

    explicit = sorted({value for value in EXPLICIT_TEXT_SIGNALS if value in combined})
    if explicit:
        score += 6
        evidence.append(f"visible_challenge_text:{','.join(explicit[:4])}")
    technical = sorted(
        {value for value in TECHNICAL_CHALLENGE_SIGNALS if value in combined}
    )
    if technical:
        # A paper can discuss CAPTCHA or bots. Treat a bare technical word as a
        # strong page challenge only on a short/interstitial page; visible
        # widgets and challenge URLs are scored independently above.
        score += 5 if len(text.strip()) < 5000 else 1
        evidence.append(f"challenge_technical_text:{','.join(technical[:4])}")
    url_hits = sorted({value for value in EXPLICIT_URL_SIGNALS if value in lowered_url})
    if url_hits:
        score += 5
        evidence.append(f"challenge_url:{','.join(url_hits[:3])}")
    bot_hits = sorted({value for value in BOT_BLOCK_SIGNALS if value in combined})
    if bot_hits:
        score += 3
        evidence.append(f"bot_block_text:{','.join(bot_hits[:3])}")
    if http_status in {401, 403}:
        score += 1
        evidence.append(f"http_status:{http_status}")
    if http_status == 429:
        return ChallengeAssessment(
            False, 0, "explicit publisher rate limit", ("http_status:429",)
        )
    if http_status == 404:
        return ChallengeAssessment(False, 0, "resource not found", ("http_status:404",))

    content_probe = combined[:80_000]
    has_article = any(marker in content_probe for marker in ARTICLE_MARKERS)
    content_length = len(text.strip())
    expected_missing = (expected_detail or expected_pdf) and not has_article
    if expected_missing and content_length < 1200 and http_status in {401, 403, 503}:
        score += 2
        evidence.append("expected_content_missing_on_block_status")

    # Hidden reCAPTCHA assets are common on normal publisher pages. They never
    # trigger a handoff unless the iframe is visible or another primary signal
    # corroborates it. Conversely, merely missing a PDF is an access/content
    # state, not proof of CAPTCHA.
    detected = score >= 5
    if detected:
        reason = "human verification or bot challenge is visibly blocking the page"
    elif expected_missing and http_status in {401, 403, 503}:
        reason = (
            "expected content is unavailable, but challenge evidence is inconclusive"
        )
    elif expected_pdf and not has_article:
        reason = "PDF was not captured and no explicit challenge was found"
    else:
        reason = "no current human-verification evidence"
    return ChallengeAssessment(
        detected,
        score,
        reason,
        tuple(evidence),
        probable_transport_failure=bool(expected_missing and not detected),
    )


@dataclass
class HumanVerificationResult:
    status: str
    detected: bool
    solve_attempted: bool = False
    solve_succeeded: bool = False
    solve_task_id: str = ""
    remote_assist_started: bool = False
    assist_url: str = ""
    assist_id: str = ""
    notification_sent: bool = False
    notification_error: str = ""
    current_url: str = ""
    reason: str = ""
    evidence: list[str] = field(default_factory=list)
    created_at: str = field(default_factory=utc_now)

    def to_dict(self, *, redact_assist_url: bool = False) -> dict[str, Any]:
        value = asdict(self)
        if redact_assist_url and value.get("assist_url"):
            value["assist_url"] = "[REDACTED_REMOTE_ASSIST_URL]"
        return value


def _assist_fingerprint(url: str) -> str:
    return hashlib.sha256(url.encode("utf-8")).hexdigest()[:16] if url else ""


def handle_human_verification(
    *,
    session: BrowserActSession,
    config: dict[str, Any],
    state_dir: Path,
    account_id: str,
    institution: str,
    provider: str,
    doi: str,
    stage: str,
    assessment: ChallengeAssessment,
    force_remote_assist: bool = False,
) -> HumanVerificationResult:
    if not assessment.detected and not force_remote_assist:
        return HumanVerificationResult(
            status="no_human_verification",
            detected=False,
            reason=assessment.reason,
            evidence=list(assessment.evidence),
        )
    result = HumanVerificationResult(
        status="solving_captcha",
        detected=assessment.detected,
        solve_attempted=True,
        reason=assessment.reason,
        evidence=list(assessment.evidence),
    )
    try:
        current_page = redact_url(session.page.url)
    except (AttributeError, BrowserActError):
        current_page = ""
    result.current_url = current_page
    try:
        solved = session.solve_captcha()
        result.solve_succeeded = bool(solved.get("solved"))
        result.solve_task_id = str(solved.get("task_id") or "")
    except BrowserActError as exc:
        result.notification_error = f"solve-captcha: {type(exc).__name__}: {exc}"[:1000]

    if result.solve_succeeded and not force_remote_assist:
        try:
            session.settle(
                float(session.provider_config.get("captcha_post_solve_wait_seconds", 5))
            )
            remaining = assess_human_verification(session.snapshot())
            if remaining.detected:
                result.solve_succeeded = False
                result.evidence.extend(
                    value
                    for value in remaining.evidence
                    if value not in result.evidence
                )
        except (AttributeError, BrowserActError):
            # The solver's explicit success remains authoritative when a
            # post-solve snapshot is temporarily unavailable.
            pass
    if result.solve_succeeded and not force_remote_assist:
        result.status = "captcha_solved"
        append_notification_log(
            state_dir / "logs" / "human-verification.jsonl",
            {
                "doi": doi,
                "provider": provider,
                "account_id": account_id,
                "institution": institution,
                "stage": stage,
                **result.to_dict(redact_assist_url=True),
            },
        )
        return result

    objective = (
        f"Complete the publisher verification for DOI {doi or '<test>'} on {provider}. "
        "Keep the current tab open and stop after the article/PDF page is accessible."
    )
    try:
        assist = session.remote_assist(objective)
        result.remote_assist_started = True
        result.assist_url = str(assist.get("assist_url") or "")
        result.assist_id = str(assist.get("assist_id") or "")
        result.status = "waiting_for_human_verification"
    except BrowserActError as exc:
        result.status = "remote_assist_failed"
        result.notification_error = f"remote-assist: {type(exc).__name__}: {exc}"[:1000]

    if result.assist_url:
        message = "\n".join(
            [
                f"DOI: {doi or '<test>'}",
                f"Provider: {provider}",
                f"Stage: {stage}",
                f"Account: {account_id}",
                f"Institution: {institution}",
                f"Page: {current_page or '<unavailable>'}",
                "请打开下面的 BrowserAct 远程协助地址，完成验证后回到任务继续：",
                result.assist_url,
            ]
        )
        notification = send_ftqq(
            ftqq_settings(config),
            title=f"paper-scraper 需要人工验证：{provider}",
            description=message,
        )
        result.notification_sent = notification.sent
        if notification.error:
            result.notification_error = (
                f"{result.notification_error}; {notification.error}".strip("; ")
            )

    append_notification_log(
        state_dir / "logs" / "human-verification.jsonl",
        {
            "doi": doi,
            "provider": provider,
            "account_id": account_id,
            "institution": institution,
            "stage": stage,
            "assist_url_fingerprint": _assist_fingerprint(result.assist_url),
            **result.to_dict(redact_assist_url=True),
        },
    )
    return result
