import json
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from substantiate.domain.budget import Budget, Limits
from substantiate.evaluation import gapset
from substantiate.evaluation.gapset import Topic, page_text
from substantiate.ingestion.fetcher import FetchError
from substantiate.llm.client import StructuredClient
from substantiate.llm.fake import ScriptedCompleter
from substantiate.llm.types import Tier

AS_OF = date(2026, 12, 1)
MODEL = "fake/strong"
URL = "https://arxiv.org/abs/2206.07682"
OTHER = "https://arxiv.org/abs/2304.15004"
SENTENCE = "Emergent abilities appear sharply at a threshold scale."
PAGE = f"<html><body><p>{SENTENCE}</p><p>Other text.</p></body></html>".encode()


def budget(max_calls: int = 50) -> Budget:
    return Budget(
        limits=Limits(
            max_tokens=100_000,
            max_cost_usd=Decimal("5"),
            max_calls=max_calls,
            max_seconds=600.0,
        )
    )


def client_for(completer: ScriptedCompleter) -> StructuredClient:
    return StructuredClient(completer=completer, models={Tier.STRONG: (MODEL,)})


def reply(quote: str, *, source: str = URL, status: str = "contradictory") -> str:
    return json.dumps(
        {
            "items": [
                {
                    "question": "Do emergent abilities appear sharply at a threshold?",
                    "gold_answer": "The source disputes it.",
                    "answer_status": status,
                    "evidence": [{"source_url": source, "quote": quote}],
                }
            ]
        }
    )


def topic(topic_id: str = "emergent-abilities", *urls: str) -> Topic:
    return Topic(
        id=topic_id,
        status="disputed",
        claim="Abilities emerge suddenly.",
        sources=urls or (URL,),
    )


def fetch_from(pages: dict[str, bytes]) -> Callable[[str], str]:
    def fetch(url: str) -> str:
        if url not in pages:
            raise FetchError(f"{url}: not recorded")
        return page_text(pages[url])

    return fetch


def read_rows(path: Path) -> list[dict[str, object]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text("utf-8").splitlines()]


def test_quote_copied_from_snapshot_becomes_a_draft_row(tmp_path: Path) -> None:
    completer = ScriptedCompleter([reply(SENTENCE)])
    out = tmp_path / "drafts.jsonl"

    rejections, _ = gapset.run_drafting(
        [topic()],
        client=client_for(completer),
        fetch=fetch_from({URL: PAGE}),
        out=out,
        as_of=AS_OF,
        budget=budget(),
    )

    (row,) = read_rows(out)
    assert rejections == []
    assert row["status"] == "draft"
    assert row["id"] == "emergent-abilities-01"
    assert row["answer_date"] == "2026-12-01"
    assert row["answer_status"] == "contradictory"
    assert row["gold_evidence"] == [{"source_id": URL, "text": SENTENCE}]


def test_quote_missing_from_snapshot_rejects_the_draft(tmp_path: Path) -> None:
    completer = ScriptedCompleter([reply("A sentence the page never says.")])
    out = tmp_path / "drafts.jsonl"

    rejections, _ = gapset.run_drafting(
        [topic()],
        client=client_for(completer),
        fetch=fetch_from({URL: PAGE}),
        out=out,
        as_of=AS_OF,
        budget=budget(),
    )

    assert read_rows(out) == []
    assert "quote not in snapshot" in rejections[0]


def test_whitespace_differences_do_not_reject_a_true_quote(tmp_path: Path) -> None:
    spaced = "Emergent   abilities appear\nsharply at a threshold scale."
    out = tmp_path / "drafts.jsonl"

    gapset.run_drafting(
        [topic()],
        client=client_for(ScriptedCompleter([reply(spaced)])),
        fetch=fetch_from({URL: PAGE}),
        out=out,
        as_of=AS_OF,
        budget=budget(),
    )

    assert len(read_rows(out)) == 1


def test_evidence_from_an_unlisted_source_is_rejected(tmp_path: Path) -> None:
    out = tmp_path / "drafts.jsonl"

    rejections, _ = gapset.run_drafting(
        [topic()],
        client=client_for(
            ScriptedCompleter([reply(SENTENCE, source="https://example.org/x")])
        ),
        fetch=fetch_from({URL: PAGE}),
        out=out,
        as_of=AS_OF,
        budget=budget(),
    )

    assert read_rows(out) == []
    assert rejections


def test_malformed_replies_reject_one_topic_and_the_run_goes_on(
    tmp_path: Path,
) -> None:
    completer = ScriptedCompleter(
        ["not json", "not json", "not json", reply(SENTENCE, source=URL)]
    )
    out = tmp_path / "drafts.jsonl"
    topics = [topic("first", URL), topic("second", URL)]

    rejections, _ = gapset.run_drafting(
        topics,
        client=client_for(completer),
        fetch=fetch_from({URL: PAGE}),
        out=out,
        as_of=AS_OF,
        budget=budget(),
    )

    assert [row["topic"] for row in read_rows(out)] == ["second"]
    assert any(reason.startswith("first: model failed") for reason in rejections)


def test_topic_without_any_fetched_source_makes_no_model_call(tmp_path: Path) -> None:
    completer = ScriptedCompleter([])
    out = tmp_path / "drafts.jsonl"

    rejections, _ = gapset.run_drafting(
        [topic()],
        client=client_for(completer),
        fetch=fetch_from({}),
        out=out,
        as_of=AS_OF,
        budget=budget(),
    )

    assert completer.calls == []
    assert any(
        "no source could be fetched" in r or "not recorded" in r for r in rejections
    )


def test_rerun_skips_topics_already_drafted(tmp_path: Path) -> None:
    out = tmp_path / "drafts.jsonl"
    first = ScriptedCompleter([reply(SENTENCE)])
    gapset.run_drafting(
        [topic()],
        client=client_for(first),
        fetch=fetch_from({URL: PAGE}),
        out=out,
        as_of=AS_OF,
        budget=budget(),
    )

    second = ScriptedCompleter([])
    gapset.run_drafting(
        [topic()],
        client=client_for(second),
        fetch=fetch_from({URL: PAGE}),
        out=out,
        as_of=AS_OF,
        budget=budget(),
    )

    assert second.calls == []
    assert len(read_rows(out)) == 1


def test_budget_stop_keeps_rows_written_so_far(tmp_path: Path) -> None:
    out = tmp_path / "drafts.jsonl"
    completer = ScriptedCompleter([reply(SENTENCE), reply(SENTENCE)])

    rejections, spent = gapset.run_drafting(
        [topic("first", URL), topic("second", URL)],
        client=client_for(completer),
        fetch=fetch_from({URL: PAGE}),
        out=out,
        as_of=AS_OF,
        budget=budget(max_calls=1),
    )

    assert [row["topic"] for row in read_rows(out)] == ["first"]
    assert any(r.startswith("stopped at second") for r in rejections)


def test_load_topics_refuses_duplicate_ids(tmp_path: Path) -> None:
    row = {"id": "x", "status": "disputed", "claim": "c", "sources": [URL]}
    path = tmp_path / "topics.json"
    path.write_text(json.dumps([row, row]), encoding="utf-8")

    with pytest.raises(ValueError, match="unique"):
        gapset.load_topics(path)


def test_shipped_topics_file_is_valid() -> None:
    topics = gapset.load_topics(Path("data/gapset/topics.json"))

    assert len(topics) == 15
    assert {t.status for t in topics} <= {
        "disputed",
        "outdated",
        "overstated",
        "reported",
    }
    assert all(s.startswith("https://") for t in topics for s in t.sources)


def test_dry_run_makes_no_network_or_model_call(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert gapset.main(["--dry-run"]) == 0
    assert "15 topics" in capsys.readouterr().out
