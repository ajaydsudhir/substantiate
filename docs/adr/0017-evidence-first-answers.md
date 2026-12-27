# Write answer claims only after the evidence is retrieved and verified

## Context and Problem Statement

The system must answer a query only from evidence it has found and checked. Today the decomposition step (`verification/decompose.py`, prompt `decompose-v3`) asks the model to write claims, "one statement that can be true or false", before any source is read. The answer node (`orchestration/answer.py`) then uses each claim's text as an answer sentence. The verifier and the citation check run afterwards. So the wording of an answer still comes from the model's memory, and the evidence only decides whether a sentence is kept. This decision covers the decomposition output, the sufficiency rule, the claim extraction step, and the answer drafting step. It does not cover retrieval, ingestion or the verifier's relationship labels.

## Considered Options

* Draft first, then attach evidence: the model writes the answer from its memory and the evidence is searched to support each sentence. This is the closed-book baseline B0 plus citations.
* Evidence first, then draft: the decomposition yields questions and evidence requirements only. Claims are extracted from retrieved passages, verified, and only then written into the answer.
* Template only: each verified claim is shown as its own text, with no model prose. This is evidence first, but the answer reads poorly and cannot combine claims.

## Decision Outcome

Chosen option: "Evidence first, then draft", because it is the only option where the answer's content is decided by retrieved evidence. Draft first hides failures: in a domain the model knows well, its unsupported sentences still look cited. The question-only decomposition makes coverage measurable per domain, since a question with no retrieved evidence is visible in the trace. The template-only option is kept as the fallback when drafting fails, so an answer is always produced from verified claims.

The model's memory may still be used for two things: reading the query (sense of its terms, as in `decompose-v3`) and proposing search terms. It may not supply a factual statement that reaches the answer. The closed-book baseline B0 stays in the evaluation, so the cost of this choice is measured against it.

### Consequences

* Good, because every answer sentence is a claim that a verifier found supported by a retrieved passage, and the trace shows that order.
* Good, because a domain with weak retrieval shows as insufficient evidence, not as a fluent wrong answer. This supports the generalisation goal.
* Good, because the baseline comparison in phase 12 measures the cost in answer coverage and fluency, instead of assuming it.
* Bad, because more model calls and more retrieval are needed per question, so cost and latency rise. The per-question cap (`INVESTIGATION_COST_CAP_USD`) limits this.
* Bad, because a claim extracted from a passage and then checked against the same passage can agree with its own paraphrase. The verifier must also check the claim against the other retrieved passages, and this must be tested.
* Bad, because answers may be less complete than draft-first answers when retrieval is thin. This is reported as a limitation, not hidden.
