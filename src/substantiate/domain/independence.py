import re
from collections.abc import Iterable, Mapping
from urllib.parse import urlsplit

from substantiate.domain.evidence import Source

_DOI = re.compile(
    r"^(?:https?://(?:dx\.)?doi\.org/|doi:)?(10\.\d{4,9}/\S+)$", re.IGNORECASE
)
_ARXIV = re.compile(
    r"^(?:arxiv:|(?:https?://)?(?:www\.)?arxiv\.org/(?:abs|pdf)/)?"
    r"(\d{4}\.\d{4,5})(?:v\d+)?(?:\.pdf)?$",
    re.IGNORECASE,
)


def _normalise(origin: str) -> str:
    """Map one identifier to a canonical form. Different spellings of one work match."""
    text = origin.strip()
    if match := _DOI.match(text):
        return f"doi:{match.group(1).lower()}"
    if match := _ARXIV.match(text):
        return f"arxiv:{match.group(1)}"
    parts = urlsplit(text if "://" in text else f"https://{text}")
    host = parts.netloc.lower().removeprefix("www.")
    return f"url:{host}{parts.path.rstrip('/')}".lower()


def lineage_key(origin: str, aliases: Mapping[str, str] | None = None) -> str:
    """Canonical key of the work an origin identifies.

    `aliases` maps a key to the key of the work it is the same as, for example a
    journal DOI to the arXiv preprint of the same paper. The map is one hop deep
    and is maintained by ingestion; this rule does not infer it.
    """
    key = _normalise(origin)
    if aliases:
        return aliases.get(key, key)
    return key


def corroboration_count(
    sources: Iterable[Source], aliases: Mapping[str, str] | None = None
) -> int:
    """Number of distinct works among the sources. Copies of one work count once."""
    return len({lineage_key(source.origin, aliases) for source in sources})
