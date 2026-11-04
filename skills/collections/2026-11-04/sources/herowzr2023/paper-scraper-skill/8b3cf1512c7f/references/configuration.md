# BrowserAct paper-scraper configuration

The private TOML defaults to:

```text
Windows: %APPDATA%\paper-scraper\accounts.toml
Other:   ~/.config/paper-scraper/accounts.toml
```

The repository contains only `assets/accounts.example.toml`. Never commit the
private file, credentials, BrowserAct state, SendKeys, PDFs, SI, or logs.

## Minimal structure

```toml
version = 2

[settings]
default_account = "current"
output_dir = "~/paper-scraper-downloads"
max_attempts = 3
retry_base_seconds = 3
retry_max_seconds = 30
min_request_delay_seconds = 3
max_delay_seconds = 6
page_action_min_interval_seconds = 1
page_action_max_interval_seconds = 2
post_verification_pause_seconds = 3
preflight_settle_seconds = 4
preflight_max_age_seconds = 1200

[browseract]
executable = ""
command_timeout_seconds = 120

[browseract.public]
browser_id = "CLEAN_PUBLIC_BROWSERACT_ID"
headed = false

[notifications.ftqq]
enabled = true
sendkey_env = "PAPER_SCRAPER_FTQQ_SENDKEY"
endpoint = "https://sctapi.ftqq.com"
timeout_seconds = 20

[accounts.current]
institution = "Current Institution"
username_env = "PAPER_SCRAPER_USERNAME"
password_env = "PAPER_SCRAPER_PASSWORD"

[accounts.current.browser]
browser_id = "INSTITUTION_BROWSERACT_ID"

[accounts.current.providers.sciencedirect]
entry_url = "https://www.sciencedirect.com"
login_url = "INSTITUTION_MAINTAINED_CARSI_URL"
preflight_doi = "10.1016/j.jfineco.2026.104335"
success_selector = "INSTITUTION_SPECIFIC_SELECTOR"

[accounts.current.providers.springer]
entry_url = "https://link.springer.com"
preflight_doi = "KNOWN_ENTITLED_SPRINGER_DOI"

[accounts.current.providers.ieee]
entry_url = "https://ieeexplore.ieee.org"
preflight_doi = "KNOWN_ENTITLED_IEEE_DOI"

[accounts.current.providers.wiley]
entry_url = "https://onlinelibrary.wiley.com"
preflight_doi = "KNOWN_ENTITLED_WILEY_DOI"

[accounts.current.providers.cnki]
entry_url = "https://www.cnki.net"
preflight_doi = "KNOWN_ENTITLED_CNKI_DOI"

[accounts.current.providers.informs]
entry_url = "https://pubsonline.informs.org"
preflight_doi = "KNOWN_ENTITLED_INFORMS_DOI"

[accounts.current.providers.generic]
entry_url = "https://doi.org"

[accounts.current.providers.generic.preflight_dois]
"dl.acm.org" = "KNOWN_ENTITLED_ACM_DOI"

[accounts.current.providers.generic.preflight_hosts_by_doi_prefix]
"10.1145/" = "dl.acm.org"

[local_doi_api]
enabled = true
url = "http://127.0.0.1:8800/v1/downloads/dois"
timeout_seconds = 180
verify_cache = true
force = false
```

## BrowserAct IDs

`browseract.public.browser_id` must be a clean BrowserAct browser with no
institution cookies. `accounts.<id>.browser.browser_id` is the default persistent
institution browser. A Provider may override it with
`accounts.<id>.providers.<provider>.browser_id` for cookie isolation, but the
selected `AccountContext` and institution remain identical.

List available BrowserAct browsers with:

```powershell
browser-act --format json browser list
```

If `browser-act` is not on `PATH`, configure `[browseract].executable` or the
`BROWSER_ACT_CLI` environment variable. The implementation also checks the
standard uv tool location on Windows.

Do not reuse the institutional browser ID as the public browser ID. Validation
rejects that configuration because it would misclassify subscription access as
public OA.

## Credentials and login

Credentials are defined only once at `accounts.<id>`. Provider tables contain
navigation, login steps, success evidence, timing, baseline DOI, PDF, and SI
rules. Provider-level credentials are read only for migration and removed from
the runtime `AccountContext`.

BrowserAct persists the browser state. Before reopening CARSI/SSO, the Provider
checks configured URL, CSS selector, visible institution text, and cookie-name
evidence. Every configured condition must match; a normal publisher URL alone
is insufficient. Use `success_text_contains` when the publisher renders a
stable institution label without a stable CSS hook. `success_selector` accepts
CSS, not Playwright `text=...` syntax.

## Challenge and FTQQ flow

Production handoff runs only after positive visible evidence. The sequence is:

```text
BrowserAct challenge detector
  -> solve-captcha once
  -> if unsolved: remote-assist
  -> FTQQ POST with assist_url
  -> redacted JSONL log
  -> session lockdown
```

The same detector is called before and after every BrowserAct navigation,
click, input, keypress, PDF-viewer save click, and rendered-page wait. A solved
challenge is rechecked on the same page and then paused for
`post_verification_pause_seconds`. After `remote-assist`, BrowserAct's session
contract requires an explicit user completion message before `resume`; the
retained session is not polled or navigated while the user controls it.

The FTQQ endpoint is pinned to `https://sctapi.ftqq.com`. A loopback endpoint is
accepted only by the unit-test helper. The notification log stores an assist URL
fingerprint and redacted URL, not the SendKey or full challenge token.

## Retry and pacing

Use one Provider request clock with a randomized delay between
`min_request_delay_seconds` and `max_delay_seconds`. Transient navigation,
temporary 5xx, CLI disconnect, and file-write errors use bounded exponential
backoff. Active verification, no permission, login rejection, DOI 404, confirmed
non-PDF, lockout, and repeated rate limits are terminal for the current run.
Each BrowserAct page-changing action is also paced by
`page_action_min_interval_seconds` and `page_action_max_interval_seconds`.
The default login/baseline lease is 1200 seconds (20 minutes), independently per
Provider or Springer/Nature domain scope. Switching away and back does not repeat
a valid check. Expiry, login evidence loss, no-entitlement-like responses, or a
missing/unverified target PDF invalidates only that scope; the baseline is
rechecked once and the target is retried once before the Local DOI API route.
The institutional BrowserAct session itself is cached for the process lifetime,
so the baseline and subsequent targets reuse the same authenticated session and
do not issue repeated `browser open` or SSO operations.

## Local DOI API

The API is called only after institutional BrowserAct retrieval fails. Only
loopback hosts are accepted. Returned DOI, access evidence, size, hash, PDF
structure, and DOI/bibliographic identity are verified before promotion.
