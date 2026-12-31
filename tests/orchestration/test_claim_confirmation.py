"""Claims a person confirmed are marked when the run finishes (task 11.5)."""

from uuid import uuid4

from substantiate.domain.claims import Claim
from substantiate.orchestration.run import mark_human_confirmed


def _claim(text: str) -> Claim:
    return Claim(id=uuid4(), investigation_id=uuid4(), text=text, claim_type="fact")


def test_only_the_confirmed_claims_are_marked() -> None:
    confirmed, other = _claim("confirmed"), _claim("other")

    marked = mark_human_confirmed((confirmed, other), [confirmed.id])

    assert [claim.human_confirmed for claim in marked] == [True, False]
    assert marked[0].text == "confirmed"
    # The system's verdict stays pending: a person confirmed, nothing was verified.
    assert marked[0].verification_status.value == "pending"


def test_no_confirmations_marks_nothing() -> None:
    claim = _claim("only")

    [marked] = mark_human_confirmed((claim,), [])

    assert marked.human_confirmed is False
