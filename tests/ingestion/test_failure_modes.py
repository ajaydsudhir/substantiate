"""Failure modes: each bad input is refused or handled, none crashes the run."""

from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest

from substantiate.ingestion.chunker import chunk
from substantiate.ingestion.fetcher import Fetcher, TooLarge, TransportFailure
from substantiate.ingestion.html_parser import parse_html
from substantiate.ingestion.job import read_checkpoint, run_checkpointed
from substantiate.ingestion.pages import route_pages


def _no_check(url: str) -> None:
    """Mock transport tests; the address check lives in test_addresses."""


def _fetcher(transport: httpx.BaseTransport, *, max_bytes: int = 20_000_000) -> Fetcher:
    return Fetcher(
        httpx.Client(transport=transport),
        check_url=_no_check,
        min_interval_s=0.0,
        max_bytes=max_bytes,
    )


def test_timeout_becomes_transport_failure() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        raise httpx.ReadTimeout("timed out", request=request)

    with pytest.raises(TransportFailure, match="timed out"):
        _fetcher(httpx.MockTransport(handler)).fetch("https://slow.example/doc")


class _ChunkedStream(httpx.SyncByteStream):
    """Streams without Content-Length, so only the running byte count can stop it."""

    def __init__(self, chunks: list[bytes]) -> None:
        self._chunks = chunks

    def __iter__(self) -> Iterator[bytes]:
        yield from self._chunks


def test_huge_stream_without_content_length_is_refused() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(
            200,
            headers={"content-type": "text/plain"},
            stream=_ChunkedStream([b"x" * 1000] * 50),
        )

    fetcher = _fetcher(httpx.MockTransport(handler), max_bytes=10_000)
    with pytest.raises(TooLarge, match="exceeds 10000 bytes"):
        fetcher.fetch("https://big.example/doc")


def test_bad_encoding_is_replaced_not_raised() -> None:
    elements = parse_html(b"<p>caf\xff \xfe</p>", charset="no-such-charset")

    assert len(elements) == 1
    assert "caf" in elements[0].text
    assert "\ufffd" in elements[0].text


def test_empty_page_yields_no_units_and_is_routed_as_image_only() -> None:
    assert chunk([]) == []

    route = route_pages(2, [])

    assert route.image_only_pages == (1, 2)
    assert route.text_pages == ()


def test_corrupt_pdf_raises_parse_error() -> None:
    pytest.importorskip("docling", reason="needs the ml dependency group")
    from substantiate.ingestion.parsers.pdf import PdfParseError, convert_pdf

    with pytest.raises(PdfParseError):
        convert_pdf(b"this is not a pdf", "broken.pdf")


def test_corrupt_pdf_in_job_is_recorded_and_run_continues(tmp_path: Path) -> None:
    def run_one(key: str) -> dict[str, object]:
        if key == "broken":
            raise ValueError("stand-in for PdfParseError")
        return {"units": 1}

    checkpoint = tmp_path / "run.jsonl"
    summary = run_checkpointed(
        ["broken", "good"],
        run_one,
        checkpoint=checkpoint,
        failure_types=(ValueError,),
    )

    assert summary.failed == ["broken"]
    assert summary.done == ["good"]
    assert read_checkpoint(checkpoint)["broken"] == "failed"


def test_malformed_content_length_still_hits_the_stream_cap() -> None:
    # Regression: int() on a bad Content-Length raised ValueError, outside FetchError.
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(
            200,
            headers={"content-type": "text/plain", "content-length": "twelve"},
            stream=_ChunkedStream([b"x" * 1000] * 50),
        )

    fetcher = _fetcher(httpx.MockTransport(handler), max_bytes=10_000)
    with pytest.raises(TooLarge, match="exceeds 10000 bytes"):
        fetcher.fetch("https://bad-header.example/doc")


def test_bad_compressed_body_becomes_transport_failure() -> None:
    # Regression: DecodingError is not a TransportError, so it escaped FetchError.
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(
            200,
            headers={"content-type": "text/plain", "content-encoding": "gzip"},
            content=b"not gzip at all",
        )

    with pytest.raises(TransportFailure):
        _fetcher(httpx.MockTransport(handler)).fetch("https://gzip.example/doc")
