from uuid import UUID

from substantiate.domain.enums import VerificationStatus
from substantiate.verification.citation import (
    AnswerClaim,
    check_citations,
    verified_pairs,
)

CLAIM_A = UUID("00000000-0000-4000-8000-00000000000a")
CLAIM_B = UUID("00000000-0000-4000-8000-00000000000b")
EV_1 = UUID("00000000-0000-4000-8000-000000000001")
EV_2 = UUID("00000000-0000-4000-8000-000000000002")


def supported() -> frozenset[tuple[UUID, UUID]]:
    return verified_pairs(
        [
            (CLAIM_A, EV_1, VerificationStatus.SUPPORTED),
            (CLAIM_B, EV_2, VerificationStatus.PARTIALLY_SUPPORTED),
            (CLAIM_B, EV_1, VerificationStatus.CONTRADICTED),
        ]
    )


def test_only_supporting_verdicts_count_as_verified() -> None:
    assert supported() == {(CLAIM_A, EV_1), (CLAIM_B, EV_2)}


def test_fully_cited_answer_passes() -> None:
    answer = [
        AnswerClaim("A holds.", CLAIM_A, (EV_1,)),
        AnswerClaim("B holds in part.", CLAIM_B, (EV_2,)),
    ]
    assert check_citations(answer, supported()).ok


def test_uncited_sentence_is_flagged() -> None:
    check = check_citations([AnswerClaim("No source here.", CLAIM_A)], supported())
    assert check.uncited == ("No source here.",)
    assert not check.ok


def test_sentence_with_no_claim_link_is_uncited_even_if_it_has_citations() -> None:
    check = check_citations(
        [AnswerClaim("Linked to nothing.", None, (EV_1,))], supported()
    )
    assert check.uncited == ("Linked to nothing.",)


def test_citation_to_evidence_that_contradicts_is_unverified() -> None:
    # EV_1 supports CLAIM_A but contradicts CLAIM_B: citing it for B is not verified.
    check = check_citations([AnswerClaim("B via EV_1.", CLAIM_B, (EV_1,))], supported())
    assert check.unverified == (("B via EV_1.", EV_1),)


def test_citation_to_evidence_verified_for_another_claim_is_unverified() -> None:
    check = check_citations([AnswerClaim("A via EV_2.", CLAIM_A, (EV_2,))], supported())
    assert check.unverified == (("A via EV_2.", EV_2),)
