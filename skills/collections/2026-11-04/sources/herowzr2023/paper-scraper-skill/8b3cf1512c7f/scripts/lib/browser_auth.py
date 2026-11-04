from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from .account_context import AccountContext
from .browser_act_session import PROVIDER_HOME, open_institutional_session


@dataclass
class BrowserPreparation:
    account_id: str
    institution: str
    provider: str
    browser_id: str
    session_name: str
    home_url: str
    instructions: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def prepare_manual_profile(
    *,
    account: AccountContext,
    provider: str,
    state_dir: Path,
    config_path: Path,
) -> BrowserPreparation:
    """Open a neutral provider home page in the configured BrowserAct browser.

    DOI navigation, SSO, MFA, and anti-bot verification are deliberately left
    to the user in a fresh tab. The BrowserAct session stays available.
    """
    session = open_institutional_session(
        account=account,
        provider=provider,
        state_dir=state_dir,
        config_path=config_path,
    )
    home = str(
        account.provider_config(provider).get("entry_url") or PROVIDER_HOME[provider]
    )
    try:
        page = session.context.new_page()
        session.page = page
        page.goto(home, wait_until="domcontentloaded", timeout=60_000)
        session.settle_for("initial_settle_seconds", 2.0)
        return BrowserPreparation(
            account_id=account.account_id,
            institution=account.institution,
            provider=provider,
            browser_id=session.browser_id,
            session_name=session.runner.session_name,
            home_url=home,
            instructions=(
                "Use this BrowserAct browser session for the configured institution. "
                "Complete login if needed, then rerun diagnose. Challenges are handled "
                "by solve-captcha and BrowserAct remote assistance."
            ),
        )
    finally:
        session.close(keep_browser=True)
