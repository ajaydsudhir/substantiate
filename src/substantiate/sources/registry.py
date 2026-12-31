"""Registry: decide which sources run, from the credential variables that are set.

ADR 0022 and ADR 0023. A source is enabled when it is keyless, or when every
variable it needs is set to a non-blank value. An optional boost key never
enables a source; it only marks the source as boosted. Each decision carries a
reason, so the trace can say why a source was skipped (plan task 1.5).
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from pydantic import SecretStr

from substantiate.settings import Settings
from substantiate.sources.descriptor import Access, Domain, SourceDescriptor


@dataclass(frozen=True)
class Decision:
    source: SourceDescriptor
    enabled: bool
    boosted: bool
    reason: str


def decide(
    sources: Sequence[SourceDescriptor], configured: frozenset[str]
) -> tuple[Decision, ...]:
    """One decision per source, in input order. `configured` lists the set variables."""
    seen: set[str] = set()
    decisions: list[Decision] = []
    for source in sources:
        if source.id in seen:
            raise ValueError(f"duplicate source id: {source.id}")
        seen.add(source.id)
        boosted = source.boost_env is not None and source.boost_env in configured
        if source.access is Access.KEYLESS:
            reason = "keyless: always on"
            enabled = True
        else:
            needed = source.credential_env or ""
            enabled = needed in configured
            reason = f"{needed} set" if enabled else f"missing {needed}"
        decisions.append(Decision(source, enabled, boosted, reason))
    return tuple(decisions)


def configured_variables(settings: Settings) -> frozenset[str]:
    """Names of the settings that hold a non-blank value, as environment variable names.

    Settings fields map to environment variables by upper-casing the field name, so
    `fred_api_key` is `FRED_API_KEY`. Secret values are read here and never returned.
    """
    names: set[str] = set()
    for field in Settings.model_fields:
        value: object = getattr(settings, field)
        if isinstance(value, SecretStr):
            value = value.get_secret_value()
        if isinstance(value, str) and value.strip():
            names.add(field.upper())
    return frozenset(names)


def enabled_sources(decisions: Iterable[Decision]) -> tuple[SourceDescriptor, ...]:
    return tuple(d.source for d in decisions if d.enabled)


def in_domains(
    sources: Sequence[SourceDescriptor],
    domains: Iterable[Domain],
    configured: frozenset[str],
) -> tuple[Decision, ...]:
    """Decisions for the sources in the chosen domains, enabled or not (ADR 0029)."""
    chosen = frozenset(domains)
    return tuple(d for d in decide(sources, configured) if d.source.domain in chosen)
