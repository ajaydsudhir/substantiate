"""Shared pieces for search providers: errors, credit caps, spacing, identifiers."""

import re
import time
from collections.abc import Callable
from typing import Any

import httpx


class ProviderError(Exception):
    """A provider answered with an error, or with a body the parser cannot read."""


class CreditCapExceeded(Exception):
    """A call would take spending past the cap for this investigation."""


class CreditCap:
    """Credits spent on one provider in one investigation, checked before each call.

    Credits are charged before the request is sent. A failed call is still
    charged, so a retry loop cannot spend past the cap for free.
    """

    def __init__(self, max_credits: float) -> None:
        if max_credits < 0:
            raise ValueError("max_credits must not be negative")
        self._max = max_credits
        self._spent = 0.0

    @property
    def spent(self) -> float:
        return self._spent

    @property
    def remaining(self) -> float:
        return self._max - self._spent

    def charge(self, credits: float) -> None:
        if credits < 0:
            raise ValueError("credits must not be negative")
        if self._spent + credits > self._max:
            raise CreditCapExceeded(
                f"charge of {credits} would take spending to "
                f"{self._spent + credits}, above the cap of {self._max}"
            )
        self._spent += credits


class IntervalLimiter:
    """Keeps at least `min_interval_s` seconds between calls to one provider.

    `clock` and `sleep` are injectable so the rule is tested without waiting.
    """

    def __init__(
        self,
        min_interval_s: float,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if min_interval_s < 0:
            raise ValueError("min_interval_s must not be negative")
        self._interval = min_interval_s
        self._clock = clock
        self._sleep = sleep
        self._last: float | None = None

    def wait(self) -> None:
        now = self._clock()
        if self._last is not None:
            remaining = self._interval - (now - self._last)
            if remaining > 0:
                self._sleep(remaining)
                now = self._clock()
        self._last = now


# arXiv registers each preprint's DOI with DataCite as 10.48550/arXiv.<id>.
_ARXIV_DOI = re.compile(
    r"^(?:https?://(?:dx\.)?doi\.org/|doi:)?"
    r"10\.48550/arxiv\.(\d{4}\.\d{4,5})(?:v\d+)?$",
    re.IGNORECASE,
)


def canonical_origin(origin: str) -> str:
    """Use the arXiv id for arXiv's own DOI, so the preprint has one origin here.

    A provider knows what its identifiers mean, so the mapping is made here and
    not in the domain. The domain lineage rule does not infer that two identifiers
    name one work (ADR 0011). Other identifiers are returned unchanged.
    """
    match = _ARXIV_DOI.match(origin.strip())
    return f"arxiv:{match.group(1)}" if match else origin


def fetch_bytes(
    client: httpx.Client,
    limiter: IntervalLimiter,
    url: str,
    params: dict[str, Any],
    *,
    label: str,
) -> bytes:
    """GET a body as bytes. Errors name the status or the exception type only: an
    error message can carry a key-bearing URL, so it is never copied."""
    limiter.wait()
    try:
        response = client.get(url, params=params)
    except httpx.HTTPError as error:
        raise ProviderError(f"{label} request failed: {type(error).__name__}") from None
    if response.status_code >= 400:
        raise ProviderError(f"{label} returned HTTP {response.status_code}")
    return response.content
