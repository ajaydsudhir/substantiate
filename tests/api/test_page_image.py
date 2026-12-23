from collections.abc import Iterator
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from substantiate.api.app import create_app
from substantiate.domain.enums import Modality, SourceType
from substantiate.domain.evidence import (
    BoundingBox,
    Evidence,
    Location,
    Source,
    content_hash,
)
from substantiate.ingestion.page_store import PNG_SIGNATURE, PageStore, image_path_for
from substantiate.storage.repositories import EvidenceRepository, SourceRepository

PNG = PNG_SIGNATURE + b"signed-image-bytes"
PASSAGE = "Table 2 reports 41.5 percent accuracy."


@pytest.fixture
def store(tmp_path: Path) -> PageStore:
    return PageStore(tmp_path / "pages")


@pytest.fixture
def client(migrated_engine: Engine, store: PageStore) -> Iterator[TestClient]:
    with TestClient(
        create_app(engine=migrated_engine, page_store=store)
    ) as test_client:
        yield test_client


def _seed(
    engine: Engine,
    store: PageStore,
    *,
    page: int | None = None,
    crop: bool = False,
    image_path: str | None = None,
) -> dict[str, UUID]:
    """Store one source, its page or crop image, and one table cell of evidence."""
    source = Source(
        id=uuid4(),
        source_type=SourceType.PEER_REVIEWED_PAPER,
        origin=f"doi:10.1000/{uuid4().hex[:8]}",
    )
    if page is not None:
        store.save_page(source.id, page, PNG)
    if crop:
        image_path = store.save_crop(source.id, PNG)
    evidence = Evidence(
        id=uuid4(),
        source_id=source.id,
        content=PASSAGE,
        modality=Modality.TABLE,
        location=Location(page=page, section="Results", image_path=image_path),
        bbox=BoundingBox(x0=10, y0=20, x1=110, y1=40),
        extraction_method="docling",
        content_hash=content_hash(PASSAGE),
    )
    with Session(engine) as db:
        SourceRepository(db).get_or_add(source)
        EvidenceRepository(db).get_or_add(evidence)
        db.commit()
    return {"evidence": evidence.id}


def test_page_image_is_served_with_the_box_in_image_pixels(
    client: TestClient, migrated_engine: Engine, store: PageStore
) -> None:
    ids = _seed(migrated_engine, store, page=2)

    detail = client.get(f"/v1/evidence/{ids['evidence']}").json()
    image = client.get(f"/v1/evidence/{ids['evidence']}/image")

    assert image.status_code == 200
    assert image.headers["content-type"] == "image/png"
    assert image.content == PNG
    # Page images are rendered at 1.5x the PDF point size (PAGE_RENDER_SCALE).
    assert detail["image"]["box_px"] == {
        "x0": 15.0,
        "y0": 30.0,
        "x1": 165.0,
        "y1": 60.0,
    }


def test_figure_crop_is_served_without_a_box(
    client: TestClient, migrated_engine: Engine, store: PageStore
) -> None:
    ids = _seed(migrated_engine, store, crop=True)

    detail = client.get(f"/v1/evidence/{ids['evidence']}").json()

    assert detail["image"]["box_px"] is None
    assert client.get(f"/v1/evidence/{ids['evidence']}/image").content == PNG


def test_evidence_without_an_image_has_no_image_field(
    client: TestClient, migrated_engine: Engine, store: PageStore
) -> None:
    ids = _seed(migrated_engine, store)

    assert client.get(f"/v1/evidence/{ids['evidence']}").json()["image"] is None
    assert client.get(f"/v1/evidence/{ids['evidence']}/image").status_code == 404


def test_path_that_leaves_the_store_is_refused(
    client: TestClient, migrated_engine: Engine, store: PageStore
) -> None:
    ids = _seed(migrated_engine, store, image_path="../../etc/passwd")

    assert client.get(f"/v1/evidence/{ids['evidence']}/image").status_code == 404


def test_missing_image_file_is_404(
    client: TestClient, migrated_engine: Engine, store: PageStore
) -> None:
    ids = _seed(migrated_engine, store, image_path=f"{uuid4()}/page-0009.png")

    assert client.get(f"/v1/evidence/{ids['evidence']}/image").status_code == 404


def test_without_a_page_store_images_are_404(
    migrated_engine: Engine, store: PageStore
) -> None:
    ids = _seed(migrated_engine, store, page=1)
    with TestClient(create_app(migrated_engine)) as bare:
        assert bare.get(f"/v1/evidence/{ids['evidence']}/image").status_code == 404


def test_image_path_rules() -> None:
    source = uuid4()

    assert image_path_for(source, Location(page=3)) == f"{source}/page-0003.png"
    assert image_path_for(source, Location()) is None
    assert (
        image_path_for(source, Location(image_path="x/crops/a.png")) == "x/crops/a.png"
    )
