"""Add-on source catalog: descriptors for the domain sources the code can search.

Each entry records the terms as checked on `terms_checked` (ADR 0026). A keyed
source is searched only when its credential variable is set (ADR 0029). Keyless base
sources are not listed here; keyless domain sources are, and are always on.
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

WORLD_BANK = SourceDescriptor(
    id="world_bank",
    name="World Bank",
    domain=Domain.GOVERNMENT,
    modalities=frozenset({Modality.STRUCTURED_RECORD}),
    access=Access.KEYLESS,
    licence=(
        "Non-commercial use with attribution to the World Bank Group; no derivative "
        "or commercial use of the Materials; reasonable request volume. Private "
        "research use only."
    ),
    terms_url="https://www.worldbank.org/en/about/legal/terms-of-use-for-datasets",
    # No numeric limit is published; 2 per second is this project's own cap.
    rate_limit_per_second=2,
    terms_checked=TERMS_CHECKED,
)

ECB_RATES = SourceDescriptor(
    id="ecb",
    name="European Central Bank",
    domain=Domain.FINANCE,
    modalities=frozenset({Modality.STRUCTURED_RECORD}),
    access=Access.KEYLESS,
    licence=(
        "Free use if the information appears accurately and the ECB is cited. "
        "Modifications must be stated. Private research use in this project."
    ),
    terms_url="https://www.ecb.europa.eu/services/disclaimer/html/index.en.html",
    rate_limit_per_second=2,
    terms_checked=TERMS_CHECKED,
)

EUROSTAT = SourceDescriptor(
    id="eurostat",
    name="Eurostat",
    domain=Domain.GOVERNMENT,
    modalities=frozenset({Modality.STRUCTURED_RECORD}),
    access=Access.KEYLESS,
    licence=(
        "Reuse free with the source credited, a disclaimer that Eurostat is not "
        "responsible for the reuse, and a statement of any modification "
        "(Decision 2011/833/EU)."
    ),
    terms_url="https://ec.europa.eu/eurostat/help/copyright-notice",
    rate_limit_per_second=2,
    terms_checked=TERMS_CHECKED,
)

OPENFDA = SourceDescriptor(
    id="openfda",
    name="openFDA",
    domain=Domain.HEALTHCARE,
    modalities=frozenset({Modality.STRUCTURED_RECORD}),
    access=Access.KEYLESS,
    licence=(
        "General openFDA data is CC0; attribution optional. Some data is not public "
        "domain (GMDN device content, not used here). Adverse-event counts are "
        "spontaneous reports."
    ),
    terms_url="https://open.fda.gov/terms/",
    # Without a key openFDA allows 240 requests a minute; 4 a second stays under it.
    rate_limit_per_second=4,
    terms_checked=TERMS_CHECKED,
)

RXNAV = SourceDescriptor(
    id="rxnav",
    name="RxNav (RxNorm)",
    domain=Domain.HEALTHCARE,
    modalities=frozenset({Modality.STRUCTURED_RECORD}),
    access=Access.KEYLESS,
    licence=(
        "No licence needed for the RxNorm API; free of charge; credit statement; NLM "
        "name and logo not used to endorse products. Full RxNorm downloads need a UMLS "
        "licence and are not used."
    ),
    terms_url="https://lhncbc.nlm.nih.gov/RxNav/TermsofService.html",
    # NLM answers HTTP 403 above 20 requests a second; 10 a second stays under it.
    rate_limit_per_second=10,
    terms_checked=TERMS_CHECKED,
)

MEDLINEPLUS = SourceDescriptor(
    id="medlineplus",
    name="MedlinePlus",
    domain=Domain.HEALTHCARE,
    modalities=frozenset({Modality.TEXT}),
    access=Access.KEYLESS,
    licence=(
        "Free; no registration or licence. Attribution: information from "
        "MedlinePlus.gov. No logo or endorsement. Some images may not be "
        "redistributed (images not used)."
    ),
    terms_url="https://medlineplus.gov/connect/service.html",
    rate_limit_per_second=2,
    terms_checked=TERMS_CHECKED,
)

WHO_GHO = SourceDescriptor(
    id="who_gho",
    name="WHO Global Health Observatory",
    domain=Domain.GOVERNMENT,
    modalities=frozenset({Modality.STRUCTURED_RECORD}),
    access=Access.KEYLESS,
    licence=(
        "Royalty-free use and distribution subject to the attribution in the data "
        "metadata. No use of WHO's name or emblem without written approval. The OData "
        "API is reported as deprecated; check before release."
    ),
    terms_url=(
        "https://www.who.int/about/policies/publishing/data-policy/terms-and-conditions"
    ),
    rate_limit_per_second=2,
    terms_checked=TERMS_CHECKED,
)

COURTLISTENER = SourceDescriptor(
    id="courtlistener",
    name="CourtListener",
    domain=Domain.LAW,
    modalities=frozenset({Modality.TEXT}),
    access=Access.KEY,
    credential_env="COURTLISTENER_TOKEN",
    licence=(
        "US judicial opinions are generally public domain. The token is personal and "
        "must not be shared. Attribute CourtListener (Free Law Project); do not imply "
        "endorsement. Private research use only until a public-release review."
    ),
    terms_url="https://www.courtlistener.com/terms/",
    # Default for a token: 5 requests a minute. 5 a minute is 1 every 12 seconds.
    rate_limit_per_second=0.08,
    terms_checked=TERMS_CHECKED,
)

ECFR = SourceDescriptor(
    id="ecfr",
    name="eCFR (Code of Federal Regulations)",
    domain=Domain.LAW,
    modalities=frozenset({Modality.TEXT}),
    access=Access.KEYLESS,
    licence=(
        "Most CFR text is US government work (public domain); reprinted material may "
        "keep its own copyright. The eCFR is not an official legal edition. Terms page "
        "not read directly; checked from secondary sources."
    ),
    terms_url="https://www.ecfr.gov/reader-aids/ecfr-developer-resources",
    # No published limit found; 1 per second is this project's own cap.
    rate_limit_per_second=1,
    terms_checked=TERMS_CHECKED,
)

EURLEX = SourceDescriptor(
    id="eurlex",
    name="EUR-Lex (CELLAR)",
    domain=Domain.LAW,
    modalities=frozenset({Modality.STRUCTURED_RECORD}),
    access=Access.KEYLESS,
    licence=(
        "Reuse free of charge subject to copyright conditions (Commission Decision "
        "2011/833/EU). Attribution wording not confirmed: decision text not read."
    ),
    terms_url="https://eur-lex.europa.eu/content/help/data-reuse/reuse-contents-eurlex-details.html",
    # No published limit found; 1 per second is this project's own cap.
    rate_limit_per_second=1,
    terms_checked=TERMS_CHECKED,
)

GOVINFO = SourceDescriptor(
    id="govinfo",
    name="GovInfo (GPO)",
    domain=Domain.LAW,
    modalities=frozenset({Modality.TEXT}),
    access=Access.KEY,
    credential_env="GOVINFO_API_KEY",
    licence=(
        "api.data.gov key required. US government publications are generally public "
        "domain (17 U.S.C. 105); contractor and third-party material may be copyright. "
        "Cite GPO and govinfo. 36,000 requests an hour per GPO."
    ),
    terms_url="https://www.govinfo.gov/features/api",
    # 36,000 requests an hour is 10 a second; 2 a second is this project's own cap.
    rate_limit_per_second=2,
    terms_checked=TERMS_CHECKED,
)

CATALOG: tuple[SourceDescriptor, ...] = (
    SEC_EDGAR,
    FRED,
    ALPHA_VANTAGE,
    POLYGON,
    FMP,
    WORLD_BANK,
    ECB_RATES,
    EUROSTAT,
    OPENFDA,
    RXNAV,
    MEDLINEPLUS,
    WHO_GHO,
    COURTLISTENER,
    ECFR,
    EURLEX,
    GOVINFO,
)
