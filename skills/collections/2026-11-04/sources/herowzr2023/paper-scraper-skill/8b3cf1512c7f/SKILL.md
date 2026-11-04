---
name: paper-scraper
description: Retrieve exact academic DOIs and supporting information through lawful public access, one configured institutional identity, BrowserAct-only publisher automation, a verified loopback DOI API fallback, and public manuscript discovery. Use for ScienceDirect, Springer Nature and Nature journals, IEEE Xplore, Wiley Online Library, CNKI, INFORMS PubsOnLine, generic DOI retrieval, BrowserAct session diagnostics, CAPTCHA/remote-assistance handoff, FTQQ notifications, resume, and strict PDF verification.
---

# Institutional Paper Scraper

Use the single Python entry point:

```text
python scripts/paper_scraper.py
```

Read `references/configuration.md` when configuring BrowserAct browsers,
institution login steps, baseline DOI gates, FTQQ, or the Local DOI API.

## Browser boundary

- Every browser operation goes through the `browser-act` CLI: open, navigate,
  rendered state, DOM extraction, clicks, inputs, tabs, cookies, network capture,
  CAPTCHA solving, and remote assistance.
- Do not attach Selenium, Puppeteer, a browser proxy, CDP code, or another browser
  automation runtime.
- Metadata-only APIs may use ordinary HTTP. Publisher pages, PDF/SI acquisition,
  authentication, and challenge handling remain BrowserAct operations.
- Use one clean BrowserAct browser ID for public OA checks and a different
  institutional BrowserAct browser ID. The public browser must not inherit the
  institution browser's cookies.
- Select one account once with `--account`; all Providers inherit that immutable
  `AccountContext`. Provider-specific browser IDs may isolate cookies, but every
  one represents the same selected institution.
- Keep credentials, BrowserAct state, PDFs, SI, API responses, and logs outside
  Git. Never log SendKeys, passwords, cookies, or full authentication tokens.

## Verified download rule

A visible PDF is not success. Save response bytes captured by BrowserAct and
verify `%PDF-`, parser structure, positive page count, DOI or strict bibliography,
size, and SHA-256. With `--si`, a verified cached main PDF still triggers missing
SI discovery and validation.

For ScienceDirect, find the article access-bar link by the stable `/pdfft` target,
preferring `li.ViewPDF a[href*="/pdfft"]` but accepting equivalent access-bar
anchors. Click once through BrowserAct, wait for the viewer response, and if
needed take a fresh BrowserAct `state`, immediately click only the indexed local
download `cr-icon-button#save` control, and capture the newly emitted PDF file.
Exclude the Google Drive control and never refresh the viewer repeatedly.

## Institutional preflight

Before target retrieval, prove the selected institution on a known-downloadable
baseline DOI for the matching Provider or Provider-domain scope:

```text
configured institution/CARSI entry
  -> configured institutional success evidence
  -> baseline DOI
  -> BrowserAct captures verified PDF bytes
  -> target DOI retrieval
```

Reuse a passed lease only for the same account, institution, Provider scope, and
baseline DOI until `preflight_max_age_seconds` expires (default: 1200 seconds).
Each scope has an independent lease, so switching away and back does not repeat a
still-valid login check. Renew on expiry or a new login/challenge/access anomaly.
A normal publisher page or public article is not institutional-login evidence.
Within one process, the passed Provider BrowserAct session is reused for target
retrieval rather than issuing another `browser open` or another SSO round trip.

## Human verification

Challenge detection is evidence based. Strong signals include visible CAPTCHA,
reCAPTCHA/hCaptcha/Turnstile, Cloudflare challenge URLs, `Are you a robot?`,
`Verify you are human`, unusual-traffic/security-check text, and Chinese
equivalents. A hidden background CAPTCHA iframe, an ordinary 404, a missing PDF,
or an API-only 401/403 does not independently trigger a handoff.

The detector is a process-wide BrowserAct page guard: it runs before and after
navigation, clicks, inputs, keypresses, rendered waits, PDF navigation, and the
Chromium local-save click. When a current page is positively challenged:

1. Call `browser-act solve-captcha` once on the same session.
2. If it reports solved, continue from the current page.
3. If it fails or the test command forces escalation, call
   `browser-act remote-assist --objective ...` on the same session.
4. Send the returned `assist_url` through FTQQ using an HTTPS POST.
5. Write a redacted structured log to
   `<state_dir>/logs/human-verification.jsonl`.
6. Enter BrowserAct lockdown: after `remote-assist`, issue no further command on
   that session until the user reports completion. Leave the tab and session open.
7. After the user reports completion, resume with `resume`; revalidate institution
   evidence and the baseline before retrying the target. BrowserAct commands are
   not issued to the remote-controlled session during lockdown.

FTQQ delivery failures are recorded separately and never turn a failed download
into success.

Test the complete notification handoff on an ordinary detail page (test mode
always escalates after `solve-captcha`; production detection remains unchanged):

```powershell
python scripts/paper_scraper.py test-verification-notification `
  --account <account-id> `
  --provider <provider> `
  --url <ordinary-detail-url> `
  --doi TEST
```

## Retrieval route

```text
validated cache
  -> clean public BrowserAct DOI access
  -> official institution login evidence
  -> matching baseline DOI BrowserAct preflight
  -> institutional BrowserAct Provider
  -> verified loopback DOI API
  -> public accepted manuscript / working paper / preprint
  -> PDF identity verification
  -> SI discovery and verification
  -> DOI and batch manifests
```

If an institutional target unexpectedly reports login loss, no entitlement, or
no verified PDF, invalidate that Provider's lease, repeat the strict baseline
proof once, and retry the target once. Then continue to the Local DOI API and
public-version routes; never rotate the configured account.

Main command:

```powershell
python scripts/paper_scraper.py retrieve `
  --account <account-id> `
  --doi-file <dois.txt> `
  --si `
  --resume `
  --max-attempts 3
```

Session check:

```powershell
python scripts/paper_scraper.py diagnose `
  --account <account-id> `
  --provider <provider> `
  --preflight-doi <known-entitled-doi>
```

Commands:

- `validate-config`: validate BrowserAct IDs, public/institution isolation,
  credential references, FTQQ, timing, and loopback policy.
- `list-accounts`: list account IDs and Provider coverage without secrets.
- `migrate-config`: back up and migrate the private TOML.
- `diagnose`: run the selected Provider's BrowserAct baseline gate.
- `retrieve`: execute the exact DOI route.
- `resume`: continue saved DOI state with the same account and BrowserAct browser.
- `search`: query metadata; it does not authenticate to a publisher.
- `test-verification-notification`: forced solve/remote-assist/FTQQ test.

Use `--dry-run` before a batch. It must show the DOI, Provider, selected account,
institution, public BrowserAct route, institutional BrowserAct ID, baseline gate,
Local DOI API state, public-version fallback, output directory, and SI flag.

Do not retry explicit no-permission, rejected credentials, nonexistent DOI,
confirmed non-PDF, account lock, or an active human-verification handoff. Rate
limits receive at most one delayed retry, then that Provider queue stops.
