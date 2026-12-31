"""Add-on source catalog: descriptors for the domain sources the code can search.

Each entry records the terms as checked on `terms_checked` (ADR 0026). A source is
searched only when its credential variable is set (ADR 0029). Keyless base sources
are not listed here.
"""

from datetime import date

from substantiate.domain.enums import Modality
from substantiate.sources.descriptor import Access, Domain, SourceDescriptor

TERMS_CHECKED = date(2026, 12, 31)

SEC_EDGAR = SourceDescriptor(
    id="sec_edgar",
    name="SEC EDGAR",
    domain=Domain.FINANCE,
    modalities=frozenset({Modality.TEXT, Modality.FILING_FACT}),
    access=Access.IDENTIFIER,
    credential_env="SEC_USER_AGENT",
    licence=(
        "Public information that may be copied (sec.gov/privacy.htm). "
        "SEC seal and logos excluded."
    ),
    terms_url="https://www.sec.gov/privacy.htm",
    rate_limit_per_second=10,
    terms_checked=TERMS_CHECKED,
)

FRED = SourceDescriptor(
    id="fred",
    name="FRED",
    domain=Domain.FINANCE,
    modalities=frozenset({Modality.STRUCTURED_RECORD}),
    access=Access.KEY,
    credential_env="FRED_API_KEY",
    licence=(
        "Free with attribution to FRED. Series with a copyright notice have "
        "third-party restrictions. The FAQ limits use to personal, non-commercial "
        "purposes."
    ),
    terms_url="https://fred.stlouisfed.org/legal/",
    # FRED states no numeric limit; 1 per second is this project's own cap.
    rate_limit_per_second=1,
    terms_checked=TERMS_CHECKED,
)

ALPHA_VANTAGE = SourceDescriptor(
    id="alpha_vantage",
    name="Alpha Vantage",
    domain=Domain.FINANCE,
    modalities=frozenset({Modality.STRUCTURED_RECORD}),
    access=Access.KEY,
    credential_env="ALPHA_VANTAGE_API_KEY",
    licence=(
        "Personal, non-commercial research use (terms section 2). Commercial use, "
        "including giving other people access to the data, needs a separate "
        "agreement. This project uses it for private research only."
    ),
    terms_url="https://www.alphavantage.co/terms_of_service/",
    # Free key: 5 requests a minute, so one call per 12 seconds.
    rate_limit_per_second=5 / 60,
    terms_checked=TERMS_CHECKED,
)

POLYGON = SourceDescriptor(
    id="polygon",
    name="Polygon (Massive)",
    domain=Domain.FINANCE,
    modalities=frozenset({Modality.STRUCTURED_RECORD}),
    access=Access.KEY,
    credential_env="POLYGON_API_KEY",
    licence=(
        "Individual terms cover personal use. Business use and market-data display "
        "fall under stricter terms that this project has not accepted. Private "
        "research use only."
    ),
    terms_url="https://massive.com/individuals-terms-of-service",
    # Free plan: 5 requests a minute.
    rate_limit_per_second=5 / 60,
    terms_checked=TERMS_CHECKED,
)

FMP = SourceDescriptor(
    id="fmp",
    name="Financial Modeling Prep",
    domain=Domain.FINANCE,
    modalities=frozenset({Modality.STRUCTURED_RECORD}),
    access=Access.KEY,
    credential_env="FMP_API_KEY",
    licence=(
        "Personal, non-business, non-commercial use only. Public display, "
        "distribution and derivative works need FMP's prior written approval. "
        "Private research use only."
    ),
    terms_url="https://site.financialmodelingprep.com/terms-of-service",
    # The free plan's cap is 250 requests a day; the per-day cap is not enforced
    # in code (see fmp.py). 1 per second is this project's own pacing cap.
    rate_limit_per_second=1,
    terms_checked=TERMS_CHECKED,
)

CATALOG: tuple[SourceDescriptor, ...] = (
    SEC_EDGAR,
    FRED,
    ALPHA_VANTAGE,
    POLYGON,
    FMP,
)
