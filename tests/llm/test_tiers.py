from pathlib import Path

import pytest
from pydantic import ValidationError

from substantiate.llm.tiers import demo_tier_models, load_tier_models
from substantiate.llm.types import Tier


def test_shipped_file_maps_hosted_tiers_to_ordered_models() -> None:
    tiers = load_tier_models()

    # Cheap tier: ADR 0012 rule applied to the phase 7 verifier comparison.
    assert tiers[Tier.CHEAP] == ("openai/gpt-6-luna",)
    assert tiers[Tier.STRONG][0] == "anthropic/claude-haiku-5-5"
    assert all(models for models in tiers.values())


def test_unknown_tier_name_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "tiers.yaml"
    path.write_text("tiers:\n  bogus:\n    models: [a/b]\n", encoding="utf-8")

    with pytest.raises(ValidationError):
        load_tier_models(path)


def test_tier_with_no_models_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "tiers.yaml"
    path.write_text("tiers:\n  cheap:\n    models: []\n", encoding="utf-8")

    with pytest.raises(ValidationError):
        load_tier_models(path)


def test_unexpected_key_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "tiers.yaml"
    path.write_text(
        "tiers:\n  cheap:\n    models: [a/b]\n    price: 1\n", encoding="utf-8"
    )

    with pytest.raises(ValidationError):
        load_tier_models(path)


def test_demo_tiers_send_the_strong_tier_to_the_cheap_models() -> None:
    tiers = load_tier_models()

    demo = demo_tier_models(tiers)

    assert demo[Tier.STRONG] == tiers[Tier.CHEAP]
    assert demo[Tier.CHEAP] == tiers[Tier.CHEAP]
    assert demo[Tier.VISION] == tiers[Tier.VISION]
    assert tiers[Tier.STRONG] != tiers[Tier.CHEAP]  # the input is not changed
