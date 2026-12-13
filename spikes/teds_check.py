"""TEDS check on the OmniDocBench table sample (step 32 deferred check).

TEDS (Zhong et al., PubTabNet) is a normalised tree edit distance between the
gold table and the predicted table. Here the tree is table -> rows -> cells.
A cell's label is (rowspan, colspan, text). Two cells with different spans
cost 1; otherwise the cost is the normalised Levenshtein distance of their text.
Tags th and td count as the same cell. The score is 1 - distance / larger tree
size, so 1.0 means identical.

Gold tables are read from OmniDocBench.json (its "html" field). The sample is
drawn exactly as in pdf_parser_bench.py (seed 0, 20 pages), and the script checks
that the page ids match omni_gold.json before scoring.

Run it with the ml group, from the repository root:

    uv run --group ml python spikes/teds_check.py

It runs Docling locally on the GPU or CPU. It makes no paid call. Results go to
data/raw/parser/teds.json, which git ignores.
"""

import html.parser
import json
import random
from pathlib import Path
from typing import Any

from rapidfuzz.distance import Levenshtein
from zss import Node, simple_distance

ROOT = Path("data/raw/parser")
OMNI = ROOT / "omnidocbench"
GOLD = ROOT / "omni_gold.json"
OUT = ROOT / "teds.json"
SEED = 0
OMNI_SAMPLE = 20  # same constants as pdf_parser_bench.py

Cell = tuple[int, int, str]  # rowspan, colspan, text
Table = list[list[Cell]]  # rows of cells


class _HtmlTable(html.parser.HTMLParser):
    """Collect rows and cells from one <table>. thead and tbody are flattened."""

    def __init__(self) -> None:
        super().__init__()
        self.rows: Table = []
        self._cell: list[Any] | None = None  # [rowspan, colspan, text parts]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "tr":
            self.rows.append([])
        elif tag in ("td", "th") and self.rows:
            values = dict(attrs)
            self._cell = [
                _span(values.get("rowspan")),
                _span(values.get("colspan")),
                [],
            ]

    def handle_endtag(self, tag: str) -> None:
        if tag in ("td", "th") and self._cell is not None:
            rowspan, colspan, parts = self._cell
            text = " ".join("".join(parts).split())
            self.rows[-1].append((rowspan, colspan, text))
            self._cell = None

    def handle_data(self, data: str) -> None:
        if self._cell is not None:
            self._cell[2].append(data)


def _span(value: str | None) -> int:
    try:
        return max(1, int(value or 1))
    except ValueError:
        return 1


def parse_gold(table_html: str) -> Table:
    parser = _HtmlTable()
    parser.feed(table_html)
    return parser.rows


def docling_table(table: Any) -> Table:
    """Rebuild rows from a Docling TableData grid, one cell per start position."""
    data = table.data
    rows: Table = [[] for _ in range(data.num_rows)]
    for cell in sorted(
        data.table_cells, key=lambda c: (c.start_row_offset_idx, c.start_col_offset_idx)
    ):
        rows[cell.start_row_offset_idx].append(
            (
                max(1, cell.row_span),
                max(1, cell.col_span),
                " ".join(cell.text.split()),
            )
        )
    return [row for row in rows if row]


def to_tree(table: Table) -> Node:
    root = Node("table")
    for row in table:
        tr = Node("tr")
        for rowspan, colspan, text in row:
            tr.addkid(Node(("td", rowspan, colspan, text)))
        root.addkid(tr)
    return root


def _label_dist(a: Any, b: Any) -> float:
    if isinstance(a, str) or isinstance(b, str):
        return 0.0 if a == b else 1.0
    if a[1:3] != b[1:3]:  # spans differ
        return 1.0
    return Levenshtein.normalized_distance(a[3], b[3])


def _size(node: Node) -> int:
    return 1 + sum(_size(child) for child in node.children)


def teds(gold: Table, pred: Table) -> float:
    """Return TEDS in [0, 1]. An empty gold table scores 1 only if pred is empty too."""
    a, b = to_tree(gold), to_tree(pred)
    distance = simple_distance(
        a,
        b,
        get_children=Node.get_children,
        get_label=Node.get_label,
        label_dist=_label_dist,
    )
    larger = max(_size(a), _size(b))
    return 1.0 - distance / larger


def _selftest() -> None:
    gold = [[(1, 1, "a"), (1, 1, "b")], [(1, 1, "1"), (1, 1, "2")]]
    assert teds(gold, gold) == 1.0
    one_wrong = [[(1, 1, "a"), (1, 1, "b")], [(1, 1, "1"), (1, 1, "3")]]
    assert 0.0 < teds(gold, one_wrong) < 1.0
    merged = [[(1, 2, "a")], [(1, 1, "1"), (1, 1, "2")]]
    assert teds(gold, merged) < 1.0, "a different span must lower the score"
    assert parse_gold("<table><tr><th>a</th><td colspan=2>b</td></tr></table>") == [
        [(1, 1, "a"), (1, 2, "b")]
    ]


def gold_pages() -> list[dict[str, Any]]:
    """Return the same 20 pages pdf_parser_bench.py selected, with their gold tables."""
    data = json.loads((OMNI / "OmniDocBench.json").read_text())
    with_tables = [
        p for p in data if any(x["category_type"] == "table" for x in p["layout_dets"])
    ]
    sample = random.Random(SEED).sample(with_tables, OMNI_SAMPLE)
    pages = []
    for page in sample:
        tables = [
            item["html"]
            for item in sorted(
                page["layout_dets"], key=lambda x: int(x.get("order") or 0)
            )
            if item["category_type"] == "table"
            and "html" in item
            and item.get("ignore") not in (True, "True")
        ]
        pages.append(
            {
                "id": page["page_info"]["image_path"],
                "image": str(OMNI / "images" / page["page_info"]["image_path"]),
                "gold_html": tables,
            }
        )
    return pages


def main() -> None:
    from docling.document_converter import DocumentConverter

    _selftest()
    expected_ids = {p["id"] for p in json.loads(GOLD.read_text())}
    pages = gold_pages()
    if {p["id"] for p in pages} != expected_ids:
        raise SystemExit(
            "sample pages differ from omni_gold.json; rerun the prepare step"
        )

    converter = DocumentConverter()
    scores: list[float] = []
    report = []
    for page in pages:
        document = converter.convert(page["image"]).document
        predicted = [docling_table(t) for t in document.tables]
        page_scores = []
        for i, gold_html in enumerate(page["gold_html"]):
            gold = parse_gold(gold_html)
            # a missed table scores zero
            score = teds(gold, predicted[i]) if i < len(predicted) else 0.0
            page_scores.append(score)
        scores.extend(page_scores)
        report.append(
            {
                "id": page["id"],
                "gold_tables": len(page["gold_html"]),
                "predicted_tables": len(predicted),
                "teds": page_scores,
            }
        )
        print(
            f"{page['id']}: gold {len(page['gold_html'])}, "
            f"predicted {len(predicted)}, teds {[round(s, 3) for s in page_scores]}"
        )

    mean = sum(scores) / len(scores) if scores else 0.0
    print(f"tables: {len(scores)}, mean TEDS: {mean:.3f}")
    OUT.write_text(json.dumps({"mean_teds": mean, "pages": report}, indent=2))
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
