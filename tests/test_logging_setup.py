import json
from collections.abc import Iterator

import pytest
import structlog
from structlog.contextvars import clear_contextvars

from substantiate.logging_setup import bind_log_ids, configure_logging


@pytest.fixture(autouse=True)
def _reset_logging() -> Iterator[None]:
    configure_logging()
    yield
    clear_contextvars()
    structlog.reset_defaults()


def test_log_line_contains_request_and_investigation_ids(
    capsys: pytest.CaptureFixture[str],
) -> None:
    bind_log_ids(request_id="req-123", investigation_id="inv-456")

    structlog.get_logger().info("claim checked")

    record = json.loads(capsys.readouterr().out.strip())
    assert record["event"] == "claim checked"
    assert record["level"] == "info"
    assert record["request_id"] == "req-123"
    assert record["investigation_id"] == "inv-456"


def test_ids_are_omitted_when_not_bound(
    capsys: pytest.CaptureFixture[str],
) -> None:
    structlog.get_logger().info("startup")

    record = json.loads(capsys.readouterr().out.strip())
    assert "request_id" not in record
    assert "investigation_id" not in record
