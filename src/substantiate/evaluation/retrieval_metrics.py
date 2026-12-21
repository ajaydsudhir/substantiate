"""Retrieval metrics (recall@k, MRR, nDCG@k) computed by ranx, not by hand."""

from collections.abc import Sequence

from ranx import Qrels, Run, evaluate

# qrels: query id -> {document id: relevance grade}
# run: query id -> {document id: score}, higher score ranks first
# ranx requires plain dicts.
Judgments = dict[str, dict[str, int]]
Scores = dict[str, dict[str, float]]


def retrieval_scores(
    qrels: Judgments, run: Scores, *, ks: Sequence[int] = (5, 10)
) -> dict[str, float]:
    """Mean over queries of recall@k and nDCG@k for each k, plus MRR."""
    metrics = [f"recall@{k}" for k in ks] + [f"ndcg@{k}" for k in ks] + ["mrr"]
    scores = evaluate(Qrels.from_dict(qrels), Run.from_dict(run), metrics)
    if not isinstance(scores, dict):
        raise TypeError("ranx returned a single float for a list of metrics")
    return {name: float(value) for name, value in scores.items()}


def per_query_scores(qrels: Judgments, run: Scores, metric: str) -> dict[str, float]:
    """One score per query in qrels. A query with no run entry scores 0 (ranx)."""
    run_object = Run.from_dict(run)
    evaluate(Qrels.from_dict(qrels), run_object, [metric], make_comparable=True)
    return {query: float(score) for query, score in run_object.scores[metric].items()}
