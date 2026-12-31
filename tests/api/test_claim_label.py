"""The answer's claims say a person confirmed them, and never imply a verification
(task 11.5)."""

from uuid import uuid4

from substantiate.api.schemas import AnswerClaimOut
from substantiate.domain.claims import Claim


def test_a_confirmed_claim_is_flagged_without_a_verification_status_change() -> None:
    claim = Claim(
        id=uuid4(),
        investigation_id=uuid4(),
        text="Tool X supports JSON output.",
        claim_type="fact",
        human_confirmed=True,
    )

    body = AnswerClaimOut.of(claim, [], {}).model_dump(mode="json")

    assert body["human_confirmed"] is True
    assert body["verification_status"] == "pending"
