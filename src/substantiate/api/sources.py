"""Which provider and source keys the server has: names and booleans, never values.

The Settings view combines this with the keys typed in the browser tab. Base keys are
mandatory (ADR 0022); add-on keys each unlock one domain, or are off.
"""

from typing import Final

from fastapi import APIRouter, Request
from pydantic import BaseModel

from substantiate.llm.keys import BASE_KEYS

router = APIRouter(tags=["sources"])

# Add-on variable -> the domain it unlocks (docs/api-keys.md). Optional rate-limit
# keys are listed too. Keep in step with Settings; tests/api/test_sources_status.py
# checks it.
ADD_ONS: Final[dict[str, str]] = {
    "SEC_USER_AGENT": "finance: SEC filings",
    "FRED_API_KEY": "finance: macro series",
    "ALPHA_VANTAGE_API_KEY": "finance: market data",
    "POLYGON_API_KEY": "finance: market data",
    "FMP_API_KEY": "finance: fundamentals",
    "NCBI_API_KEY": "healthcare: PubMed rate limit",
    "OPENFDA_API_KEY": "healthcare: openFDA rate limit",
    "COURTLISTENER_TOKEN": "law: US case law",
    "GOVINFO_API_KEY": "law: US statutes",
    "UNPAYWALL_EMAIL": "scholarly: open-access lookups",
    "CORE_API_KEY": "scholarly: open-access full text",
    "SEMANTIC_SCHOLAR_API_KEY": "scholarly: rate limit",
    "GITHUB_TOKEN": "code: GitHub rate limit",
    "CENSUS_API_KEY": "government: census",
    "BLS_REGISTRATION_KEY": "government: labour statistics",
    "NOAA_CDO_TOKEN": "environment: climate data",
    "FOOTBALL_DATA_API_KEY": "sports",
    "BALLDONTLIE_API_KEY": "sports: NBA",
    "EPO_CONSUMER_KEY": "patents: EPO",
    "EPO_CONSUMER_SECRET": "patents: EPO",
    "PATENTSVIEW_API_KEY": "patents: PatentsView",
    "HF_TOKEN": "datasets: gated Hugging Face",
    "KAGGLE_USERNAME": "datasets: Kaggle",
    "KAGGLE_KEY": "datasets: Kaggle",
    "ZENODO_TOKEN": "datasets: Zenodo",
    "BRAVE_API_KEY": "web: second search provider",
    "EXA_API_KEY": "web: third search provider",
    "STACKEXCHANGE_API_KEY": "code: Stack Overflow quota",
    "NOMINATIM_CONTACT": "web: geocoding contact (policy)",
}


class KeyStatusOut(BaseModel):
    variable: str
    domain: str | None = None
    configured: bool


class SourceStatusOut(BaseModel):
    base: list[KeyStatusOut]
    # True when every base key is set on the server, so a browser need not ask for any.
    base_ready: bool
    add_ons: list[KeyStatusOut]


@router.get("/sources/status")
def sources_status(request: Request) -> SourceStatusOut:
    configured: frozenset[str] = request.app.state.configured_keys
    base = [
        KeyStatusOut(variable=var, configured=var in configured)
        for var in BASE_KEYS.values()
    ]
    add_ons = [
        KeyStatusOut(variable=var, domain=domain, configured=var in configured)
        for var, domain in ADD_ONS.items()
    ]
    return SourceStatusOut(
        base=base,
        base_ready=all(row.configured for row in base),
        add_ons=add_ons,
    )
