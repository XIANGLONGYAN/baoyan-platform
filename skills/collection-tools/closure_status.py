"""Report finite-source queue coverage separately from historical failed attempts."""
import json
from collections import Counter

import collect

queue_file = collect.Path(__file__).with_name("finish-source-queue.json")
tasks = json.loads(queue_file.read_text())
receipts = []
pending = []
for t in tasks:
    file = collect.OUT / "final-source-receipts" / (t["task_id"] + ".json")
    if file.exists():
        receipts.append(json.loads(file.read_text()))
    else:
        pending.append({"task_id": t["task_id"], "repository": t["repository"], "ref": t["ref"]})
market = json.loads((collect.OUT / "market-all-candidate-queue-final.json").read_text())
market_states = Counter()
market_pending = []
for t in market:
    key = t["namespace"] + "/" + t["slug"]
    files = [collect.OUT / "market-source-resolution" / (collect.sha((key + "@" + str(t.get("observed_version") or "latest")).encode()) + ".json"),
             collect.OUT / "market-source-resolution" / (collect.sha(key.encode()) + ".json")]
    rows = [json.loads(f.read_text()) for f in files if f.exists()]
    row = next((r for r in rows if r.get("version") == t.get("observed_version")
                and (r.get("state") in ("original-archived", "paid-listing-only", "no-public-SKILL.md-confirmed")
                     or r.get("license_rules") == "2026-11-05-explicit-license-name-v2")), rows[0] if rows else {})
    state = row.get("state", "not-yet-attempted")
    market_states[state] += 1
    if state in ("not-yet-attempted", "resolution-pending"):
        market_pending.append({"source": key, "observed_version": t.get("observed_version"), "state": state, "reason": row.get("reason")})
result = {"checked_at": collect.now(), "source_tasks": len(tasks), "source_receipts": len(receipts),
          "source_states": dict(Counter(r["state"] for r in receipts)), "source_tasks_not_finished": len(pending),
          "source_errors": dict(Counter(r["error"] for r in receipts if r.get("error"))),
          "source_pending": pending, "market_tasks": len(market), "market_states": dict(market_states),
          "market_pending": market_pending, "all_known_queues_closed": not pending and not market_pending,
          "goal_complete": False}
collect.write_json(collect.OUT / "CLOSURE-STATUS.json", result)
collect.report({k: v for k, v in result.items() if k not in ("source_pending", "market_pending", "source_errors")})
