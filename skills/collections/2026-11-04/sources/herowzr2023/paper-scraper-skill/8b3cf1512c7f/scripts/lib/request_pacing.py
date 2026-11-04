from __future__ import annotations

import secrets
import time
from collections.abc import Callable


class ProviderPacer:
    """Enforce a bounded delay after the last completed provider operation."""

    def __init__(
        self,
        minimum_seconds: float,
        maximum_seconds: float,
        *,
        clock: Callable[[], float] | None = None,
        sleeper: Callable[[float], None] | None = None,
        choose_delay: Callable[[float, float], float] | None = None,
    ) -> None:
        self.minimum = float(minimum_seconds)
        self.maximum = float(maximum_seconds)
        if self.minimum < 1 or self.maximum < self.minimum:
            raise ValueError("provider pacing requires 1 <= minimum <= maximum")
        self._clock = clock or time.monotonic
        self._sleep = sleeper or time.sleep
        self._choose_delay = choose_delay or self._random_delay
        self._last_access: dict[str, float] = {}

    @staticmethod
    def _random_delay(low: float, high: float) -> float:
        span_ms = max(0, round((high - low) * 1000))
        return low + (secrets.randbelow(span_ms + 1) / 1000 if span_ms else 0.0)

    def wait(self, provider_scope: str) -> float:
        scope = str(provider_scope or "generic").lower()
        now = self._clock()
        previous = self._last_access.get(scope)
        slept = 0.0
        if previous is not None:
            target_delay = self._choose_delay(self.minimum, self.maximum)
            slept = max(0.0, target_delay - (now - previous))
            if slept:
                self._sleep(slept)
                now = self._clock()
        self._last_access[scope] = now
        return slept

    def mark_completed(self, provider_scope: str) -> None:
        """Start the next-provider-action delay when the current action ends."""

        scope = str(provider_scope or "generic").lower()
        self._last_access[scope] = self._clock()
