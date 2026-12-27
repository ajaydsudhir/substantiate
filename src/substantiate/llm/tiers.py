from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field

from substantiate.llm.types import Tier

TIERS_PATH = Path(__file__).with_name("tiers.yaml")


class _TierEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    models: tuple[str, ...] = Field(min_length=1)


class _TierFile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    tiers: dict[Tier, _TierEntry]


def low_cost_tier_models(
    models: dict[Tier, tuple[str, ...]],
) -> dict[Tier, tuple[str, ...]]:
    """Low-cost mode: every tier uses the cheap models. No strong or vision call."""
    return {tier: models[Tier.CHEAP] for tier in models}


def load_tier_models(path: Path = TIERS_PATH) -> dict[Tier, tuple[str, ...]]:
    """Read the tier file. An unknown tier name or an empty model list is an error."""
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    parsed = _TierFile.model_validate(raw)
    return {tier: entry.models for tier, entry in parsed.tiers.items()}
