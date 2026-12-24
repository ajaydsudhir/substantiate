import time

from substantiate.domain.budget import Usage
from substantiate.orchestration.graph import _timed


def test_node_wall_time_is_added_to_spent_seconds() -> None:
    # Regression: only model-call time was counted, so search and fetch time was free.
    def slow(_state: object) -> dict[str, object]:
        time.sleep(0.05)
        return {}

    update = _timed(slow)({})

    assert update["spent"].seconds >= 0.04


def test_model_seconds_are_not_counted_twice() -> None:
    def node(_state: object) -> dict[str, object]:
        return {"spent": Usage(seconds=3600)}  # an hour of model time, reported

    update = _timed(node)({})

    assert update["spent"].seconds == 3600
