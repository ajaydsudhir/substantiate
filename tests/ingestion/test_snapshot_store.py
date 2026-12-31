"""Web snapshots in the page store (task 10.8): the fetched bytes, kept per source."""

from pathlib import Path
from uuid import UUID, uuid4

import pytest

from substantiate.ingestion.page_store import PageStore, PageStoreError


def must_find(store: PageStore, source_id: UUID) -> Path:
    found = store.find_snapshot(source_id)
    assert found is not None, "no snapshot stored"
    return found


HTML = b"<html><body><p>Tool X returns JSON.</p></body></html>"
PDF = b"%PDF-1.7\n%test\n"


def test_html_snapshot_is_kept_under_its_source(tmp_path: Path) -> None:
    store = PageStore(tmp_path)
    source_id = uuid4()

    relative = store.save_snapshot(source_id, HTML, "html")

    assert relative == f"{source_id}/snapshot.html"
    assert must_find(store, source_id).read_bytes() == HTML


def test_pdf_snapshot_is_kept_as_pdf(tmp_path: Path) -> None:
    store = PageStore(tmp_path)
    source_id = uuid4()

    store.save_snapshot(source_id, PDF, "pdf")

    assert must_find(store, source_id).name == "snapshot.pdf"


def test_a_source_without_a_snapshot_finds_nothing(tmp_path: Path) -> None:
    assert PageStore(tmp_path).find_snapshot(uuid4()) is None


def test_a_second_snapshot_of_the_same_source_replaces_the_first(
    tmp_path: Path,
) -> None:
    store = PageStore(tmp_path)
    source_id = uuid4()
    store.save_snapshot(source_id, HTML, "html")

    store.save_snapshot(source_id, PDF, "pdf")

    assert must_find(store, source_id).name == "snapshot.pdf"
    assert not (tmp_path / str(source_id) / "snapshot.html").exists()


def test_an_unknown_snapshot_kind_is_refused(tmp_path: Path) -> None:
    with pytest.raises(PageStoreError):
        PageStore(tmp_path).save_snapshot(uuid4(), b"<script>", "svg")
