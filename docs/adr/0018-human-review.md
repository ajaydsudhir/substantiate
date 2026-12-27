# Human review at fixed decision points, with human choices kept below verification

## Context and Problem Statement

The README says that in v0.1.0 human oversight is inspection of evidence and trace only, with intervention added later. The owner now wants a person in the loop: to choose specific evidence for a claim, and to say whether the evidence is enough or the claim needs more. This decision covers when a run pauses, what a person may decide, and how those decisions enter the investigation. It does not cover the worker tools, the verifier labels or the sufficiency rule itself.

## Considered Options

* Review every claim: the run pauses after each verification round. Every answer is reviewed, and the cost in time is high.
* Review at fixed decision points only: the run pauses when a claim has conflicting evidence, or when the sufficiency rule fails and budget remains. The person can also ask for a review before the answer, as an option.
* Human decisions override the rule: a person can mark a claim as supported, and the rule accepts it.

## Decision Outcome

Chosen option: "Review at fixed decision points only, with human choices kept below verification", because it puts a person where the agent is uncertain and nowhere else, and it keeps the answer honest.

* A run pauses only at the decision points above, and stores its state in the session store. While paused, no worker or model call runs.
* The person can select or drop evidence among the candidates the run found. A selected passage counts as support only if the verifier labels it `supports`. The person cannot add evidence the run did not find, and cannot set a verifier label.
* The person can confirm that the evidence is enough, or ask for more search on one claim. Each request has a round limit set in settings.
* A confirmation can end the loop early, but it cannot raise the answer status above what the sufficiency rule and the draft check give. The answer states that a reviewer confirmed it.
* Every decision is a trace event with its actor, the session and the time. Only the session's own access key can decide.

### Consequences

* Good, because the agent asks for help where it is unsure, and the cost of a person is spent only there.
* Good, because no human decision can make an unsupported claim look supported, so the honesty rule of the answer policy stays.
* Good, because the decisions are recorded in the trace and can be replayed.
* Bad, because a paused run must survive a restart, so the state must be stored and restored, and a closed session must refuse a late decision.
* Bad, because a reviewer who confirms weak evidence can still shape the answer, so the answer marks confirmed claims and the trace keeps the decision for audit.
* Neutral, because the comparison with B0 and the full results run with review off, so the numbers stay automatic and comparable.
