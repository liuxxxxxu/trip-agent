from __future__ import annotations

import time
from collections.abc import Callable


DEFAULT_GENERATION_TIMEOUT_SECONDS = 360.0


class GenerationDeadlineExceededError(RuntimeError):
    """Raised when a sidecar request exceeds its end-to-end time budget."""


class GenerationDeadline:
    """Monotonic request budget shared by all generation phases."""

    def __init__(
        self,
        total_seconds: float = DEFAULT_GENERATION_TIMEOUT_SECONDS,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if total_seconds <= 0:
            raise ValueError("total_seconds must be positive")
        self._clock = clock
        self._expires_at = clock() + total_seconds

    @property
    def remaining_seconds(self) -> float:
        return max(0.0, self._expires_at - self._clock())

    def require_remaining(self, phase: str) -> float:
        remaining = self.remaining_seconds
        if remaining <= 0:
            raise GenerationDeadlineExceededError(
                f"Sidecar generation deadline exceeded before {phase}"
            )
        return remaining

    def capped_timeout(self, timeout_seconds: float, phase: str) -> float:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        return min(timeout_seconds, self.require_remaining(phase))
