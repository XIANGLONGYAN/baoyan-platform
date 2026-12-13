# Web Access Strategy: Chinese University & Social Platform Fallback

Chinese university websites (`.edu.cn`) frequently restructure URLs, deploy anti-bot measures, or require JavaScript rendering. DeepTutor bundles self-contained scripts adapted from [Web-Rooter](https://github.com/baojiachen0214/web-rooter) under the MIT License (see `THIRD_PARTY_NOTICES.md`) to handle these cases without mandatory external dependencies.

## Bundled Scripts

| Script | Purpose | Dependencies |
|--------|---------|-------------|
| `scripts/robust_fetch.py` | Public-network-only fetch with pinned DNS results | None (enabled path is stdlib HTTP(S) only) |
| `scripts/search_social.py` | Chinese social platform search via search engine proxy | None (stdlib only) |

`robust_fetch.py` accepts only public `http://` and `https://` targets. It rejects credentials, `file://`, loopback, private, link-local, metadata-service, and non-resolving hosts. Each request resolves once and connects only to those validated public IPs; every redirect is resolved and pinned independently. The enabled stdlib path enforces hard limits of 8 MiB on transferred bytes and 16 MiB after gzip decompression. All validated IPs and redirects share one monotonic timeout deadline. Synchronous DNS calls cannot be interrupted portably, but their elapsed time counts against that deadline as soon as they return.

The bundled `curl_cffi` and Playwright interfaces currently return no result. Chromium routing cannot prove coverage of every browser network path (for example WebSocket/WebRTC and direct-IP requests), so `--js` fails closed with an explicit safety error. Use the pinned stdlib path for untrusted URLs. This is an intentional safety boundary for an agent-callable fetcher.

## Activation Conditions

Use the bundled scripts when ANY of the following occurs:
1. `WebFetch` returns **404 / 403 / 5xx** on a `.edu.cn` domain
2. `WebFetch` returns **empty or garbled content** (anti-bot page, login wall)
3. `WebFetch` **times out** on a Chinese website
4. You need to search **social platforms** (知乎, 小红书, 小木虫) for professor reviews

## Faculty Page Fetch: Pinned Standard Library

When `WebFetch` fails on a faculty page, use `robust_fetch.py`:

```bash
# Pinned stdlib HTTP(S) request
python scripts/robust_fetch.py "https://example.edu.cn/faculty/page.htm"

# JS mode is deliberately disabled and returns a safety error
python scripts/robust_fetch.py "https://example.edu.cn/faculty/page.htm" --js

# Get full JSON result with metadata
python scripts/robust_fetch.py "https://example.edu.cn/faculty/page.htm" --output json
```

**Enabled network path inside the script:**
```
Layer 1: stdlib HTTP(S) — DNS resolved once, validated public IP pinned through redirects
Layer 2: curl_cffi — disabled; returns no result
Layer 3: Playwright — disabled; returns no result
```

The optional layers never receive permission to resolve the target independently. The helper does not trade the SSRF boundary for anti-bot or JavaScript-rendering coverage.

If ALL layers fail, the URL itself is probably outdated. Re-search:
```bash
# Use WebSearch to find the current URL
WebSearch("site:example.edu.cn 教授姓名")
# Then retry with the new URL
```

## Social Platform Search (Phase 6)

For professor reviews on Chinese social platforms, use `search_social.py`:

```bash
# Search 知乎 + 小红书 + 小木虫 (defaults)
python scripts/search_social.py "导师名 大学名"

# Specify platforms
python scripts/search_social.py "导师名 大学名" --platforms zhihu,xiaohongshu,emuch,tieba,baoyan,kaoyan

# JSON output for structured processing
python scripts/search_social.py "导师名 大学名" --format json --top 10
```

**How it works:** Instead of directly scraping social platforms (which require login/signing), the script searches via Bing and Sogou using `site:` queries. Those requests reuse `robust_fetch.py`, so every search endpoint and redirect is resolved, checked for public address space, and pinned before connection; RSS is parsed without general-purpose XML entity expansion. Search snippets can be incomplete, stale, or out of context: use them only as leads, verify the original page when possible, and never treat an anonymous snippet as a confirmed allegation.

**Supported platforms:**

| Key | Platform | What to Find |
|-----|----------|-------------|
| `zhihu` | 知乎 | Lab culture, student experiences, detailed reviews |
| `xiaohongshu` | 小红书 | Recent student experiences |
| `emuch` | 小木虫 | Grad student discussions, lab reputation |
| `tieba` | 百度贴吧 | University-specific discussions |
| `baoyan` | 保研论坛 | Recommendation letters, interview experiences |
| `kaoyan` | 考研帮 | Advisor selection discussions |

## Phase-Specific Usage

| Phase | When to Use | Command |
|-------|------------|---------|
| **Phase 1: Identity** | Faculty page 404/empty | `python scripts/robust_fetch.py <URL>` |
| **Phase 2: Students** | Lab member page behind JS | Use an approved external browser tool; bundled `--js` is disabled |
| **Phase 5: Funding** | NSFC database blocks | Use an approved external browser tool; bundled `--js` is disabled |
| **Phase 6: Social** | Professor reviews | `python scripts/search_social.py "导师名 大学"` |

## URL Freshness Rule

Chinese university URLs go stale fast. When Phase 1 identifies a professor:

1. First try the URL from search results via `WebFetch`
2. If fails → retry with `python scripts/robust_fetch.py <URL>`
3. If still fails → re-search: `WebSearch("site:<university-domain> 教授姓名")`
4. If still fails → navigate from the university's faculty directory listing page

## Optional Enhancement

If the user has [Web-Rooter](https://github.com/baojiachen0214/web-rooter) installed (`wr` command available), prefer using `wr` commands for even better results:
- `wr html <URL> --js` when separately approved; bundled `robust_fetch.py --js` is disabled
- `wr social "query" --platform=zhihu,xiaohongshu` instead of `search_social.py`
- `wr doctor` for environment diagnostics
