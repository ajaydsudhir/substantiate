from substantiate.domain.enums import (
    AnswerStatus,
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
