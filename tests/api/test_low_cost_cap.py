from decimal import Decimal

from substantiate.api.composition import run_cap_usd
from substantiate.settings import Settings


def _settings(**overrides) -> Settings:
    return Settings(
        _env_file=None,
        database_url="postgresql://u:p@localhost/substantiate",
        **overrides,
    )


def test_normal_question_keeps_the_normal_cap() -> None:
    settings = _settings(investigation_cost_cap_usd=Decimal("0.50"))

    assert run_cap_usd(settings, low_cost=False) == Decimal("0.50")


def test_low_cost_question_uses_the_low_cost_cap() -> None:
    settings = _settings(investigation_cost_cap_usd=Decimal("0.50"))

    assert run_cap_usd(settings, low_cost=True) == Decimal("0.10")


def test_low_cost_cap_never_rises_above_the_normal_cap() -> None:
    settings = _settings(
        investigation_cost_cap_usd=Decimal("0.05"), low_cost_cap_usd=Decimal("0.10")
    )

    assert run_cap_usd(settings, low_cost=True) == Decimal("0.05")
