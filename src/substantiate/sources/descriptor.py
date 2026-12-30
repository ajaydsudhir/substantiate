"""Source descriptors: what a source is, what it costs to use, and under what terms.

A descriptor is pure data. It does no I/O and imports nothing from the other
application packages, so the registry (ADR 0023) and the Scout can reason about
sources without knowing how each one is fetched. The key rules follow ADR 0022:

- keyless: no credential; always enabled;
- identifier: no secret, but a contact string the provider requires (for example
  SEC EDGAR's User-Agent);
- key: a credential variable is required; the source is enabled only with it.

`boost_env` names an optional key that raises a rate limit on a keyless source.
"""

import re
from datetime import date
from enum import StrEnum
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from substantiate.domain.enums import Modality

_SLUG = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_VARIABLE = re.compile(r"^[A-Z][A-Z0-9_]*$")


class Domain(StrEnum):
    FINANCE = "finance"
    HEALTHCARE = "healthcare"
    LAW = "law"
    EDUCATION = "education"
    SCHOLARLY = "scholarly"
    CODE = "code"
    GOVERNMENT = "government"
    ENVIRONMENT = "environment"
    SPORTS = "sports"
    PATENTS = "patents"
    DATASETS = "datasets"
    NEWS = "news"
    WEB = "web"


class Access(StrEnum):
    KEYLESS = "keyless"
    IDENTIFIER = "identifier"
    KEY = "key"


class SourceDescriptor(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    name: str = Field(min_length=1)
    domain: Domain
    modalities: frozenset[Modality] = Field(min_length=1)
    access: Access
    credential_env: str | None = None
    boost_env: str | None = None
    licence: str = Field(min_length=1)
    terms_url: str
    rate_limit_per_second: float = Field(gt=0)
    terms_checked: date

    @model_validator(mode="after")
    def _check_rules(self) -> Self:
        if not _SLUG.fullmatch(self.id):
            raise ValueError(f"id must be a lowercase slug: {self.id!r}")
        if not self.licence.strip():
            raise ValueError("licence must be stated")
        if not self.terms_url.startswith("https://"):
            raise ValueError("terms_url must use https")
        needs_variable = self.access is not Access.KEYLESS
        if needs_variable and self.credential_env is None:
            raise ValueError("credential_env is required for key and identifier access")
        if not needs_variable and self.credential_env is not None:
            raise ValueError("credential_env must be empty for keyless access")
        for name in (self.credential_env, self.boost_env):
            if name is not None and not _VARIABLE.fullmatch(name):
                raise ValueError(f"variable name must be UPPER_SNAKE: {name!r}")
        return self
