import pytest

from substantiate.evaluation.citation import citation_scores, mean_citation_scores


def test_two_of_three_citations_correct_against_two_gold() -> None:
    scores = citation_scores(cited={"a", "b", "x"}, gold={"a", "b"})

    assert scores.precision == pytest.approx(2 / 3)
    assert scores.recall == pytest.approx(1.0)


def test_missing_gold_evidence_lowers_recall_only() -> None:
    scores = citation_scores(cited={"a"}, gold={"a", "b", "c", "d"})

    assert scores.precision == pytest.approx(1.0)
    assert scores.recall == pytest.approx(0.25)


def test_no_citations_with_gold_is_zero_precision() -> None:
    scores = citation_scores(cited=set(), gold={"a"})

    assert scores.precision == 0.0
    assert scores.recall == 0.0


def test_no_citations_and_no_gold_is_perfect() -> None:
    scores = citation_scores(cited=set(), gold=set())

    assert scores.precision == 1.0
    assert scores.recall == 1.0


def test_statement_level_scores_are_macro_averaged() -> None:
    statements = [({"a"}, {"a"}), ({"b", "x"}, {"b"})]  # P,R = (1,1) and (0.5,1)

    scores = mean_citation_scores(statements)

    assert scores.precision == pytest.approx(0.75)
    assert scores.recall == pytest.approx(1.0)


def test_empty_statement_list_is_rejected() -> None:
    with pytest.raises(ValueError, match="at least one"):
        mean_citation_scores([])
