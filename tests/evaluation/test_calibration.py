from decimal import Decimal
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from substantiate.domain.budget import Budget, Limits
from substantiate.evaluation.calibration import (
    Item,
    calibrate,
    cohens_kappa,
    load_items,
    select,
)
from substantiate.evaluation.judge import AnswerJudge
from substantiate.llm.client import StructuredClient
from substantiate.llm.fake import ScriptedCompleter
from substantiate.llm.types import Tier

BUDGET = Budget(
    limits=Limits(
        max_tokens=10**6, max_cost_usd=Decimal("100"), max_calls=1000, max_seconds=1e6
    )
)


def reply(label: str) -> str:
    return f'{{"label": "{label}", "reason": "r"}}'


def test_kappa_hand_computed() -> None:
    # observed 3/4. Expected: correct 0.5*0.5 + incorrect 0.5*0.5 = 0.5.
    # kappa = (0.75 - 0.5) / (1 - 0.5) = 0.5
    gold = ["correct", "correct", "incorrect", "incorrect"]
    predicted = ["correct", "incorrect", "incorrect", "incorrect"]

    assert cohens_kappa(gold, predicted) == pytest.approx(0.5)


def test_calibrate_reports_agreement_and_confusion() -> None:
    items = [
        Item("q1", "ref1", "resp1", human_correct=True),
        Item("q2", "ref2", "resp2", human_correct=True),
        Item("q3", "ref3", "resp3", human_correct=False),
        Item("q4", "ref4", "resp4", human_correct=False),
    ]
    completer = ScriptedCompleter(
        [reply("correct"), reply("incorrect"), reply("incorrect"), reply("incorrect")]
    )
    client = StructuredClient(
        completer=completer, models={Tier.STRONG: ("openai/judge",)}
    )
    judge = AnswerJudge(client=client, generator_model="anthropic/gen")

    result, _ = calibrate(items, judge, budget=BUDGET)

    assert result.n == 4
    assert result.agreement == pytest.approx(0.75)
    assert result.confusion == {
        "correct": {"correct": 1, "incorrect": 1},
        "incorrect": {"correct": 0, "incorrect": 2},
    }


def test_select_is_seeded_and_refuses_oversize() -> None:
    items = [Item(f"q{i}", "r", "a", True) for i in range(10)]

    assert [i.question for i in select(items, size=3, seed=1)] == [
        i.question for i in select(items, size=3, seed=1)
    ]
    with pytest.raises(ValueError, match="only 10"):
        select(items, size=11, seed=0)


def test_load_items_reads_labels_and_skips_unlabelled(tmp_path: Path) -> None:
    (tmp_path / "data").mkdir()
    pq.write_table(
        pa.table(
            {
                "question": ["q1", "q2"],
                "answer": ["a1", "a2"],
                "response": ["r1", "r2"],
                "Human Passing": [1.0, None],
            }
        ),
        tmp_path / "data" / "train-00000.parquet",
    )

    items = load_items(tmp_path)

    assert items == [Item("q1", "a1", "r1", human_correct=True)]


def test_missing_data_folder_is_a_clear_error(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="no parquet files"):
        load_items(tmp_path)
