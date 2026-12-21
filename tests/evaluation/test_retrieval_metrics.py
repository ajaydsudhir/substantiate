import pytest

from substantiate.evaluation.retrieval_metrics import retrieval_scores


def test_single_relevant_document_at_rank_two() -> None:
    # One query, the relevant document is ranked second.
    scores = retrieval_scores(
        qrels={"q1": {"d1": 1}},
        run={"q1": {"d2": 0.9, "d1": 0.8, "d3": 0.1}},
        ks=(1, 5),
    )

    assert scores["mrr"] == pytest.approx(0.5)
    assert scores["recall@1"] == pytest.approx(0.0)
    assert scores["recall@5"] == pytest.approx(1.0)
    # DCG = 1/log2(3); ideal DCG = 1/log2(2) = 1
    assert scores["ndcg@5"] == pytest.approx(1 / 1.5849625007211562)


def test_scores_are_averaged_over_queries() -> None:
    # q1: relevant at rank 1 (MRR 1). q2: relevant at rank 4 (MRR 0.25).
    scores = retrieval_scores(
        qrels={"q1": {"a": 1}, "q2": {"b": 1}},
        run={
            "q1": {"a": 3.0, "x": 2.0},
            "q2": {"w": 4.0, "x": 3.0, "y": 2.0, "b": 1.0},
        },
        ks=(2,),
    )

    assert scores["mrr"] == pytest.approx(0.625)
    assert scores["recall@2"] == pytest.approx(0.5)  # q1 found, q2 not in top 2


def test_default_cutoffs_are_five_and_ten() -> None:
    scores = retrieval_scores(qrels={"q": {"d": 1}}, run={"q": {"d": 1.0}})

    assert set(scores) == {"recall@5", "recall@10", "ndcg@5", "ndcg@10", "mrr"}


def test_per_query_scores_count_a_missing_query_as_zero() -> None:
    from substantiate.evaluation.retrieval_metrics import per_query_scores

    qrels = {"q1": {"d1": 1}, "q2": {"d2": 1}}
    run = {"q1": {"d1": 0.9}}  # q2 has no results

    scores = per_query_scores(qrels, run, "ndcg@10")

    assert scores["q1"] == pytest.approx(1.0)
    assert scores["q2"] == pytest.approx(0.0)
