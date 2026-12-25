import hashlib
import io
import tarfile
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from substantiate.evaluation import download as module


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, object]]:
    recorded: list[dict[str, object]] = []

    def fake_snapshot_download(repo_id: str, **kwargs: object) -> str:
        recorded.append({"repo_id": repo_id, **kwargs})
        return "unused"

    monkeypatch.setattr(module, "snapshot_download", fake_snapshot_download)
    return recorded


def test_open_dataset_downloads_only_its_patterns(
    tmp_path: Path, calls: list[dict[str, object]]
) -> None:
    target = module.download("mmdocrag", data_root=tmp_path, token=None)

    assert target == tmp_path / "mmdocrag"
    (call,) = calls
    assert call["repo_id"] == "MMDocIR/MMDocRAG"
    assert call["allow_patterns"] == ["evaluation_15.jsonl"]
    assert call["local_dir"] == tmp_path / "mmdocrag"
    assert call["repo_type"] == "dataset"


def test_gated_dataset_without_token_is_refused(
    tmp_path: Path, calls: list[dict[str, object]]
) -> None:
    with pytest.raises(module.MissingTokenError, match="HF_TOKEN"):
        module.download("unidoc", data_root=tmp_path, token=None)

    assert calls == []


def test_gated_dataset_with_token_is_downloaded(
    tmp_path: Path, calls: list[dict[str, object]]
) -> None:
    module.download("unidoc", data_root=tmp_path, token="hf_test")

    assert calls[0]["token"] == "hf_test"


def test_all_skips_gated_without_token_and_succeeds(
    tmp_path: Path, calls: list[dict[str, object]], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("HF_TOKEN", raising=False)
    # "all" also fetches release archives and sheets. Stub them: no network in tests.
    monkeypatch.setattr(module, "download_raw", lambda name, data_root: data_root)
    monkeypatch.setattr(module, "download_sheet", lambda name, data_root: data_root)

    status = module.main(["all", "--root", str(tmp_path)])

    repos = {call["repo_id"] for call in calls}
    assert "Salesforce/UniDoc-Bench" not in repos
    assert "MMDocIR/MMDocRAG" in repos
    assert status == 0


def test_naming_gated_dataset_without_token_exits_two(
    tmp_path: Path, calls: list[dict[str, object]], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("HF_TOKEN", raising=False)

    assert module.main(["unidoc", "--root", str(tmp_path)]) == 2


def test_unknown_name_is_rejected(calls: list[dict[str, object]]) -> None:
    with pytest.raises(SystemExit):
        module.main(["nonsense"])


def test_wikicontradict_downloads_its_single_csv(
    tmp_path: Path, calls: list[dict[str, object]]
) -> None:
    module.download("wikicontradict", data_root=tmp_path, token=None)

    (call,) = calls
    assert call["repo_id"] == "ibm-research/Wikipedia_contradict_benchmark"
    assert call["allow_patterns"] == ["WikiContradict_dataset_v1_rag_qa.csv"]


class FakeResponse:
    def __init__(self, body: bytes) -> None:
        self.content = body

    def raise_for_status(self) -> None:
        return None


@dataclass
class Sheet:
    body: bytes = b"banner\n\nid,split\n0,TEST\n"
    urls: list[str] = field(default_factory=list)


@pytest.fixture
def sheet(monkeypatch: pytest.MonkeyPatch) -> Sheet:
    served = Sheet()

    def fake_get(url: str, **_: object) -> FakeResponse:
        served.urls.append(url)
        return FakeResponse(served.body)

    monkeypatch.setattr(module.httpx, "get", fake_get)
    return served


def test_sheet_export_writes_csv_and_sha256(tmp_path: Path, sheet: Sheet) -> None:
    target = module.download_sheet("freshqa", data_root=tmp_path)

    assert target == tmp_path / "freshqa"
    assert (target / "freshqa.csv").read_bytes() == sheet.body
    snapshot = (target / "SNAPSHOT.txt").read_text(encoding="utf-8")
    assert "sha256 " in snapshot
    assert sheet.urls[0].endswith("/export?format=csv")


def test_existing_sheet_snapshot_is_kept(tmp_path: Path, sheet: Sheet) -> None:
    module.download_sheet("freshqa", data_root=tmp_path)
    sheet.body = b"changed upstream\n"

    module.download_sheet("freshqa", data_root=tmp_path)

    assert (tmp_path / "freshqa" / "freshqa.csv").read_bytes().startswith(b"banner")
    assert len(sheet.urls) == 1  # no second request


def test_html_instead_of_csv_is_refused(tmp_path: Path, sheet: Sheet) -> None:
    sheet.body = b"<!DOCTYPE html><html>sign in</html>"

    with pytest.raises(module.SheetError, match="share the sheet"):
        module.download_sheet("freshqa", data_root=tmp_path)
    assert not (tmp_path / "freshqa" / "freshqa.csv").exists()


def _archive(members: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        for name, data in members.items():
            info = tarfile.TarInfo(name=name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


@dataclass
class Archive:
    """What the fake server sends, and how many times it was asked."""

    body: bytes = b""
    gets: int = 0


class _Streamed:
    def __init__(self, body: bytes) -> None:
        self._body = body

    def __enter__(self) -> _Streamed:
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def raise_for_status(self) -> None:
        return None

    def iter_bytes(self) -> list[bytes]:
        return [self._body]


@pytest.fixture
def release(monkeypatch: pytest.MonkeyPatch) -> Archive:
    archive = Archive()

    def fake_stream(method: str, url: str, **_: object) -> _Streamed:
        archive.gets += 1
        return _Streamed(archive.body)

    monkeypatch.setattr(module.httpx, "stream", fake_stream)
    return archive


def test_release_archive_is_extracted_with_a_manifest(
    tmp_path: Path, release: Archive
) -> None:
    release.body = _archive(
        {
            "x/corpus.jsonl": b"{}\n",
            "x/claims_train.jsonl": b"[]\n",
            "x/claims_dev.jsonl": b"[]\n",
            "x/other": b"no",
        }
    )

    target = module.download_raw("scifact", data_root=tmp_path)

    assert (target / "corpus.jsonl").read_bytes() == b"{}\n"
    assert not (target / "other").exists()
    manifest = (target / module.MANIFEST).read_text(encoding="utf-8")
    assert f"{hashlib.sha256(b'{}' + b'\n').hexdigest()}  corpus.jsonl" in manifest
    assert not list(target.glob("*.part"))


def test_intact_release_is_not_downloaded_again(
    tmp_path: Path, release: Archive
) -> None:
    release.body = _archive(
        {
            "corpus.jsonl": b"a\n",
            "claims_train.jsonl": b"b\n",
            "claims_dev.jsonl": b"c\n",
        }
    )
    module.download_raw("scifact", data_root=tmp_path)
    module.download_raw("scifact", data_root=tmp_path)

    assert release.gets == 1


def test_altered_member_is_extracted_again(tmp_path: Path, release: Archive) -> None:
    release.body = _archive(
        {
            "corpus.jsonl": b"a\n",
            "claims_train.jsonl": b"b\n",
            "claims_dev.jsonl": b"c\n",
        }
    )
    target = module.download_raw("scifact", data_root=tmp_path)
    (target / "corpus.jsonl").write_bytes(b"corrupted\n")

    module.download_raw("scifact", data_root=tmp_path)

    assert release.gets == 2
    assert (target / "corpus.jsonl").read_bytes() == b"a\n"


def test_archive_missing_a_member_is_an_error(tmp_path: Path, release: Archive) -> None:
    release.body = _archive({"corpus.jsonl": b"a\n"})

    with pytest.raises(RuntimeError, match="lacks"):
        module.download_raw("scifact", data_root=tmp_path)
    assert not (tmp_path / "scifact" / module.MANIFEST).exists()


@dataclass
class Hub:
    files: dict[str, bytes] = field(
        default_factory=lambda: {"evaluation_15.jsonl": b'{"q": 1}\n'}
    )
    downloads: int = 0


@pytest.fixture
def hub(monkeypatch: pytest.MonkeyPatch) -> Hub:
    """A fake hub: snapshot_download writes its files and a hub cache folder."""
    served = Hub()

    def fake_snapshot_download(repo_id: str, **kwargs: object) -> str:
        served.downloads += 1
        target = Path(str(kwargs["local_dir"]))
        for rel, body in served.files.items():
            path = target / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(body)
        cache = target / ".cache" / "huggingface"
        cache.mkdir(parents=True, exist_ok=True)
        (cache / "meta").write_text("hub metadata", encoding="utf-8")
        return str(target)

    monkeypatch.setattr(module, "snapshot_download", fake_snapshot_download)
    return served


def _manifest_text(target: Path) -> str:
    return (target / module.MANIFEST).read_text(encoding="utf-8")


def test_hub_download_writes_a_sha256_manifest_of_its_files(
    tmp_path: Path, hub: Hub
) -> None:
    target = module.download("mmdocrag", data_root=tmp_path, token=None)

    digest = hashlib.sha256(hub.files["evaluation_15.jsonl"]).hexdigest()
    assert _manifest_text(target) == f"{digest}  evaluation_15.jsonl\n"


def test_rerun_with_unchanged_files_keeps_the_manifest(
    tmp_path: Path, hub: Hub
) -> None:
    first = module.download("mmdocrag", data_root=tmp_path, token=None)
    recorded = _manifest_text(first)

    module.download("mmdocrag", data_root=tmp_path, token=None)

    assert _manifest_text(first) == recorded


def test_local_change_is_refused_on_rerun_before_any_download(
    tmp_path: Path, hub: Hub
) -> None:
    target = module.download("mmdocrag", data_root=tmp_path, token=None)
    (target / "evaluation_15.jsonl").write_bytes(b"tampered\n")
    before = hub.downloads

    with pytest.raises(module.SnapshotIntegrityError, match="evaluation_15.jsonl"):
        module.download("mmdocrag", data_root=tmp_path, token=None)
    assert hub.downloads == before


def test_upstream_change_is_refused_and_names_the_file(
    tmp_path: Path, hub: Hub
) -> None:
    module.download("mmdocrag", data_root=tmp_path, token=None)
    hub.files["evaluation_15.jsonl"] = b'{"q": 2}\n'

    with pytest.raises(module.SnapshotIntegrityError, match="upstream changed"):
        module.download("mmdocrag", data_root=tmp_path, token=None)


def test_main_reports_an_integrity_failure_with_exit_two(
    tmp_path: Path, hub: Hub, capsys: pytest.CaptureFixture[str]
) -> None:
    module.download("mmdocrag", data_root=tmp_path, token=None)
    (tmp_path / "mmdocrag" / "evaluation_15.jsonl").write_bytes(b"tampered\n")

    status = module.main(["mmdocrag", "--root", str(tmp_path)])

    assert status == 2
    assert "changed on disk" in capsys.readouterr().out
