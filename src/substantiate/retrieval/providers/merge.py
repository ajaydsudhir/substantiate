"""Merge results from several providers so that one work counts once, by lineage key.

The first copy of each work is kept. `providers` lists every provider that
returned the work, in the order they were seen, so the trace can show that
several sources agreed on it. Corroboration for the verifier is decided later
by `corroboration_count`, not here.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from substantiate.domain.independence import lineage_key
from substantiate.retrieval.interfaces import SearchResult


@dataclass(frozen=True)
class MergedResult:
    lineage: str
    result: SearchResult
    providers: tuple[str, ...]


def merge_by_lineage(
    results: Sequence[SearchResult],
    aliases: Mapping[str, str] | None = None,
) -> list[MergedResult]:
    order: list[str] = []
    first: dict[str, SearchResult] = {}
    providers: dict[str, list[str]] = {}
    for result in results:
        key = lineage_key(result.origin, aliases)
        if key not in first:
            order.append(key)
            first[key] = result
            providers[key] = []
        if result.provider not in providers[key]:
            providers[key].append(result.provider)
    return [
        MergedResult(lineage=key, result=first[key], providers=tuple(providers[key]))
        for key in order
    ]
