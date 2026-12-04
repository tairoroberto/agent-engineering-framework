"""Small, side-effect-free readiness probes for approved runtime candidates.

This module deliberately does not discover or select models.  Callers provide
the approved candidates and an injected transport.  Probe results contain
only bounded, sanitized facts.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import email.utils
import math
from typing import Callable, Mapping, Protocol, Sequence


SYNTHETIC_PAYLOAD = {
    "input": "Reply with READY.",
    "max_output_tokens": 4,
    "tools": [],
}


@dataclass(frozen=True)
class Candidate:
    provider: str
    model: str
    approved: bool = False
    quota_group: str | None = None
    quota_identity: str | None = None
    quota_scope: str | None = None


@dataclass(frozen=True)
class ProbeResponse:
    status: int
    headers: Mapping[str, str] = None  # type: ignore[assignment]
    quota_identity: str | None = None
    quota_scope: str | None = None

    def __post_init__(self) -> None:
        if self.headers is None:
            object.__setattr__(self, "headers", {})


class ProbeTransport(Protocol):
    def probe(self, candidate: Candidate, payload: Mapping[str, object]) -> ProbeResponse:
        """Send the fixed payload.  Implementations own authentication."""


@dataclass(frozen=True)
class Readiness:
    candidate: Candidate
    state: str
    retry_at: float | None = None
    reason: str | None = None

    @property
    def eligible(self) -> bool:
        return self.state == "responsive"

    def to_dict(self) -> dict[str, object]:
        return {
            "provider": self.candidate.provider,
            "model": self.candidate.model,
            "state": self.state,
            "retryAt": self.retry_at,
            "reason": self.reason,
        }


@dataclass(frozen=True)
class Cooldown:
    retry_at: float
    group: str | None


Clock = Callable[[], float]


def _retry_after(headers: Mapping[str, str], now: float) -> float | None:
    value = next((v for k, v in headers.items() if k.lower() == "retry-after"), None)
    if value is None:
        return None
    try:
        seconds = float(value.strip())
        if math.isfinite(seconds) and seconds >= 0:
            return now + seconds
    except (TypeError, ValueError):
        pass
    try:
        date = email.utils.parsedate_to_datetime(value)
        if date is None:
            return None
        if date.tzinfo is None:
            date = date.replace(tzinfo=timezone.utc)
        return max(now, date.timestamp())
    except (TypeError, ValueError, OverflowError):
        return None


def _verified_group(candidate: Candidate, response: ProbeResponse) -> bool:
    return bool(
        candidate.quota_group
        and candidate.quota_identity
        and candidate.quota_scope
        and response.quota_identity == candidate.quota_identity
        and response.quota_scope == candidate.quota_scope
    )


class ReadinessProbe:
    """Probe approved candidates and retain only sanitized cooldown facts."""

    def __init__(self, transport: ProbeTransport, *, clock: Clock) -> None:
        self._transport = transport
        self._clock = clock
        self._cooldowns: dict[tuple[str, ...], Cooldown] = {}

    def probe(
        self,
        candidates: Sequence[Candidate],
        *,
        authorized: bool = False,
    ) -> tuple[Readiness, ...]:
        now = self._clock()
        results: list[Readiness] = []
        for candidate in candidates:
            if not candidate.approved:
                results.append(Readiness(candidate, "unapproved", reason="candidate_not_approved"))
                continue
            cooldown = self._active_cooldown(candidate, now)
            if cooldown is not None:
                results.append(Readiness(candidate, "cooldown", cooldown.retry_at, "quota_cooldown"))
                continue
            if not authorized:
                results.append(Readiness(candidate, "unverified", reason="probe_not_authorized"))
                continue
            try:
                response = self._transport.probe(candidate, SYNTHETIC_PAYLOAD)
            except Exception as error:  # transport boundary: never retain error text
                results.append(Readiness(candidate, "unresponsive", reason=type(error).__name__))
                continue
            if response.status == 429:
                retry_at = _retry_after(response.headers, now)
                group = candidate.quota_group if retry_at is not None and _verified_group(candidate, response) else None
                if retry_at is not None:
                    key = self._group_key(candidate) if group else self._candidate_key(candidate)
                    self._cooldowns[key] = Cooldown(retry_at, group)
                results.append(Readiness(candidate, "rate_limited", retry_at, "rate_limited"))
            elif 200 <= response.status < 300:
                results.append(Readiness(candidate, "responsive"))
            else:
                results.append(Readiness(candidate, "unresponsive", reason=f"http_{response.status}"))
        return tuple(results)

    def _active_cooldown(self, candidate: Candidate, now: float) -> Cooldown | None:
        group = (
            self._cooldowns.get(self._group_key(candidate))
            if candidate.quota_group and candidate.quota_identity and candidate.quota_scope
            else None
        )
        own = self._cooldowns.get(self._candidate_key(candidate))
        active = [item for item in (group, own) if item is not None and item.retry_at > now]
        return max(active, key=lambda item: item.retry_at) if active else None

    @staticmethod
    def _candidate_key(candidate: Candidate) -> tuple[str, ...]:
        # Candidate-only cooldown binds to the full responding route identity:
        # provider/model alone must not suppress a same-model route that
        # belongs to a different quota identity or scope.
        return (
            "candidate",
            candidate.provider,
            candidate.model,
            candidate.quota_group or "",
            candidate.quota_identity or "",
            candidate.quota_scope or "",
        )

    @staticmethod
    def _group_key(candidate: Candidate) -> tuple[str, ...]:
        return (
            "group",
            candidate.provider,
            candidate.quota_group or "",
            candidate.quota_identity or "",
            candidate.quota_scope or "",
        )


def probe_candidates(
    candidates: Sequence[Candidate],
    transport: ProbeTransport,
    *,
    clock: Clock,
    authorized: bool = False,
) -> tuple[Readiness, ...]:
    """Convenience boundary for one injected, bounded readiness operation."""
    return ReadinessProbe(transport, clock=clock).probe(candidates, authorized=authorized)
