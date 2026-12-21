"""Identifiers found in document text, and hashes of raw bytes.

Lineage keys come from the domain (`substantiate.domain.independence`); this
module finds the DOIs and arXiv ids that appear inside a document, so ingestion
can record them as aliases of the work. It never guesses an alias: a match
here is recorded, and the domain decides what it equals.
"""

import hashlib
import re

from substantiate.domain.independence import lineage_key

_DOI_IN_TEXT = re.compile(r"\b(10\.\d{4,9}/[^\s\"<>]+[^\s\"<>.,;:)\]])", re.IGNORECASE)
_ARXIV_IN_TEXT = re.compile(r"\barXiv:\s*(\d{4}\.\d{4,5})(?:v\d+)?\b", re.IGNORECASE)


def identifiers_in(text: str) -> list[str]:
    """Lineage keys of the DOIs and arXiv ids in `text`, first occurrence first.

    Duplicates are removed. A DOI with a trailing full stop keeps its stop out
    of the key, because the pattern ends on a non-punctuation character.
    """
    keys: list[str] = []
    for match in _DOI_IN_TEXT.finditer(text):
        keys.append(lineage_key(f"doi:{match.group(1)}"))
    for match in _ARXIV_IN_TEXT.finditer(text):
        keys.append(lineage_key(f"arxiv:{match.group(1)}"))
    return list(dict.fromkeys(keys))


def raw_document_hash(body: bytes) -> str:
    """SHA-256 of the fetched bytes, as lowercase hex.

    Used to skip a document whose bytes were already ingested, even when its URL
    differs. It is not the evidence hash: evidence uses `content_hash` on text.
    """
    return hashlib.sha256(body).hexdigest()
