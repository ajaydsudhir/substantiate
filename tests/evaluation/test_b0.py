import json
from decimal import Decimal
from pathlib import Path

from mlflow import MlflowClient

from substantiate.evaluation.b0 import (
    ANSWERS_FILE,
    SUMMARY_FILE,
    VERDICTS_FILE,
    Config,
    run_b0,
)
from substantiate.evaluation.dataset import Question
from substantiate.evaluation.judge import AnswerJudge, pinned_judge_client
from substantiate.llm.client import StructuredClient
from substantiate.llm.fake import ScriptedCompleter
from substantiate.llm.types import Tier

STRONG = ("anthropic/claude-haiku-5-5",)
QUESTIONS = [
    Question(id=str(i), dataset="t", text=f"q{i}", gold_answer=f"g{i}")
    for i in range(1, 4)
]


def answer(text: str) -> str:
    return json.dumps({"answer": text})


def verdict(label: str) -> str:
    return json.dumps({"label": label, "reason": "r"})


def config_for(tmp_path: Path) -> Config:
    return Config(size=3, seed=1, max_cost_usd=Decimal("1"), out_dir=tmp_path / "runs")


def mlflow_for(tmp_path: Path) -> MlflowClient:
    return MlflowClient(tracking_uri=f"sqlite:///{tmp_path / 'mlflow.db'}")


def test_run_answers_grades_summarises_and_logs(tmp_path: Path) -> None:
    completer = ScriptedCompleter(
        [
            answer("a1"),
            answer("a2"),
            answer("a3"),
            verdict("correct"),
            verdict("incorrect"),
            verdict("correct"),
        ]
    )
    answerer = StructuredClient(completer=completer, models={Tier.STRONG: STRONG})
    judge = AnswerJudge(
        client=pinned_judge_client(completer),
        generator_model="anthropic/claude-haiku-5-5",
    )
    config = config_for(tmp_path)

    summary = run_b0(
        QUESTIONS,
        answerer=answerer,
        strong_models=STRONG,
        judge=judge,
        config=config,
        mlflow=mlflow_for(tmp_path),
    )

    assert summary["graded"] == 3
    assert abs(summary["accuracy"] - 2 / 3) < 1e-9
    assert summary["stopped"] is None
    assert len(completer.calls) == 6
    assert completer.calls[3].model == "openai/gpt-6-luna"
    saved = json.loads((config.out_dir / SUMMARY_FILE).read_text(encoding="utf-8"))
    assert saved["graded"] == 3
    assert (config.out_dir / ANSWERS_FILE).exists()
    assert (config.out_dir / VERDICTS_FILE).exists()


def test_rerun_resumes_without_new_calls(tmp_path: Path) -> None:
    first = ScriptedCompleter(
        [
            answer("a1"),
            answer("a2"),
            answer("a3"),
            verdict("correct"),
            verdict("incorrect"),
            verdict("correct"),
        ]
    )
    config = config_for(tmp_path)
    mlflow = mlflow_for(tmp_path)
    run_b0(
        QUESTIONS,
        answerer=StructuredClient(completer=first, models={Tier.STRONG: STRONG}),
        strong_models=STRONG,
        judge=AnswerJudge(
            client=pinned_judge_client(first),
            generator_model="anthropic/claude-haiku-5-5",
        ),
        config=config,
        mlflow=mlflow,
    )

    empty = ScriptedCompleter([])  # any call here would raise
    again = run_b0(
        QUESTIONS,
        answerer=StructuredClient(completer=empty, models={Tier.STRONG: STRONG}),
        strong_models=STRONG,
        judge=AnswerJudge(
            client=pinned_judge_client(empty),
            generator_model="anthropic/claude-haiku-5-5",
        ),
        config=config,
        mlflow=mlflow,
    )

    assert empty.calls == []
    assert again["graded"] == 3
    assert abs(again["accuracy"] - 2 / 3) < 1e-9
