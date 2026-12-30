from substantiate.domain.enums import (
    AnswerStatus,
    Modality,
    RelationshipType,
    VerificationStatus,
)


def test_relationship_types_match_the_six_documented_values() -> None:
    assert {member.value for member in RelationshipType} == {
        "supports",
        "contradicts",
        "partially_supports",
        "contextualizes",
        "does_not_address",
        "insufficient_information",
    }


def test_answer_statuses_match_the_answer_policy_table() -> None:
    assert {member.value for member in AnswerStatus} == {
        "strong",
        "limited",
        "contradictory",
        "outdated",
        "unreliable",
        "insufficient",
        "none",
    }


def test_verification_status_has_pending_and_four_terminal_states() -> None:
    assert {member.value for member in VerificationStatus} == {
        "pending",
        "supported",
        "partially_supported",
        "contradicted",
        "insufficient",
    }


def test_modalities_cover_every_evidence_kind_the_pipeline_reads() -> None:
    assert {member.value for member in Modality} == {
        "text",
        "table",
        "figure",
        "chart",
        "diagram",
        "image",
        "code",
        "structured_record",
        "spreadsheet_range",
        "transcript",
        "filing_fact",
        "email",
        "health_record",
        "audio",
        "video",
    }


def test_stored_modality_values_are_unchanged() -> None:
    """Rows already in the database hold these strings; renaming one breaks them."""
    assert Modality("text") is Modality.TEXT
    assert Modality("table") is Modality.TABLE
    assert Modality("figure") is Modality.FIGURE
    assert Modality("chart") is Modality.CHART
    assert Modality("code") is Modality.CODE
