"""Index source-declared dependency hints; not an execution or compatibility test."""
import json
import re
from collections import Counter

import collect

patterns = {
    "mentions-metered-or-paid-runtime": r"HTTP\s*402|Payment-Proof|按次[¥￥]|支付宝AI按量付费|按量付费|paid\s+(?:API|service)",
    "mentions-api-key-configuration": r"\b(?:API[_ -]?KEY|[A-Z][A-Z0-9_]*_API_KEY)\b|接口密钥",
    "mentions-login-or-authentication": r"扫码登录|登录态|身份验证|OAuth|requires?\s+(?:login|authentication)",
    "mentions-external-mcp": r"\bMCP\b|mcp__",
    "mentions-browser-tool": r"Playwright|Puppeteer|browser-use|agent-browser",
}
counts = Counter()
rows = []
for file in sorted((collect.OUT / "records").glob("*.json")):
    r = json.loads(file.read_text())
    if r["status"] not in ("collected", "partial") or not r.get("path"):
        continue
    try:
        text = (collect.ROOT / r["path"]).read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError):
        continue
    hints = [name for name, pattern in patterns.items() if re.search(pattern, text, re.I)]
    counts.update(hints)
    rows.append({"id": r["id"], "record_file": str(file.relative_to(collect.ROOT)),
                 "hints": hints, "declares_allowed_tools_field": bool(re.search(r"^allowed[-_]tools:", text, re.M)),
                 "meaning": "Text mentions only; exact requirements need source review. No dependency installed or service called."})
(collect.OUT / "DEPENDENCY-HINTS.jsonl").write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows))
collect.write_json(collect.OUT / "DEPENDENCY-SUMMARY.json", {"checked_at": collect.now(), "source_files_read": len(rows),
                   "text_mention_counts": dict(counts), "secrets_or_configuration_values_extracted": False,
                   "third_party_execution": False, "compatibility_verified": False})
collect.report({"files": len(rows), "text_mention_counts": dict(counts)})
