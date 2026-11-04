from __future__ import annotations

import random
import re
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from typing import Any, TypeVar

from .security import redact_url

T = TypeVar("T")


TERMINAL_STATUSES = {
    "library_no_permission",
    "login_failed",
    "doi_not_found",
    "pdf_verification_failed",
    "waiting_for_human_verification",
    "failed_permanent",
}
RATE_LIMIT_STATUSES = {"rate_limited"}


@dataclass
class RetryRecord:
    doi: str
    provider: str
    stage: str
    attempt: int
    exception_type: str
    exception_message: str
    elapsed_seconds: float
    backoff_seconds: float
    account_id: str
    final_status: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class RetryExhausted(RuntimeError):
    def __init__(self, message: str, records: list[RetryRecord]):
        super().__init__(message)
        self.records = records


def exponential_backoff(
    attempt: int,
    *,
    base_seconds: float = 3.0,
    max_seconds: float = 30.0,
    jitter_ratio: float = 0.15,
    random_value: float | None = None,
) -> float:
    raw = min(float(max_seconds), float(base_seconds) * (2 ** max(0, attempt - 1)))
    sample = (
        random.random() if random_value is None else max(0.0, min(1.0, random_value))
    )
    jitter = raw * jitter_ratio * ((sample * 2.0) - 1.0)
    return round(max(0.0, min(float(max_seconds), raw + jitter)), 3)


def redact_exception_message(value: object) -> str:
    text = str(value)
    text = re.sub(
        r"https?://[^\s\"'<>]+",
        lambda match: redact_url(match.group(0)),
        text,
    )
    for marker in ("password=", "token=", "cookie=", "authorization="):
        start = text.lower().find(marker)
        if start >= 0:
            end = text.find(" ", start)
            if end < 0:
                end = len(text)
            text = text[: start + len(marker)] + "[REDACTED]" + text[end:]
    return text[:1000]


def run_with_retry(
    operation: Callable[[int], T],
    *,
    doi: str,
    provider: str,
    stage: str,
    account_id: str,
    max_attempts: int = 3,
    base_seconds: float = 3.0,
    max_seconds: float = 30.0,
    classify: Callable[[Exception], str] | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> tuple[T, list[RetryRecord]]:
    records: list[RetryRecord] = []
    rate_limit_retried = False
    for attempt in range(1, max(1, int(max_attempts)) + 1):
        started = time.perf_counter()
        try:
            value = operation(attempt)
            return value, records
        except Exception as exc:
            status = classify(exc) if classify else "failed_transient"
            terminal = status in TERMINAL_STATUSES
            if status in RATE_LIMIT_STATUSES:
                terminal = rate_limit_retried
                rate_limit_retried = True
            final_attempt = terminal or attempt >= max_attempts
            backoff = (
                0.0
                if final_attempt
                else exponential_backoff(
                    attempt, base_seconds=base_seconds, max_seconds=max_seconds
                )
            )
            records.append(
                RetryRecord(
                    doi=doi,
                    provider=provider,
                    stage=stage,
                    attempt=attempt,
                    exception_type=type(exc).__name__,
                    exception_message=redact_exception_message(exc),
                    elapsed_seconds=round(time.perf_counter() - started, 3),
                    backoff_seconds=backoff,
                    account_id=account_id,
                    final_status=status if final_attempt else "retrying",
                )
            )
            if final_attempt:
                raise RetryExhausted(str(exc), records) from exc
            sleep(backoff)
    raise AssertionError("unreachable")
