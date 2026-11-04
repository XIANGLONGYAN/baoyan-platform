"""Independent, data-only numerical oracles; generated tests cannot change these."""
from __future__ import annotations

import json
import math
import re
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

from .io_utils import write_json
from .quality import fingerprint
from .runner import run_command


def close(actual: Any, expected: Any, rtol: float, atol: float) -> bool:
    if isinstance(expected, bool):
        return isinstance(actual, bool) and actual == expected
    if isinstance(expected, (int, float)):
        return (isinstance(actual, (int, float)) and not isinstance(actual, bool)
                and math.isfinite(actual) and math.isfinite(expected)
                and math.isclose(actual, expected, rel_tol=rtol, abs_tol=atol))
    if isinstance(expected, list):
        return isinstance(actual, list) and len(actual) == len(expected) and all(close(a, e, rtol, atol) for a, e in zip(actual, expected))
    if isinstance(expected, dict):
        return isinstance(actual, dict) and set(actual) == set(expected) and all(close(actual[k], v, rtol, atol) for k, v in expected.items())
    return type(actual) is type(expected) and actual == expected


def _mean(samples: list[Any]) -> Any:
    first = samples[0]
    if isinstance(first, list):
        if any(not isinstance(x, list) or len(x) != len(first) for x in samples):
            raise ValueError("Inconsistent output shapes")
        return [_mean([s[i] for s in samples]) for i in range(len(first))]
    if isinstance(first, dict):
        if any(not isinstance(x, dict) or set(x) != set(first) for x in samples):
            raise ValueError("Inconsistent output keys")
        return {k: _mean([s[k] for s in samples]) for k in first}
    if any(not isinstance(x, (int, float)) or isinstance(x, bool) for x in samples):
        raise ValueError("Repeated-oracle means require numeric outputs")
    return sum(samples) / len(samples)


def run_reference_cases(source: Path, language: str, targets: list[dict[str, Any]], *,
                        timeout: int = 30, memory_mb: int = 2048) -> list[dict[str, Any]]:
    results = []
    for target in targets:
        if language not in target["languages"]:
            continue
        result: dict[str, Any] = {"id": target["id"], "language": language,
                                  "oracle_source": target["oracle_source"], "status": "failed"}
        if target["data_sha256"] != fingerprint({"args": target["args"], "kwargs": target["kwargs"]}):
            result["reason"] = "Oracle input hash mismatch"
            results.append(result)
            continue
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", target["entrypoint"]):
            result["reason"] = "Invalid entrypoint"
            results.append(result)
            continue
        with tempfile.TemporaryDirectory(prefix="mm-oracle-") as directory:
            work = Path(directory)
            write_json(work / "case.json", target)
            if language == "python":
                harness = (
                    "import json, importlib.util\n"
                    "from pathlib import Path\n"
                    f"spec=importlib.util.spec_from_file_location('implementation', {str(source.resolve())!r})\n"
                    "module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module)\n"
                    "case=json.loads(Path('case.json').read_text(encoding='utf-8'))\n"
                    "samples=[]\n"
                    "for i in range(case.get('repetitions',1)):\n"
                    "    kwargs=dict(case['kwargs'])\n"
                    "    if case.get('seed') is not None: kwargs['seed']=case['seed']+i\n"
                    "    value=getattr(module,case['entrypoint'])(*case['args'],**kwargs)\n"
                    "    for key in case.get('output_selector',[]): value=value[key]\n"
                    "    samples.append(value)\n"
                    "def convert(x):\n"
                    "    if hasattr(x,'tolist'): return x.tolist()\n"
                    "    raise TypeError(type(x).__name__)\n"
                    "print('MM_RESULT_JSON='+json.dumps(samples,default=convert,allow_nan=False))\n"
                )
                (work / "check.py").write_text(harness, encoding="utf-8")
                command = [sys.executable, "-B", str(work / "check.py")]
            else:
                octave = shutil.which("octave") or shutil.which("octave-cli")
                if not octave or target["kwargs"] or target.get("output_selector") or target.get("seed") is not None:
                    result.update(status="skipped", reason="Octave unavailable or case needs a positional MATLAB adapter (kwargs/selector/seed)")
                    results.append(result)
                    continue
                shutil.copy2(source, work / (target["entrypoint"] + ".m"))
                # Arguments must be JSON cell values, not generated expressions.
                args_lines = []
                for i, arg in enumerate(target["args"], 1):
                    write_json(work / f"arg{i}.json", arg)
                    args_lines.append(f"args{{{i}}}=jsondecode(fileread('arg{i}.json'));")
                harness = ("args={};\n" + "\n".join(args_lines) + "\nsamples={};\n"
                           + f"for i=1:{target.get('repetitions',1)}, samples{{i}}=feval('{target['entrypoint']}',args{{:}}); end\n"
                           + "disp(['MM_RESULT_JSON=' jsonencode(samples)]);\n")
                (work / "check.m").write_text(harness, encoding="utf-8")
                command = [octave, "--quiet", "--no-gui", str(work / "check.m")]
            run = run_command(command, cwd=work, timeout=timeout, memory_mb=memory_mb)
            result["execution"] = run.as_dict()
            if run.timed_out:
                result.update(status="timed_out", reason=run.reason)
            elif run.passed:
                try:
                    line = next(x for x in reversed(run.stdout.splitlines()) if x.startswith("MM_RESULT_JSON="))
                    samples = json.loads(line.split("=", 1)[1])
                    actual = _mean(samples) if len(samples) > 1 else samples[0]
                    result.update(actual=actual, samples=samples, expected=target["expected"],
                                  status="passed" if close(actual, target["expected"], target["rtol"], target["atol"]) else "failed")
                except (StopIteration, ValueError, TypeError, IndexError, KeyError) as exc:
                    result["reason"] = f"Invalid result: {exc}"
            results.append(result)
    return results
