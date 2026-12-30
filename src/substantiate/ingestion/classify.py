"""Data classes for uploads, the providers each class may use, and redaction.

The classes and provider lists are the owner's decisions (O3, docs/security/
sensitive-data.md section 3). A call that carries upload text is checked against the
list of its class by the LLM client (`allowed_providers`). Redaction runs before the
call, where the task allows it.

The default detector is a set of regular expressions. It finds common identifiers
(email, phone in international form, account numbers, US SSN, payment cards that pass
the Luhn check). It misses names, addresses and free-text identifiers. Redaction
reduces exposure; it does not remove the risk.
"""

import re
from collections.abc import Sequence
from enum import StrEnum
from typing import Final, NamedTuple, Protocol

from substantiate.llm.keys import PROVIDER_ENV


class DataClass(StrEnum):
    PUBLIC = "public"
    INTERNAL = "internal"
    PERSONAL = "personal"
    SENSITIVE_PERSONAL = "sensitive-personal"


_MODEL_PROVIDERS: Final = frozenset(PROVIDER_ENV)  # openai, anthropic, gemini

# O3 (2026-12-30). Tavily never receives upload text, so it is not listed.
APPROVED_PROVIDERS: Final[dict[DataClass, frozenset[str]]] = {
    DataClass.PUBLIC: _MODEL_PROVIDERS,
    DataClass.INTERNAL: _MODEL_PROVIDERS,
    DataClass.PERSONAL: _MODEL_PROVIDERS,
    DataClass.SENSITIVE_PERSONAL: frozenset({"openai", "anthropic", "gemini"}),
}


class Finding(NamedTuple):
    start: int
    end: int
    label: str


class Detector(Protocol):
    def find(self, text: str) -> Sequence[Finding]: ...


_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_IBAN = re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){3,7}(?: ?[A-Z0-9]{1,3})?\b")
_SSN = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
_PHONE = re.compile(r"\+\d{1,3}[ .-]?\d{2,4}[ .-]?\d{3,4}[ .-]?\d{3,4}")
_CARD = re.compile(r"\b(?:\d[ -]?){13,19}\b")


def _luhn_ok(digits: str) -> bool:
    total = 0
    for index, char in enumerate(reversed(digits)):
        value = int(char)
        if index % 2 == 1:
            value *= 2
            if value > 9:
                value -= 9
        total += value
    return total % 10 == 0


class RegexDetector:
    def find(self, text: str) -> list[Finding]:
        found: list[Finding] = []
        for match in _EMAIL.finditer(text):
            found.append(Finding(match.start(), match.end(), "EMAIL"))
        for match in _IBAN.finditer(text):
            found.append(Finding(match.start(), match.end(), "ACCOUNT"))
        for match in _SSN.finditer(text):
            found.append(Finding(match.start(), match.end(), "ID"))
        for match in _PHONE.finditer(text):
            found.append(Finding(match.start(), match.end(), "PHONE"))
        for match in _CARD.finditer(text):
            digits = re.sub(r"\D", "", match.group(0))
            if 13 <= len(digits) <= 19 and _luhn_ok(digits):
                found.append(Finding(match.start(), match.end(), "CARD"))
        return found


def redact(text: str, detector: Detector) -> str:
    """Replace each finding with [LABEL]. Where findings overlap, the earlier wins."""
    kept: list[Finding] = []
    for finding in sorted(detector.find(text), key=lambda f: (f.start, -f.end)):
        if kept and finding.start < kept[-1].end:
            continue
        kept.append(finding)
    result = text
    for finding in reversed(kept):
        result = result[: finding.start] + f"[{finding.label}]" + result[finding.end :]
    return result


def prepare(
    text: str,
    data_class: DataClass,
    *,
    redaction_allowed: bool,
    detector: Detector | None = None,
) -> str:
    """The text to send to a model: redacted when the class and the task call for it."""
    if data_class is DataClass.PUBLIC or not redaction_allowed:
        return text
    return redact(text, detector or RegexDetector())
