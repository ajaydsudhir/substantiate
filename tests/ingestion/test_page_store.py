import uuid
from pathlib import Path

import pytest

from substantiate.ingestion.page_store import PageStore, PageStoreError

PNG = b"\x89PNG\r\n\x1a\n" + b"pixel-data"
SOURCE = uuid.UUID("12345678-1234-5678-1234-567812345678")


@pytest.fixture
def store(tmp_path: Path) -> PageStore:
    return PageStore(tmp_path / "pages")


def test_page_path_resolves_to_the_stored_image(store: PageStore) -> None:
    relative = store.save_page(SOURCE, 7, PNG)

    assert relative == f"{SOURCE}/page-0007.png"
    assert store.resolve(relative).read_bytes() == PNG


def test_crop_is_named_by_its_bytes(store: PageStore) -> None:
    first = store.save_crop(SOURCE, PNG)
    second = store.save_crop(SOURCE, PNG)
    other = store.save_crop(SOURCE, PNG + b"x")

    assert first == second
    assert first != other
    assert store.resolve(first).read_bytes() == PNG


def test_non_png_bytes_are_refused(store: PageStore) -> None:
    with pytest.raises(PageStoreError, match="only PNG"):
        store.save_page(SOURCE, 1, b"GIF89a....")


def test_page_numbers_start_at_one(store: PageStore) -> None:
    with pytest.raises(ValueError):
        store.save_page(SOURCE, 0, PNG)


@pytest.mark.parametrize(
    "hostile",
    ["../outside.png", "/etc/passwd", f"{SOURCE}/../../escape.png"],
)
def test_paths_that_leave_the_store_are_refused(store: PageStore, hostile: str) -> None:
    with pytest.raises(PageStoreError):
        store.resolve(hostile)


def test_symlink_pointing_outside_the_store_is_refused(
    store: PageStore, tmp_path: Path
) -> None:
    secret = tmp_path / "secret.png"
    secret.write_bytes(PNG)
    link_dir = store.root / "links"
    link_dir.mkdir()
    (link_dir / "leak.png").symlink_to(secret)

    with pytest.raises(PageStoreError):
        store.resolve("links/leak.png")


def test_missing_image_is_reported(store: PageStore) -> None:
    with pytest.raises(FileNotFoundError):
        store.resolve(f"{SOURCE}/page-0001.png")


def test_no_temporary_file_is_left_after_a_write(store: PageStore) -> None:
    relative = store.save_page(SOURCE, 2, PNG)

    leftovers = list(store.resolve(relative).parent.glob("*.tmp"))
    assert leftovers == []
