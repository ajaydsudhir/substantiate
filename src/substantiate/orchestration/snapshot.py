"""Snapshot codec: a run's state as JSON, so a paused run survives a restart (ADR 0018).

Only the types the investigation state holds are supported. Each one is tagged, so
decoding rebuilds the same Python type (tuples stay tuples, UUIDs stay UUIDs). Types
are looked up in an allowlist; anything else is refused, on encode and on decode.
The snapshot holds run data only: ids, text, verdicts and spend. No keys.
"""

import dataclasses
from datetime import date
from decimal import Decimal
from enum import Enum
from typing import Any
from uuid import UUID

from pydantic import BaseModel

from substantiate.agents.interfaces import Finding
from substantiate.domain.budget import Limits, Usage
from substantiate.domain.claims import (
    Claim,
    EvidenceRelationship,
    RequiredEvidence,
    TemporalScope,
)
from substantiate.domain.enums import (
    Modality,
    QueryType,
    RelationshipType,
    SourceType,
    VerificationMethod,
    VerificationStatus,
)
from substantiate.domain.investigation import EvidenceBundle, Stage, TraceEvent
from substantiate.domain.review import ReviewCandidate, ReviewReason, ReviewRequest
from substantiate.orchestration.state import SourceFacts
from substantiate.retrieval.interfaces import SearchResult, WebImage

MODELS: dict[str, type[BaseModel]] = {
    cls.__name__: cls
    for cls in (
        Claim,
        RequiredEvidence,
        TemporalScope,
        EvidenceRelationship,
        EvidenceBundle,
        TraceEvent,
        Limits,
        Usage,
        ReviewCandidate,
        ReviewRequest,
    )
}
DATACLASSES: dict[str, type[Any]] = {
    cls.__name__: cls for cls in (SourceFacts, Finding, SearchResult, WebImage)
}
ENUMS: dict[str, type[Enum]] = {
    cls.__name__: cls
    for cls in (
        Modality,
        QueryType,
        RelationshipType,
        SourceType,
        Stage,
        VerificationMethod,
        VerificationStatus,
        ReviewReason,
    )
}


def _lookup(table: dict[str, Any], name: str) -> Any:
    if name not in table:
        raise ValueError(f"unknown type {name!r} in snapshot")
    return table[name]


def encode(value: Any) -> Any:
    """Turn a state value into JSON-safe data, tagging every non-JSON type."""
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, Decimal):
        return {"__decimal__": str(value)}
    if isinstance(value, UUID):
        return {"__uuid__": str(value)}
    if isinstance(value, date):
        return {"__date__": value.isoformat()}
    if isinstance(value, Enum):
        if type(value).__name__ not in ENUMS:
            raise TypeError(f"cannot snapshot enum {type(value).__name__}")
        return {"__enum__": type(value).__name__, "value": value.value}
    if isinstance(value, BaseModel):
        name = type(value).__name__
        if name not in MODELS:
            raise TypeError(f"cannot snapshot model {name}")
        fields = {
            field: encode(getattr(value, field)) for field in type(value).model_fields
        }
        return {"__model__": name, "data": fields}
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        name = type(value).__name__
        if name not in DATACLASSES:
            raise TypeError(f"cannot snapshot dataclass {name}")
        fields = {
            f.name: encode(getattr(value, f.name)) for f in dataclasses.fields(value)
        }
        return {"__dataclass__": name, "data": fields}
    if isinstance(value, tuple):
        return {"__tuple__": [encode(item) for item in value]}
    if isinstance(value, frozenset):
        return {"__frozenset__": [encode(item) for item in value]}
    if isinstance(value, list):
        return [encode(item) for item in value]
    if isinstance(value, dict):
        return {"__dict__": [[encode(k), encode(v)] for k, v in value.items()]}
    raise TypeError(f"cannot snapshot {type(value).__name__}")


def decode(data: Any) -> Any:
    """Rebuild the Python value that `encode` produced."""
    if data is None or isinstance(data, (bool, int, float, str)):
        return data
    if isinstance(data, list):
        return [decode(item) for item in data]
    if not isinstance(data, dict):
        raise ValueError("malformed snapshot")
    if "__decimal__" in data:
        return Decimal(data["__decimal__"])
    if "__uuid__" in data:
        return UUID(data["__uuid__"])
    if "__date__" in data:
        return date.fromisoformat(data["__date__"])
    if "__enum__" in data:
        return _lookup(ENUMS, data["__enum__"])(data["value"])
    if "__model__" in data:
        cls = _lookup(MODELS, data["__model__"])
        return cls.model_validate({k: decode(v) for k, v in data["data"].items()})
    if "__dataclass__" in data:
        cls = _lookup(DATACLASSES, data["__dataclass__"])
        return cls(**{k: decode(v) for k, v in data["data"].items()})
    if "__tuple__" in data:
        return tuple(decode(item) for item in data["__tuple__"])
    if "__frozenset__" in data:
        return frozenset(decode(item) for item in data["__frozenset__"])
    if "__dict__" in data:
        return {decode(k): decode(v) for k, v in data["__dict__"]}
    raise ValueError("unknown tag in snapshot")
