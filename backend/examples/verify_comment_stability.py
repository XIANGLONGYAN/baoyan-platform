"""Repeat live comment batches and persist per-round results in the private session."""

import argparse
import fcntl
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from baoyan.modules.xiaohongshu.connector.comment_batch import (
    Collector, atomic_json, collect, load_targets,
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("targets", type=Path)
    parser.add_argument("--session-dir", type=Path, required=True)
    parser.add_argument("--rounds", type=int, default=2)
    args = parser.parse_args()
    if not 1 <= args.rounds <= 5:
        parser.error("rounds must be between 1 and 5")
    targets = load_targets(args.targets)
    session = args.session_dir.resolve()
    os.umask(0o077)
    batch = session / "comment-batch"
    batch.mkdir(mode=0o700, exist_ok=True)
    with (batch / "batch.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print(json.dumps({"status": "batch_already_running"}))
            return 2
        # Each round deliberately uses fresh capture paths so cached results cannot pass.
        import tempfile
        output = Path(tempfile.mkdtemp(prefix="stability-", dir=session))
        client = Collector(18173, (session / "token").read_text().strip(), 10)
        report = {"rounds": [], "status": "running", "gap_seconds": 10}
        started = time.monotonic()
        for index in range(args.rounds):
            directory = output / f"round-{index + 1}"
            directory.mkdir(mode=0o700)
            result = collect(targets, client, directory, len(targets))
            report["rounds"].append(result)
            report["seconds"] = round(time.monotonic() - started, 2)
            passed = result["status"] == "batch_finished" and result["pending"] == 0
            report["status"] = "running" if passed else result["status"]
            atomic_json(output / "report.json", report)
            print(json.dumps({"round": index + 1, **result}, ensure_ascii=False), flush=True)
            if not passed:
                return 1
        report["status"] = "passed"
        atomic_json(output / "report.json", report)
        print(json.dumps({"status": "passed", "seconds": report["seconds"],
                          "requests": client.requests, "report": str(output / "report.json")}), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
