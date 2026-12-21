import io
import tarfile
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from substantiate.domain.independence import lineage_key
from substantiate.ingestion.unidoc_corpus import (
    archive_members,
    referenced_pages,
    source_for,
)


def _parquet(path: Path, rows: list[dict[str, object]]) -> Path:
    table = pa.table(
        {
            "gt_image_paths": pa.array([r["gt"] for r in rows], pa.string()),
            "longdoc_image_paths": pa.array([r["long"] for r in rows], pa.string()),
        }
    )
    pq.write_table(table, path)
    return path


def test_referenced_pages_read_both_path_columns_and_ignore_others(
    tmp_path: Path,
) -> None:
    file = _parquet(
        tmp_path / "finance.parquet",
        [
            {
                "gt": "['images/finance/3152577/3152577_page_0014.png']",
                "long": "['images/finance/3152577/3152577_page_0001.png', "
                "'images/finance/3152577/3152577_page_0002.png']",
            },
            {"gt": "['images/finance/9/9_page_0003.png']", "long": None},
            {"gt": "not a path", "long": "[]"},
        ],
    )

    pages = referenced_pages([file])

    assert pages == {"3152577": {1, 2, 14}, "9": {3}}


def test_archive_members_skip_macos_resource_forks(tmp_path: Path) -> None:
    archive = tmp_path / "finance_pdfs.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        for name in ["finance/111.pdf", "finance/._111.pdf", "finance/notes.txt"]:
            data = b"%PDF-1.4"
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))

    assert archive_members(archive) == {"111": "finance/111.pdf"}


def test_source_origin_names_the_dataset_file_and_id_is_stable() -> None:
    first = source_for("3152577")
    second = source_for("3152577")

    assert first.origin.endswith("/finance/3152577.pdf")
    assert first.id == second.id


def test_each_document_is_its_own_work_for_lineage() -> None:
    # The lineage rule drops URL fragments, so a fragment-based origin would make
    # every document one source. Documents must stay distinct.
    keys = {lineage_key(source_for(doc).origin) for doc in ("111", "222")}

    assert len(keys) == 2
