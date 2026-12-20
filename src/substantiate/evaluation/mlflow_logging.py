"""Log one evaluation run to MLflow: config hash, model ids, prompt versions,
metrics, cost and latency.

Uses MlflowClient, not the fluent API, so no global active run is set. The
store is chosen by tracking_uri: a sqlite:/// URI in tests, an HTTP URI for the
compose service (Postgres-backed).
"""

import hashlib
import json
from collections.abc import Mapping
from typing import Any

from mlflow import MlflowClient


def config_hash(config: Mapping[str, Any]) -> str:
    """sha256 of canonical JSON. Same config, same hash, regardless of key order."""
    canonical = json.dumps(config, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def log_run(
    client: MlflowClient,
    *,
    experiment_name: str,
    run_name: str,
    params: Mapping[str, Any],
    metrics: Mapping[str, float],
) -> str:
    """Create a run, log params and metrics, mark FINISHED. Returns the run id."""
    experiment = client.get_experiment_by_name(experiment_name)
    experiment_id = (
        experiment.experiment_id
        if experiment is not None
        else client.create_experiment(experiment_name)
    )
    run = client.create_run(experiment_id, run_name=run_name)
    run_id = run.info.run_id
    for key, value in params.items():
        client.log_param(run_id, key, value)
    for key, value in metrics.items():
        client.log_metric(run_id, key, float(value))
    client.set_terminated(run_id, status="FINISHED")
    return run_id
