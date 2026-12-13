from substantiate.domain.enums import AnswerStatus, VerificationStatus
from substantiate.domain.sufficiency import Decision, Outcome, SufficiencyState
from substantiate.domain.temporal import TemporalStatus

_SUPPORTED = {VerificationStatus.SUPPORTED, VerificationStatus.PARTIALLY_SUPPORTED}
_STALE = {TemporalStatus.OUTDATED, TemporalStatus.OUTSIDE_SCOPE}


def answer_status(state: SufficiencyState, decision: Decision) -> AnswerStatus:
    """Name the answer policy case from the verified state.

    Checked in this order, first match wins:
    contradictory, outdated, none, unreliable, insufficient, strong, limited.
    """
    claims = state.claims

    if any(c.status is VerificationStatus.CONTRADICTED for c in claims):
        return AnswerStatus.CONTRADICTORY
    if any(c.temporal.status in _STALE for c in claims):
        return AnswerStatus.OUTDATED

    supported = [c for c in claims if c.status in _SUPPORTED]
    if not supported:
        return AnswerStatus.NONE
    if any(not c.has_credible_support for c in supported):
        return AnswerStatus.UNRELIABLE
    if any(c.status is VerificationStatus.INSUFFICIENT for c in claims):
        return AnswerStatus.INSUFFICIENT

    all_fully_supported = all(c.status is VerificationStatus.SUPPORTED for c in claims)
    if decision.outcome is Outcome.SUFFICIENT and all_fully_supported:
        return AnswerStatus.STRONG
    return AnswerStatus.LIMITED
