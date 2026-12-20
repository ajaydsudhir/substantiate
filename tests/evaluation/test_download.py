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
