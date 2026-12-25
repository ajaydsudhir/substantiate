from uuid import UUID, uuid4

import httpx
import pytest

from substantiate.agents.web_images import WebImages
from substantiate.ingestion.fetcher import FetchResult, TooLarge
from substantiate.ingestion.page_store import PageStoreError
from substantiate.retrieval.interfaces import WebImage
from substantiate.retrieval.providers.base import ProviderError

PNG = b"\x89PNG\r\n\x1a\nfake"
PAGE = "https://example.org/docs"


class FakeSearch:
    def __init__(self, images=None, error: Exception | None = None) -> None:
        self._images = images or []
        self._error = error

    def search_images(self, query: str) -> list[WebImage]:
        if self._error is not None:
            raise self._error
        return list(self._images)


class FakeFetcher:
    def __init__(self, replies: dict[str, FetchResult | Exception]) -> None:
        self._replies = replies
        self.requested: list[str] = []

    def fetch(self, url: str) -> FetchResult:
        self.requested.append(url)
        reply = self._replies[url]
        if isinstance(reply, Exception):
            raise reply
        return reply


class FakeIngest:
    def __init__(self, error: Exception | None = None) -> None:
        self.calls: list[tuple[WebImage, bytes]] = []
        self._error = error

    def __call__(self, image: WebImage, png: bytes) -> UUID:
        self.calls.append((image, png))
        if self._error is not None:
            raise self._error
        self.issued = uuid4()
        return self.issued


def _image(name: str) -> WebImage:
    return WebImage(
        url=f"https://example.org/{name}.png", description=name, page_url=PAGE
    )


def _png(url: str) -> FetchResult:
    return FetchResult(url=url, status=200, content_type="image/png", body=PNG)


def test_fetched_png_becomes_a_candidate_with_its_stored_evidence_id() -> None:
    image = _image("fig1")
    ingest = FakeIngest()
    source = WebImages(
        search=FakeSearch([image]),
        fetcher=FakeFetcher({image.url: _png(image.url)}),
        ingest=ingest,
    )

    candidates, gaps = source("does tool X have a limit table")

    assert gaps == ()
    assert len(candidates) == 1
    assert candidates[0].image == PNG
    assert ingest.calls == [(image, PNG)]
    assert candidates[0].evidence_id == ingest.issued


def test_only_the_first_limit_images_are_fetched() -> None:
    images = [_image("a"), _image("b"), _image("c")]
    fetcher = FakeFetcher({i.url: _png(i.url) for i in images})
    source = WebImages(
        search=FakeSearch(images), fetcher=fetcher, ingest=FakeIngest(), limit=2
    )

    candidates, _ = source("q")

    assert len(candidates) == 2
    assert fetcher.requested == [images[0].url, images[1].url]


def test_a_non_png_image_is_a_gap_and_is_not_stored() -> None:
    image = _image("photo")
    jpeg = FetchResult(url=image.url, status=200, content_type="image/jpeg", body=b"x")
    ingest = FakeIngest()
    source = WebImages(
        search=FakeSearch([image]),
        fetcher=FakeFetcher({image.url: jpeg}),
        ingest=ingest,
    )

    candidates, gaps = source("q")

    assert candidates == ()
    assert gaps == ("web image is not PNG: image/jpeg",)
    assert ingest.calls == []


def test_a_refused_fetch_is_a_gap_and_the_others_still_count() -> None:
    bad, good = _image("bad"), _image("good")
    source = WebImages(
        search=FakeSearch([bad, good]),
        fetcher=FakeFetcher({bad.url: TooLarge("big"), good.url: _png(good.url)}),
        ingest=FakeIngest(),
    )

    candidates, gaps = source("q")

    assert len(candidates) == 1
    assert gaps == ("web image not fetched: TooLarge",)


def test_a_store_failure_is_a_gap() -> None:
    image = _image("fig")
    source = WebImages(
        search=FakeSearch([image]),
        fetcher=FakeFetcher({image.url: _png(image.url)}),
        ingest=FakeIngest(error=PageStoreError("only PNG images are stored")),
    )

    candidates, gaps = source("q")

    assert candidates == ()
    assert gaps == ("web image not stored: only PNG images are stored",)


@pytest.mark.parametrize(
    "error",
    [ProviderError("TAVILY_API_KEY is not set"), httpx.ConnectError("down")],
)
def test_a_failed_search_is_one_gap_and_no_fetch(error: Exception) -> None:
    fetcher = FakeFetcher({})
    source = WebImages(
        search=FakeSearch(error=error), fetcher=fetcher, ingest=FakeIngest()
    )

    candidates, gaps = source("q")

    assert candidates == ()
    assert gaps == (f"web image search failed: {type(error).__name__}",)
    assert fetcher.requested == []


def test_limit_below_one_is_refused() -> None:
    with pytest.raises(ValueError):
        WebImages(
            search=FakeSearch(), fetcher=FakeFetcher({}), ingest=FakeIngest(), limit=0
        )
