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

CATALOG: tuple[SourceDescriptor, ...] = (SEC_EDGAR, FRED)
