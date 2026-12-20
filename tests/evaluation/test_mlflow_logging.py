from pathlib import Path

from mlflow import MlflowClient

from substantiate.evaluation.mlflow_logging import config_hash, log_run


def test_config_hash_ignores_key_order() -> None:
    a = {"model": "openai/x", "prompt": "judge-v1", "k": 5}
    b = {"k": 5, "prompt": "judge-v1", "model": "openai/x"}

    assert config_hash(a) == config_hash(b)


def test_config_hash_changes_with_value() -> None:
    assert config_hash({"k": 5}) != config_hash({"k": 6})


def test_log_run_writes_finished_run_to_file_store(tmp_path: Path) -> None:
    client = MlflowClient(tracking_uri=f"sqlite:///{tmp_path / 'mlflow.db'}")

    run_id = log_run(
        client,
        experiment_name="unit",
        run_name="B0-dev",
        params={"config_hash": "abc", "judge_prompt": "judge-v1"},
        metrics={"accuracy": 0.5, "cost_usd": 0.01, "latency_s": 1.25},
    )

    run = client.get_run(run_id)
    assert run.info.status == "FINISHED"
    assert run.info.run_name == "B0-dev"
    assert run.data.params == {"config_hash": "abc", "judge_prompt": "judge-v1"}
    assert run.data.metrics == {"accuracy": 0.5, "cost_usd": 0.01, "latency_s": 1.25}


def test_log_run_reuses_existing_experiment(tmp_path: Path) -> None:
    client = MlflowClient(tracking_uri=f"sqlite:///{tmp_path / 'mlflow.db'}")

    first = log_run(
        client, experiment_name="same", run_name="r1", params={}, metrics={}
    )
    second = log_run(
        client, experiment_name="same", run_name="r2", params={}, metrics={}
    )

    assert (
        client.get_run(first).info.experiment_id
        == client.get_run(second).info.experiment_id
    )
