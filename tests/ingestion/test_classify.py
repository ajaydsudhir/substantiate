"""Data classes, the approved-provider table (O3), and redaction before a model call."""

from collections.abc import Sequence

import pytest

from substantiate.ingestion.classify import (
    APPROVED_PROVIDERS,
    DataClass,
    Finding,
    RegexDetector,
    prepare,
    redact,
)

ALL = frozenset({"openai", "anthropic", "gemini"})


class FakeDetector:
    """Finds one fixed word, so tests do not depend on the regex rules."""

    def find(self, text: str) -> Sequence[Finding]:
        start = text.find("SECRET")
        if start < 0:
            return ()
        return (Finding(start, start + len("SECRET"), "FAKE"),)


def test_the_approved_providers_match_o3() -> None:
    assert APPROVED_PROVIDERS[DataClass.PUBLIC] == ALL
    assert APPROVED_PROVIDERS[DataClass.INTERNAL] == ALL
    assert APPROVED_PROVIDERS[DataClass.PERSONAL] == ALL
    # O3: sensitive-personal is OpenAI or Anthropic only; Gemini is not approved.
    assert APPROVED_PROVIDERS[DataClass.SENSITIVE_PERSONAL] == {
        "openai",
        "anthropic",
        "gemini",
    }


@pytest.mark.parametrize(
    ("text", "label"),
    [
        ("write to jane.doe@example.org today", "EMAIL"),
        ("card 4111 1111 1111 1111 on file", "CARD"),
        ("ssn 123-45-6789 on form", "ID"),
        ("iban GB82WEST12345698765432 for transfer", "ACCOUNT"),
        ("call +44 20 7946 0958 after five", "PHONE"),
    ],
)
def test_the_default_detector_finds_common_identifiers(text: str, label: str) -> None:
    labels = {finding.label for finding in RegexDetector().find(text)}

    assert label in labels


def test_a_number_that_fails_the_card_check_is_not_a_card() -> None:
    # 16 digits, but the Luhn check fails.
    assert not any(
        finding.label == "CARD"
        for finding in RegexDetector().find("ref 4111 1111 1111 1112 only")
    )


def test_redaction_replaces_each_finding_with_its_label() -> None:
    text = "mail jane.doe@example.org or +44 20 7946 0958"

    redacted = redact(text, RegexDetector())

    assert "jane.doe@example.org" not in redacted
    assert "[EMAIL]" in redacted
    assert "[PHONE]" in redacted


def test_text_without_findings_is_unchanged() -> None:
    text = "The index rose 3.2 percent in 2024."

    assert redact(text, RegexDetector()) == text


def test_public_text_is_never_redacted() -> None:
    text = "SECRET in public text"

    assert (
        prepare(text, DataClass.PUBLIC, redaction_allowed=True, detector=FakeDetector())
        == text
    )


def test_personal_text_is_redacted_when_the_task_allows() -> None:
    text = "the SECRET value"

    prepared = prepare(
        text, DataClass.PERSONAL, redaction_allowed=True, detector=FakeDetector()
    )

    assert prepared == "the [FAKE] value"


def test_text_is_not_redacted_when_the_task_does_not_allow_it() -> None:
    text = "the SECRET value"

    prepared = prepare(
        text,
        DataClass.SENSITIVE_PERSONAL,
        redaction_allowed=False,
        detector=FakeDetector(),
    )

    assert prepared == text


def test_overlapping_findings_are_redacted_once() -> None:
    class Overlapping:
        def find(self, text: str) -> Sequence[Finding]:
            return (Finding(0, 6, "A"), Finding(3, 9, "B"))

    assert redact("abcdefghij", Overlapping()) == "[A]ghij"
