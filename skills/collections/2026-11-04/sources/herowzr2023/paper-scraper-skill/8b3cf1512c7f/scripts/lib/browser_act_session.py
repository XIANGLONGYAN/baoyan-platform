from __future__ import annotations

"""BrowserAct-only browser transport used by every publisher provider.

The module deliberately keeps browser control behind the ``browser-act`` CLI.
Normal HTTP clients are used only for metadata APIs; publisher navigation,
authentication, clicks, tabs, cookies, challenges, and file response capture all
flow through BrowserAct.
"""

import base64
import json
import os
import re
import secrets
import shutil
import subprocess
import time
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .account_context import AccountContext
from .config import ConfigError, load_config
from .security import redact_url

PROVIDER_HOME = {
    "sciencedirect": "https://www.sciencedirect.com",
    "springer": "https://link.springer.com",
    "ieee": "https://ieeexplore.ieee.org",
    "wiley": "https://onlinelibrary.wiley.com",
    "cnki": "https://www.cnki.net",
    "informs": "https://pubsonline.informs.org",
    "generic": "https://doi.org",
    "public": "https://doi.org",
}
_INSTITUTIONAL_SESSION_CACHE: dict[str, BrowserActSession] = {}


class BrowserActError(RuntimeError):
    pass


class BrowserActLockdownError(BrowserActError):
    """Raised if code tries to automate a session after remote assistance."""


class BrowserActHumanVerificationPending(BrowserActError):
    """A BrowserAct remote-assist handoff owns the current page."""

    status = "waiting_for_human_verification"

    def __init__(self, session: BrowserActSession, stage: str, result: Any):
        super().__init__(
            "human verification is pending for "
            f"{session.challenge_provider or session.provider} at stage {stage}"
        )
        self.session = session
        self.stage = stage
        self.result = result
        value = getattr(result, "to_dict", lambda **_: {})()
        self.current_url = str(value.get("current_url") or "")


def find_browser_act(configured: str | None = None) -> Path:
    candidates: list[Path] = []
    if configured:
        candidates.append(Path(os.path.expandvars(os.path.expanduser(configured))))
    env_value = os.environ.get("BROWSER_ACT_CLI")
    if env_value:
        candidates.append(Path(os.path.expandvars(os.path.expanduser(env_value))))
    found = shutil.which("browser-act")
    if found:
        candidates.append(Path(found))
    if os.name == "nt" and os.environ.get("APPDATA"):
        candidates.append(
            Path(os.environ["APPDATA"])
            / "uv"
            / "tools"
            / "browser-act-cli"
            / "Scripts"
            / "browser-act.exe"
        )
    else:
        candidates.append(Path.home() / ".local" / "bin" / "browser-act")
    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()
    raise ConfigError(
        "BrowserAct CLI was not found. Install browser-act-cli or configure "
        "settings.browseract_executable/BROWSER_ACT_CLI."
    )


def _safe_session_name(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", value).strip(".-")
    return (cleaned or "paper-scraper")[:80]


def _json_from_stdout(stdout: str) -> dict[str, Any]:
    text = stdout.strip()
    if not text:
        return {"ok": True}
    try:
        value = json.loads(text)
    except json.JSONDecodeError as exc:
        # Some CLI versions can prepend a diagnostic line. Select the final
        # complete JSON object rather than accepting arbitrary text as success.
        start = text.find("{")
        if start >= 0:
            try:
                value = json.loads(text[start:])
            except json.JSONDecodeError:
                raise BrowserActError(
                    f"BrowserAct returned invalid JSON: {text[:500]}"
                ) from exc
        else:
            raise BrowserActError(
                f"BrowserAct returned invalid JSON: {text[:500]}"
            ) from exc
    if not isinstance(value, dict):
        raise BrowserActError("BrowserAct returned a non-object JSON response")
    return value


@dataclass
class BrowserActCommandRunner:
    executable: Path
    session_name: str
    timeout_seconds: float = 120.0
    command_log: Path | None = None
    locked_down: bool = False
    pending_handoff: BrowserActHumanVerificationPending | None = None

    def _write_log(
        self, command: list[str], result: dict[str, Any] | None, error: str = ""
    ) -> None:
        if not self.command_log:
            return
        self.command_log.parent.mkdir(parents=True, exist_ok=True)
        safe_command = [
            redact_url(value) if value.startswith(("http://", "https://")) else value
            for value in command
        ]
        record = {
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "session": self.session_name,
            "command": safe_command,
            "ok": bool(result and result.get("ok", True)) if not error else False,
            "error": error[:1000],
        }
        with self.command_log.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")

    def run(
        self,
        *args: str,
        timeout_seconds: float | None = None,
        allow_during_lockdown: bool = False,
    ) -> dict[str, Any]:
        if self.locked_down and not allow_during_lockdown:
            if self.pending_handoff is not None:
                raise self.pending_handoff
            raise BrowserActLockdownError(
                "BrowserAct session is reserved for remote assistance; wait for the user"
            )
        command = [
            str(self.executable),
            "--format",
            "json",
            "--session",
            self.session_name,
            *[str(value) for value in args],
        ]
        try:
            completed = subprocess.run(
                command,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout_seconds or self.timeout_seconds,
                check=False,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            self._write_log(list(args), None, str(exc))
            raise BrowserActError(
                f"BrowserAct command failed: {type(exc).__name__}: {exc}"
            ) from exc
        try:
            result = _json_from_stdout(completed.stdout)
        except BrowserActError as exc:
            self._write_log(list(args), None, str(exc))
            raise
        if completed.returncode != 0 or result.get("ok") is False:
            message = str(
                result.get("message")
                or result.get("error")
                or completed.stderr
                or f"exit {completed.returncode}"
            )
            self._write_log(list(args), result, message)
            raise BrowserActError(
                f"BrowserAct {args[0] if args else 'command'}: {message[:1000]}"
            )
        self._write_log(list(args), result)
        return result


class BrowserActLocator:
    def __init__(
        self,
        page: BrowserActPage,
        selector: str,
        *,
        scopes: tuple[str, ...] = (),
        index: int | None = None,
    ) -> None:
        self.page = page
        self.selector = selector
        self.scopes = scopes
        self.index = index

    @property
    def first(self) -> BrowserActLocator:
        return self.nth(0)

    def nth(self, index: int) -> BrowserActLocator:
        return BrowserActLocator(
            self.page, self.selector, scopes=self.scopes, index=int(index)
        )

    def _indexed_selector(self) -> str:
        if self.index is None:
            return self.selector
        # CSS nth-of-type is not equivalent to locator.nth(). Use an eval path
        # for indexed inspection and interaction.
        return self.selector

    def _scope_args(self) -> list[str]:
        result: list[str] = []
        for scope in self.scopes:
            result.extend(["--scope", scope])
        return result

    def count(self) -> int:
        value = self.page.evaluate(
            "(s) => document.querySelectorAll(s).length", self.selector
        )
        try:
            return int(value)
        except (TypeError, ValueError):
            return 0

    def is_visible(self) -> bool:
        index = self.index or 0
        value = self.page.evaluate(
            """(v) => { const e=document.querySelectorAll(v.selector)[v.index];
            if(!e) return false; const r=e.getBoundingClientRect();
            const s=getComputedStyle(e); return r.width>0 && r.height>0 &&
            s.visibility!=='hidden' && s.display!=='none'; }""",
            {"selector": self.selector, "index": index},
        )
        return bool(value)

    def get_attribute(self, name: str) -> str | None:
        index = self.index or 0
        value = self.page.evaluate(
            """(v) => document.querySelectorAll(v.selector)[v.index]?.getAttribute(v.name) ?? null""",
            {"selector": self.selector, "index": index, "name": name},
        )
        return None if value is None else str(value)

    def inner_text(self, timeout: int = 3000) -> str:
        self.wait_for(timeout=timeout)
        index = self.index or 0
        value = self.page.evaluate(
            """(v) => document.querySelectorAll(v.selector)[v.index]?.innerText ?? ''""",
            {"selector": self.selector, "index": index},
        )
        return str(value or "")

    def click(self, timeout: int = 30_000) -> None:
        self.page.session.guard_human_verification(stage="before_click")
        self.page.session.pace_page_action()
        if self.index not in (None, 0):
            self.page.evaluate(
                """(v) => { const e=document.querySelectorAll(v.selector)[v.index];
                if(!e) throw new Error('selector not found'); e.click(); return true; }""",
                {"selector": self.selector, "index": self.index},
            )
            self.page.session.after_page_action(stage="after_click")
            return
        self.page._activate()
        self.page.session.runner.run(
            "click",
            "--selector",
            self._indexed_selector(),
            *self._scope_args(),
            timeout_seconds=max(5.0, timeout / 1000 + 5),
        )
        self.page.session.after_page_action(stage="after_click")

    def fill(self, value: str, timeout: int = 30_000) -> None:
        self.page.session.guard_human_verification(stage="before_input")
        self.page.session.pace_page_action()
        self.page._activate()
        self.page.session.runner.run(
            "input",
            "--selector",
            self.selector,
            "--text",
            value,
            "--mode",
            "fill",
            *self._scope_args(),
            timeout_seconds=max(5.0, timeout / 1000 + 5),
        )
        self.page.session.after_page_action(stage="after_input")

    def press(self, key: str, timeout: int = 30_000) -> None:
        del timeout
        self.click()
        self.page.session.guard_human_verification(stage="before_keypress")
        self.page.session.pace_page_action()
        self.page.session.runner.run("keys", key)
        self.page.session.after_page_action(stage="after_keypress")

    def wait_for(self, state: str = "visible", timeout: int = 30_000) -> None:
        self.page._activate()
        self.page.session.runner.run(
            "wait",
            "selector",
            "--selector",
            self.selector,
            "--state",
            state,
            "--timeout",
            str(timeout),
            *self._scope_args(),
            timeout_seconds=max(5.0, timeout / 1000 + 5),
        )
        self.page.session.guard_human_verification(stage="after_selector_wait")


class BrowserActFrame:
    def __init__(self, page: BrowserActPage, data: dict[str, Any]) -> None:
        self.page = page
        self.url = str(data.get("url") or "")
        self.selector = str(data.get("selector") or "iframe")
        self.visible = bool(data.get("visible"))
        self.text = str(data.get("text") or "")

    def locator(self, selector: str) -> BrowserActLocator:
        return BrowserActLocator(
            self.page, selector, scopes=(f"frame:{self.selector}",)
        )


class BrowserActPage:
    def __init__(self, session: BrowserActSession, tab_id: str = "") -> None:
        self.session = session
        self.tab_id = tab_id

    def _activate(self) -> None:
        if self.tab_id:
            current = self.session.active_tab_id
            if current != self.tab_id:
                self.session.runner.run("tab", "switch", self.tab_id)
                self.session.active_tab_id = self.tab_id

    @property
    def url(self) -> str:
        self._activate()
        return str(self.session.runner.run("state").get("url") or "")

    def title(self) -> str:
        self._activate()
        return str(self.session.runner.run("get", "title").get("title") or "")

    def goto(
        self, url: str, wait_until: str = "domcontentloaded", timeout: int = 60_000
    ) -> dict[str, Any]:
        del wait_until
        self.session.guard_human_verification(stage="before_navigation")
        self.session.pace_page_action()
        self._activate()
        result = self.session.runner.run(
            "navigate", url, timeout_seconds=max(10.0, timeout / 1000 + 10)
        )
        self.session.active_tab_id = ""
        self.session.after_page_action(stage="after_navigation", expected_detail=True)
        return result

    def locator(self, selector: str) -> BrowserActLocator:
        return BrowserActLocator(self, selector)

    def evaluate(self, script: str, arg: Any = None) -> Any:
        self._activate()
        wrapped = script.strip()
        if arg is not None:
            encoded = json.dumps(arg, ensure_ascii=False)
            wrapped = f"({script})({encoded})"
        elif "=>" in wrapped or wrapped.startswith("function"):
            wrapped = f"({script})()"
        # browser-act accepts the script as one positional argv value. Keeping
        # it out of a shell avoids quoting and injection problems.
        result = self.session.runner.run("eval", wrapped, timeout_seconds=60)
        return result.get("result")

    def wait_for_timeout(self, milliseconds: int) -> None:
        time.sleep(max(0, milliseconds) / 1000)

    def wait_for_load_state(
        self, state: str = "domcontentloaded", timeout: int = 30_000
    ) -> None:
        del state
        self._activate()
        self.session.runner.run(
            "wait",
            "stable",
            "--timeout",
            str(timeout),
            timeout_seconds=timeout / 1000 + 5,
        )
        self.session.guard_human_verification(stage="after_page_wait")

    def wait_for_url(self, value: str, timeout: int = 30_000) -> None:
        escaped = json.dumps(str(value))
        self._activate()
        self.session.runner.run(
            "wait",
            "stable",
            "--timeout",
            str(timeout),
            "--fn",
            f"() => location.href.includes({escaped})",
            timeout_seconds=timeout / 1000 + 5,
        )
        self.session.guard_human_verification(stage="after_url_wait")

    @property
    def frames(self) -> list[BrowserActFrame]:
        values = self.evaluate(
            """() => [...document.querySelectorAll('iframe')].map((f,i)=>({
              url:f.src||'', selector:f.id ? `iframe#${CSS.escape(f.id)}` :
                (f.name ? `iframe[name=${JSON.stringify(f.name)}]` : `iframe:nth-of-type(${i+1})`),
              visible:!!(f.offsetWidth||f.offsetHeight||f.getClientRects().length),
              text:(f.title||f.getAttribute('aria-label')||'').slice(0,500)
            }))"""
        )
        return [
            BrowserActFrame(self, value)
            for value in (values or [])
            if isinstance(value, dict)
        ]

    def is_closed(self) -> bool:
        if not self.tab_id:
            return False
        return all(page.tab_id != self.tab_id for page in self.session.context.pages)

    def close(self) -> None:
        if self.tab_id:
            self.session.runner.run("tab", "close", self.tab_id)


class BrowserActContext:
    def __init__(self, session: BrowserActSession) -> None:
        self.session = session

    @property
    def pages(self) -> list[BrowserActPage]:
        result = self.session.runner.run("tab", "list")
        pages: list[BrowserActPage] = []
        for value in result.get("tabs") or []:
            if not isinstance(value, dict):
                continue
            page = BrowserActPage(self.session, str(value.get("tab_id") or ""))
            pages.append(page)
            if value.get("active"):
                self.session.active_tab_id = page.tab_id
        return pages

    def new_page(self) -> BrowserActPage:
        before = {page.tab_id for page in self.pages}
        self.session.runner.run("navigate", "about:blank", "--new-tab")
        after = self.pages
        page = next((value for value in after if value.tab_id not in before), after[-1])
        self.session.active_tab_id = page.tab_id
        return page

    def cookies(self) -> list[dict[str, Any]]:
        result = self.session.runner.run("cookies", "get")
        return [
            value for value in result.get("cookies") or [] if isinstance(value, dict)
        ]


@dataclass
class BrowserActDownloadCapture:
    session: BrowserActSession
    initial_ids: set[str] = field(default_factory=set)
    navigation_error: str = ""

    def navigate(self, url: str, *, timeout_ms: int = 90_000) -> None:
        try:
            self.session.page.goto(url, timeout=timeout_ms)
            self.session.settle_for("download_settle_seconds", 2.0)
        except BrowserActError as exc:  # captured and classified by the caller
            self.navigation_error = str(exc)

    def payload(self) -> dict[str, Any] | None:
        return self.session.captured_response(exclude_ids=self.initial_ids)

    def close(self) -> None:
        return None


@dataclass
class BrowserActSession:
    provider: str
    browser_id: str
    runner: BrowserActCommandRunner
    public: bool = False
    provider_config: dict[str, Any] = field(default_factory=dict)
    runtime_config: dict[str, Any] = field(default_factory=dict)
    state_dir: Path = field(default_factory=Path)
    account_id: str = ""
    institution: str = ""
    current_doi: str = ""
    current_stage: str = "browseract"
    challenge_provider: str = ""
    active_tab_id: str = ""
    opened: bool = False
    last_human_verification: dict[str, Any] = field(default_factory=dict)
    _guarding_human_verification: bool = False
    _last_page_action_at: float = 0.0

    def __post_init__(self) -> None:
        self.context = BrowserActContext(self)
        self.page = BrowserActPage(self)

    @property
    def locked_down(self) -> bool:
        return self.runner.locked_down

    def open(self, url: str, *, headed: bool = True) -> None:
        args = ["browser", "open", self.browser_id, url]
        if headed:
            args.append("--headed")
        self.runner.run(*args, timeout_seconds=180)
        self.opened = True
        pages = self.context.pages
        if pages:
            self.page = next(
                (page for page in pages if page.tab_id == self.active_tab_id), pages[-1]
            )
        self.guard_human_verification(stage="after_browser_open")

    def goto(self, url: str, *, timeout_ms: int = 60_000) -> dict[str, Any]:
        return self.page.goto(url, timeout=timeout_ms)

    def set_task_context(
        self, *, doi: str = "", stage: str = "", provider: str = ""
    ) -> None:
        if doi:
            self.current_doi = str(doi)
        if stage:
            self.current_stage = str(stage)
        if provider:
            self.challenge_provider = str(provider)

    def _settings(self) -> dict[str, Any]:
        value = self.runtime_config.get("settings") or {}
        return value if isinstance(value, dict) else {}

    def pace_page_action(self) -> float:
        settings = self._settings()
        low = float(
            self.provider_config.get(
                "page_action_min_interval_seconds",
                settings.get("page_action_min_interval_seconds", 1.0),
            )
        )
        high = float(
            self.provider_config.get(
                "page_action_max_interval_seconds",
                settings.get("page_action_max_interval_seconds", max(low, 2.0)),
            )
        )
        low = max(0.0, low)
        high = max(low, high)
        span_ms = max(0, round((high - low) * 1000))
        target = low + (secrets.randbelow(span_ms + 1) / 1000 if span_ms else 0.0)
        now = time.monotonic()
        remaining = max(0.0, target - (now - self._last_page_action_at))
        if self._last_page_action_at and remaining:
            time.sleep(remaining)
            now = time.monotonic()
        self._last_page_action_at = now
        return remaining

    def after_page_action(
        self,
        *,
        stage: str,
        expected_detail: bool = False,
        expected_pdf: bool = False,
    ) -> None:
        settle_seconds = float(self.provider_config.get("action_settle_seconds", 1.0))
        self.settle(settle_seconds)
        self.guard_human_verification(
            stage=stage,
            expected_detail=expected_detail,
            expected_pdf=expected_pdf,
        )

    def guard_human_verification(
        self,
        *,
        stage: str = "",
        expected_detail: bool = False,
        expected_pdf: bool = False,
        http_status: int | None = None,
    ) -> Any | None:
        """Run the same challenge policy at every page-changing checkpoint."""

        if self._guarding_human_verification:
            return None
        if self.locked_down:
            raise BrowserActLockdownError(
                "BrowserAct session remains reserved for remote assistance"
            )
        self._guarding_human_verification = True
        try:
            from .human_verification import (
                assess_human_verification,
                handle_human_verification,
            )

            assessment = assess_human_verification(
                self.snapshot(),
                http_status=http_status,
                expected_detail=expected_detail,
                expected_pdf=expected_pdf,
            )
            if not assessment.detected:
                return None
            effective_stage = stage or self.current_stage
            result = handle_human_verification(
                session=self,
                config=self.runtime_config,
                state_dir=self.state_dir,
                account_id=self.account_id,
                institution=self.institution,
                provider=self.challenge_provider or self.provider,
                doi=self.current_doi,
                stage=effective_stage,
                assessment=assessment,
            )
            self.last_human_verification = result.to_dict(redact_assist_url=True)
            if result.remote_assist_started:
                pending = BrowserActHumanVerificationPending(
                    self, effective_stage, result
                )
                self.runner.pending_handoff = pending
                raise pending
            if result.solve_succeeded:
                pause = float(
                    self.provider_config.get(
                        "post_verification_pause_seconds",
                        self._settings().get("post_verification_pause_seconds", 3.0),
                    )
                )
                time.sleep(max(0.0, min(pause, 30.0)))
            return result
        finally:
            self._guarding_human_verification = False

    def snapshot(self, page: BrowserActPage | None = None) -> dict[str, Any]:
        page = page or self.page
        page._activate()
        state = self.runner.run("state")
        dom_probe = self.runner.run(
            "eval",
            """(() => { const selectors = [
              'iframe[src*="recaptcha"]','iframe[src*="hcaptcha"]',
              'iframe[src*="turnstile"]','.cf-turnstile','[data-sitekey]',
              '#challenge-running','#challenge-stage','form[action*="challenge"]'
            ]; return {
              bodyText: document.body?.innerText?.slice(0, 32000) || '',
              frames: [...document.querySelectorAll('iframe')].map(f => ({
                url:f.src||'', text:(f.title||f.getAttribute('aria-label')||'').slice(0,500),
                visible:!!(f.offsetWidth||f.offsetHeight||f.getClientRects().length)
              })),
              challengeElements: selectors.flatMap(selector => [...document.querySelectorAll(selector)]
                .filter(e => !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length))
                .map(e => ({selector, url:e.src || e.action || '', visible:true})))
            };
            })()""",
        ).get("result")
        dom_probe = dom_probe if isinstance(dom_probe, dict) else {}
        return {
            "title": str(state.get("title") or ""),
            "url": str(state.get("url") or ""),
            "text": (
                f"{state.get('text') or ''!s}\n{dom_probe.get('bodyText') or ''!s}"
            )[:48_000],
            "frames": (
                dom_probe.get("frames")
                if isinstance(dom_probe.get("frames"), list)
                else []
            ),
            "challenge_elements": (
                dom_probe.get("challengeElements")
                if isinstance(dom_probe.get("challengeElements"), list)
                else []
            ),
        }

    def settle(self, seconds: float = 3.0) -> None:
        delay = max(0.0, min(float(seconds), 30.0))
        try:
            self.runner.run(
                "wait",
                "stable",
                "--timeout",
                str(max(1000, int(delay * 1000))),
                timeout_seconds=delay + 5,
            )
        except BrowserActError:
            time.sleep(delay)

    def settle_for(self, key: str, default: float) -> None:
        self.settle(float(self.provider_config.get(key, default)))

    def request_json(self, url: str, *, timeout_ms: int = 30_000) -> dict[str, Any]:
        # Metadata discovery is not a browser operation. Publisher content is
        # never fetched through this helper.
        request = urllib.request.Request(url, headers={"User-Agent": "paper-scraper/2"})
        try:
            with urllib.request.urlopen(request, timeout=timeout_ms / 1000) as response:
                value = json.loads(response.read().decode("utf-8"))
        except (OSError, ValueError):
            return {}
        return value if isinstance(value, dict) else {}

    def _network_requests(self) -> list[dict[str, Any]]:
        result = self.runner.run("network", "requests")
        return [
            value for value in result.get("requests") or [] if isinstance(value, dict)
        ]

    def clear_network(self) -> None:
        self.runner.run("network", "requests", "--clear")

    @staticmethod
    def _body_from_detail(detail: dict[str, Any]) -> bytes:
        body = detail.get("response_body")
        if body is None:
            return b""
        if detail.get("response_body_base64_encoded"):
            try:
                return base64.b64decode(str(body), validate=True)
            except (ValueError, TypeError):
                return b""
        return str(body).encode("utf-8", errors="replace")

    def captured_response(
        self,
        *,
        exclude_ids: set[str] | None = None,
        url_hint: str = "",
        allow_attachments: bool = True,
    ) -> dict[str, Any] | None:
        exclude_ids = exclude_ids or set()
        requests = self._network_requests()
        candidates: list[dict[str, Any]] = []
        for item in requests:
            request_id = str(item.get("request_id") or "")
            if not request_id or request_id in exclude_ids:
                continue
            url = str(item.get("url") or "")
            mime = str(item.get("mime_type") or "").lower()
            if (
                "pdf" in mime
                or ".pdf" in url.lower()
                or "pdfft" in url.lower()
                or (url_hint and url_hint.split("?", 1)[0] in url)
                or (
                    allow_attachments
                    and mime
                    and not mime.startswith(("text/", "application/json"))
                )
            ):
                candidates.append(item)
        attachment_fallback: dict[str, Any] | None = None
        # BrowserAct network detail calls are comparatively expensive. The most
        # recent PDF-like requests contain the viewer payload or signed PDF;
        # bound inspection so image/font traffic cannot stall a paper.
        for item in list(reversed(candidates))[:16]:
            detail = self.runner.run("network", "request", str(item["request_id"]))
            payload = self._body_from_detail(detail)
            headers = {
                str(key).lower(): str(value)
                for key, value in (detail.get("response_headers") or {}).items()
            }
            mime = str(detail.get("mime_type") or headers.get("content-type") or "")
            disposition = headers.get("content-disposition", "")
            if not payload:
                continue
            response = {
                "status": int(detail.get("status") or 0),
                "url": str(detail.get("url") or item.get("url") or ""),
                "headers": headers,
                "body": payload,
                "capture_method": "browseract_network_response",
            }
            # Some Chromium PDF-viewer requests are reported with an
            # application/pdf MIME type while BrowserAct receives only the
            # small HTML viewer shell. Continue searching older requests for
            # real PDF bytes instead of returning that mislabeled shell.
            if payload.lstrip().startswith(b"%PDF-"):
                return response
            if allow_attachments and "attachment" in disposition.lower():
                attachment_fallback = attachment_fallback or response
        return attachment_fallback

    def capture_local_pdf_viewer_download(
        self,
        *,
        wait_seconds: float = 30.0,
    ) -> dict[str, Any] | None:
        """Click Chromium's local PDF save control and capture the new file.

        BrowserAct exposes controls inside Chromium's PDF viewer through its
        current ``state`` snapshot. The numeric state index is consumed
        immediately and never persisted. The Google Drive save control is
        explicitly excluded. BrowserAct's local Chrome writes the trusted-user
        download to the normal download directory, often with a ``.tmp`` name;
        only a newly changed file with a PDF signature is accepted.
        """
        configured = str(self.provider_config.get("browser_download_dir") or "")
        download_dir = (
            Path(os.path.expandvars(os.path.expanduser(configured)))
            if configured
            else Path.home() / "Downloads"
        )
        download_dir.mkdir(parents=True, exist_ok=True)

        def inventory() -> dict[str, tuple[int, int]]:
            result: dict[str, tuple[int, int]] = {}
            for path in download_dir.iterdir():
                if not path.is_file():
                    continue
                try:
                    stat = path.stat()
                except OSError:
                    continue
                result[str(path.resolve())] = (stat.st_mtime_ns, stat.st_size)
            return result

        before = inventory()
        self.guard_human_verification(stage="before_local_pdf_save", expected_pdf=True)
        state = self.runner.run("state")
        state_text = str(state.get("text") or "")
        index = 0
        for line in state_text.splitlines():
            lowered = line.casefold()
            if "cr-icon-button" not in lowered or "id=save" not in lowered:
                continue
            if any(signal in lowered for signal in ("google", "drive", "云端硬盘")):
                continue
            if not any(
                signal in lowered
                for signal in (
                    "iron-icon=cr:file-download",
                    "aria-label=下载",
                    "title=下载",
                    "aria-label=download",
                    "title=download",
                )
            ):
                continue
            match = re.search(r"\[(\d+)\]", line)
            if match:
                index = int(match.group(1))
                break
        if not index:
            return None

        self.pace_page_action()
        self.runner.run("click", str(index), timeout_seconds=45)
        self.after_page_action(stage="after_local_pdf_save_click", expected_pdf=True)
        deadline = time.monotonic() + max(3.0, float(wait_seconds))
        stable: dict[str, tuple[int, int]] = {}
        last_challenge_check = time.monotonic()
        while time.monotonic() < deadline:
            for raw_path, marker in inventory().items():
                if before.get(raw_path) == marker:
                    continue
                path = Path(raw_path)
                try:
                    with path.open("rb") as handle:
                        signature = handle.read(8)
                except OSError:
                    continue
                if not signature.lstrip().startswith(b"%PDF-"):
                    continue
                previous = stable.get(raw_path)
                stable[raw_path] = marker
                if previous != marker:
                    continue
                try:
                    payload = path.read_bytes()
                except OSError:
                    continue
                if not payload.lstrip().startswith(b"%PDF-"):
                    continue
                try:
                    path.unlink()
                except OSError:
                    pass
                return {
                    "status": 200,
                    "url": self.page.url,
                    "headers": {"content-type": "application/pdf"},
                    "body": payload,
                    "capture_method": "browseract_chrome_viewer_local_save",
                }
            if time.monotonic() - last_challenge_check >= 2.0:
                self.guard_human_verification(
                    stage="waiting_for_local_pdf", expected_pdf=True
                )
                last_challenge_check = time.monotonic()
            time.sleep(0.5)
        return None

    def fetch(
        self, url: str, *, referer: str = "", timeout_ms: int = 120_000
    ) -> dict[str, Any]:
        del referer
        self.clear_network()
        self.guard_human_verification(stage="before_pdf_navigation")
        self.pace_page_action()
        self.runner.run(
            "navigate", url, "--new-tab", timeout_seconds=max(20, timeout_ms / 1000)
        )
        self.settle_for("download_settle_seconds", 2.0)
        pages = self.context.pages
        if pages:
            self.page = next(
                (page for page in pages if page.tab_id == self.active_tab_id), pages[-1]
            )
        self.guard_human_verification(stage="after_pdf_navigation", expected_pdf=True)
        captured = self.captured_response(url_hint=url, allow_attachments=False)
        if captured is not None:
            return captured
        snapshot = self.snapshot()
        return {
            "status": 403 if "403" in snapshot["text"] else 200,
            "url": snapshot["url"],
            "headers": {"content-type": "text/html"},
            "body": snapshot["text"].encode("utf-8", errors="replace"),
            "capture_method": "browseract_rendered_page",
        }

    def begin_browser_download(
        self, url: str, *, timeout_ms: int = 90_000
    ) -> BrowserActDownloadCapture:
        capture = self.begin_browser_capture()
        capture.navigate(url, timeout_ms=timeout_ms)
        return capture

    def begin_browser_capture(self) -> BrowserActDownloadCapture:
        initial = {
            str(value.get("request_id") or "") for value in self._network_requests()
        }
        return BrowserActDownloadCapture(self, initial_ids=initial)

    def solve_captcha(self) -> dict[str, Any]:
        return self.runner.run("solve-captcha", timeout_seconds=180)

    def remote_assist(self, objective: str) -> dict[str, Any]:
        result = self.runner.run(
            "remote-assist", "--objective", objective, timeout_seconds=60
        )
        # BrowserAct's remote-assist contract forbids subsequent automation on
        # this session until the user explicitly reports completion.
        self.runner.locked_down = True
        return result

    def close(self, *, keep_browser: bool = False) -> None:
        if keep_browser or self.runner.locked_down or not self.opened:
            return
        try:
            self.runner.run("session", "close", self.runner.session_name)
        except BrowserActError:
            return


def _browseract_settings(config: dict[str, Any]) -> dict[str, Any]:
    raw = config.get("browseract") or {}
    if not isinstance(raw, dict):
        raise ConfigError("[browseract] must be a table")
    return dict(raw)


def _build_session(
    *,
    provider: str,
    browser_id: str,
    public: bool,
    provider_config: dict[str, Any],
    state_dir: Path,
    config_path: Path,
    account_id: str = "",
    institution: str = "",
    current_doi: str = "",
    current_stage: str = "browseract",
    challenge_provider: str = "",
) -> BrowserActSession:
    config, _ = load_config(config_path)
    settings = _browseract_settings(config)
    executable = find_browser_act(
        str(
            settings.get("executable")
            or provider_config.get("browseract_executable")
            or ""
        )
        or None
    )
    suffix = f"{provider}-{'public' if public else 'institution'}"
    session_name = _safe_session_name(
        str(provider_config.get("session_name") or f"paper-scraper-{suffix}")
    )
    runner = BrowserActCommandRunner(
        executable=executable,
        session_name=session_name,
        timeout_seconds=float(settings.get("command_timeout_seconds", 120)),
        command_log=state_dir / "logs" / "browseract-commands.jsonl",
    )
    return BrowserActSession(
        provider=provider,
        browser_id=browser_id,
        runner=runner,
        public=public,
        provider_config=provider_config,
        runtime_config=config,
        state_dir=state_dir,
        account_id=account_id,
        institution=institution,
        current_doi=current_doi,
        current_stage=current_stage,
        challenge_provider=challenge_provider,
    )


def open_public_session(
    *,
    config_path: Path,
    state_dir: Path,
    start_url: str = "https://doi.org",
    account: AccountContext | None = None,
    doi: str = "",
    provider: str = "public",
    stage: str = "public_browser_open",
) -> BrowserActSession:
    config, _ = load_config(config_path)
    settings = _browseract_settings(config)
    public = settings.get("public") or {}
    if not isinstance(public, dict):
        raise ConfigError("[browseract.public] must be a table")
    browser_id = str(public.get("browser_id") or "").strip()
    if not browser_id:
        raise ConfigError(
            "browseract.public.browser_id is required for public browser checks"
        )
    session = _build_session(
        provider="public",
        browser_id=browser_id,
        public=True,
        provider_config=public,
        state_dir=state_dir,
        config_path=config_path,
        account_id=account.account_id if account else "",
        institution=account.institution if account else "",
        current_doi=doi,
        current_stage=stage,
        challenge_provider=provider,
    )
    session.open(start_url, headed=bool(public.get("headed", False)))
    return session


def open_institutional_session(
    *,
    account: AccountContext,
    provider: str,
    state_dir: Path,
    config_path: Path,
    resume: dict[str, Any] | None = None,
    doi: str = "",
    stage: str = "institutional_browser_open",
) -> BrowserActSession:
    provider_config = account.provider_config(provider)
    browser_id = str(
        provider_config.get("browser_id") or account.browser.get("browser_id") or ""
    ).strip()
    if not browser_id:
        raise ConfigError(
            f"accounts.{account.account_id}.providers.{provider}.browser_id is required"
        )
    session = _build_session(
        provider=provider,
        browser_id=browser_id,
        public=False,
        provider_config=provider_config,
        state_dir=state_dir,
        config_path=config_path,
        account_id=account.account_id,
        institution=account.institution,
        current_doi=doi,
        current_stage=stage,
        challenge_provider=provider,
    )
    cached = _INSTITUTIONAL_SESSION_CACHE.get(session.runner.session_name)
    if cached is not None and cached.opened:
        if cached.locked_down:
            pending = cached.runner.pending_handoff
            if pending is not None:
                raise pending
            raise BrowserActLockdownError(
                "cached BrowserAct session is reserved for remote assistance"
            )
        if cached.browser_id != browser_id:
            raise ConfigError(
                "one BrowserAct session_name cannot be reused by different browser IDs"
            )
        cached.provider = provider
        cached.provider_config = provider_config
        cached.runtime_config = session.runtime_config
        cached.state_dir = state_dir
        cached.account_id = account.account_id
        cached.institution = account.institution
        cached.set_task_context(doi=doi, stage=stage, provider=provider)
        return cached
    start_url = str(
        (resume or {}).get("current_url")
        or provider_config.get("entry_url")
        or PROVIDER_HOME[provider]
    )
    session.open(start_url, headed=bool(provider_config.get("headed", True)))
    _INSTITUTIONAL_SESSION_CACHE[session.runner.session_name] = session
    return session
