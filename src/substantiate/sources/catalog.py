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

NPM = SourceDescriptor(
    id="npm",
    name="npm registry",
    domain=Domain.CODE,
    modalities=frozenset({Modality.STRUCTURED_RECORD}),
    access=Access.KEYLESS,
    licence=(
        "Public registry APIs may be used and data replicated; licence information is "
        "as published by each package. No numeric limit: avoid unreasonable volume. "
        "Security data not used."
    ),
    terms_url="https://docs.npmjs.com/policies/open-source-terms",
    # No numeric limit published; 1 per second is this project's own cap.
    rate_limit_per_second=1,
    terms_checked=TERMS_CHECKED,
)

PYPI = SourceDescriptor(
    id="pypi",
    name="PyPI",
    domain=Domain.CODE,
    modalities=frozenset({Modality.STRUCTURED_RECORD}),
    access=Access.KEYLESS,
    licence=(
        "API use allowed; scraping not. The Acceptable Use Policy says PyPI is "
        "primarily "
        "for installing and running code, not research: private research use until "
        "reviewed. Licence in each package's metadata."
    ),
    terms_url="https://policies.python.org/pypi.org/Acceptable-Use-Policy/",
    rate_limit_per_second=1,
    terms_checked=TERMS_CHECKED,
)

USGS_QUAKES = SourceDescriptor(
    id="usgs_quakes",
    name="USGS earthquake catalogue",
    domain=Domain.ENVIRONMENT,
    modalities=frozenset({Modality.STRUCTURED_RECORD}),
    access=Access.KEYLESS,
    licence=(
        "US Government work (public domain). Credit the USGS. Multimedia may carry "
        "publicity rights; event data only here."
    ),
    terms_url=(
        "https://www.usgs.gov/information-policies-and-instructions/copyrights-and-credits"
    ),
    rate_limit_per_second=1,
    terms_checked=TERMS_CHECKED,
)

BLS = SourceDescriptor(
    id="bls",
    name="US Bureau of Labor Statistics",
    domain=Domain.GOVERNMENT,
    modalities=frozenset({Modality.STRUCTURED_RECORD}),
    access=Access.KEYLESS,
    licence=(
        "US Government work. Version 2 needs a free registration key "
        "(BLS_REGISTRATION_KEY "
        "optional; without it, version 1 with lower limits). No attribution wording in "
        "the FAQ: cite BLS."
    ),
    terms_url="https://www.bls.gov/developers/api_faqs.htm",
    rate_limit_per_second=1,
    terms_checked=TERMS_CHECKED,
)

CENSUS = SourceDescriptor(
    id="census",
    name="US Census Bureau (ACS 5-year)",
    domain=Domain.GOVERNMENT,
    modalities=frozenset({Modality.STRUCTURED_RECORD}),
    access=Access.KEY,
    credential_env="CENSUS_API_KEY",
    licence=(
        "Census Data API usage agreement. Products must state: 'This product uses "
        "the Census Bureau Data API but is not endorsed or certified by the Census "
        "Bureau.' "
        "Key is sent as a query parameter; errors never show it."
    ),
    terms_url="https://www.census.gov/data/developers/about/terms-of-service.html",
    rate_limit_per_second=5,
    terms_checked=TERMS_CHECKED,
)

CRATES = SourceDescriptor(
    id="crates",
    name="crates.io (Rust packages)",
    domain=Domain.CODE,
    modalities=frozenset({Modality.STRUCTURED_RECORD}),
    access=Access.KEYLESS,
    licence=(
        "Index and CDN have no rate limit. API: at most 1 request per second and a "
        "User-Agent naming the application. Usage policy forbids bulk automated "
        "activity. Licence is per crate and not in search results."
    ),
    terms_url="https://crates.io/policies",
    rate_limit_per_second=1,
    terms_checked=TERMS_CHECKED,
)

NOAA_CDO = SourceDescriptor(
    id="noaa_cdo",
    name="NOAA NCEI Climate Data Online (GHCND)",
    domain=Domain.ENVIRONMENT,
    modalities=frozenset({Modality.STRUCTURED_RECORD}),
    access=Access.KEY,
    credential_env="NOAA_CDO_TOKEN",
    licence=(
        "Token required (header). 5 requests per second and 10,000 per day per token. "
        "Licence NOT VERIFIED: NOAA open-data policy page returned 403 when checked. "
        "Cite NCEI. Owner to confirm before public use."
    ),
    terms_url="https://www.ncei.noaa.gov/cdo-web/webservices",
    rate_limit_per_second=5,
    terms_checked=TERMS_CHECKED,
)

ERIC = SourceDescriptor(
    id="eric",
    name="ERIC (Education Resources Information Center)",
    domain=Domain.EDUCATION,
    modalities=frozenset({Modality.STRUCTURED_RECORD}),
    access=Access.KEYLESS,
    licence=(
        "No licence stated; full-text works are copyrighted by authors or publishers. "
        "Bibliographic records only are stored. No API key or rate limit stated; "
        "this project calls at 1 per second."
    ),
    terms_url="https://eric.ed.gov/?copyright",
    rate_limit_per_second=1,
    terms_checked=TERMS_CHECKED,
)

URBAN_EDUCATION = SourceDescriptor(
    id="urban_education",
    name="Urban Institute Education Data Portal (IPEDS directory)",
    domain=Domain.EDUCATION,
    modalities=frozenset({Modality.STRUCTURED_RECORD}),
    access=Access.KEYLESS,
    licence=(
        "ODC-By 1.0. Cite both the portal and the dataset. No key or rate limit "
        "stated; commercial use not addressed."
    ),
    terms_url="https://educationdata.urban.org/documentation/",
    rate_limit_per_second=1,
    terms_checked=TERMS_CHECKED,
)

OPENSTAX = SourceDescriptor(
    id="openstax",
    name="OpenStax (open textbooks)",
    domain=Domain.EDUCATION,
    modalities=frozenset({Modality.STRUCTURED_RECORD}),
    access=Access.KEYLESS,
    licence=(
        "Licence differs by book: CC BY 4.0 or CC BY-NC-SA 4.0 (no commercial use). "
        "Records cite the book page only, never book text. CMS page API is "
        "undocumented: use UNVERIFIED and may change."
    ),
    terms_url="https://openstax.org/terms-of-use",
    rate_limit_per_second=1,
    terms_checked=TERMS_CHECKED,
)

FOOTBALL_DATA = SourceDescriptor(
    id="football_data",
    name="football-data.org (football results)",
    domain=Domain.SPORTS,
    modalities=frozenset({Modality.STRUCTURED_RECORD}),
    access=Access.KEY,
    credential_env="FOOTBALL_DATA_API_KEY",
    licence=(
        "Token in X-Auth-Token. Free plan 10 requests per minute. 2018 terms ask users "
        "to credit the provider. Licence and commercial use NOT VERIFIED (registration "
        "terms page returned 404). Owner to confirm."
    ),
    terms_url="https://docs.football-data.org/general/v4/policies.html",
    rate_limit_per_second=1,
    terms_checked=TERMS_CHECKED,
)

MLB_STATS = SourceDescriptor(
    id="mlb_stats",
    name="MLB Stats API (MLB results)",
    domain=Domain.SPORTS,
    modalities=frozenset({Modality.STRUCTURED_RECORD}),
    access=Access.KEYLESS,
    licence=(
        "MLBAM copyright page: individual, non-commercial, non-bulk use only; "
        "commercial use needs written authorisation. The statsapi API's own terms NOT "
        "VERIFIED. Owner to confirm."
    ),
    terms_url="https://gdx.mlb.com/components/copyright.txt",
    rate_limit_per_second=1,
    terms_checked=TERMS_CHECKED,
)

BALLDONTLIE = SourceDescriptor(
    id="balldontlie",
    name="BALLDONTLIE (NBA results)",
    domain=Domain.SPORTS,
    modalities=frozenset({Modality.STRUCTURED_RECORD}),
    access=Access.KEY,
    credential_env="BALLDONTLIE_API_KEY",
    licence=(
        "Key in Authorization header. Free plan 5 requests per minute, basic endpoints "
        "for one sport. Terms of service NOT FOUND; licence UNVERIFIED. Owner to "
        "confirm."
    ),
    terms_url="https://docs.balldontlie.io/",
    rate_limit_per_second=1,
    terms_checked=TERMS_CHECKED,
)

EPO_OPS = SourceDescriptor(
    id="epo_ops",
    name="EPO Open Patent Services (bibliographic search)",
    domain=Domain.PATENTS,
    modalities=frozenset({Modality.STRUCTURED_RECORD}),
    access=Access.KEY,
    credential_env="EPO_CONSUMER_KEY",
    licence=(
        "Consumer key and secret (EPO_CONSUMER_KEY and EPO_CONSUMER_SECRET) exchanged "
        "for a bearer token. Free up to 4 GB per week; fair-use charter about 10 "
        "searches per minute per IP. OPS terms NOT FULLY VERIFIED. Owner to confirm."
    ),
    terms_url="https://www.epo.org/service-support/ordering/ops-terms-and-conditions.html",
    rate_limit_per_second=1,
    terms_checked=TERMS_CHECKED,
)

PATENTSVIEW = SourceDescriptor(
    id="patentsview",
    name="PatentsView (USPTO patents)",
    domain=Domain.PATENTS,
    modalities=frozenset({Modality.STRUCTURED_RECORD}),
    access=Access.KEY,
    credential_env="PATENTSVIEW_API_KEY",
    licence=(
        "CC BY 4.0; attribute PatentsView. Header X-Api-Key, 45 requests per minute "
        "per key. Key issuance may be suspended: check before relying on it."
    ),
    terms_url="https://patentsview.org/about/terms-privacy",
    rate_limit_per_second=1,
    terms_checked=TERMS_CHECKED,
)

HF_DATASETS = SourceDescriptor(
    id="hf_datasets",
    name="Hugging Face datasets (cards and sample rows)",
    domain=Domain.DATASETS,
    modalities=frozenset({Modality.TEXT, Modality.STRUCTURED_RECORD}),
    access=Access.KEYLESS,
    boost_env="HF_TOKEN",
    licence=(
        "Per dataset: the licence tag on each card is shown in the record. Platform "
        "terms NOT VERIFIED. Owner to confirm."
    ),
    terms_url="https://huggingface.co/terms-of-service",
    rate_limit_per_second=1,
    terms_checked=TERMS_CHECKED,
)

ZENODO = SourceDescriptor(
    id="zenodo",
    name="Zenodo research records",
    domain=Domain.DATASETS,
    modalities=frozenset({Modality.TEXT}),
    access=Access.KEYLESS,
    boost_env="ZENODO_TOKEN",
    licence=(
        "Zenodo policy: metadata freely reusable under CC0 unless specified otherwise; "
        "each record's own licence applies. API limits NOT VERIFIED. Owner to confirm."
    ),
    terms_url="https://about.zenodo.org/policies/",
    rate_limit_per_second=1,
    terms_checked=TERMS_CHECKED,
)

KAGGLE = SourceDescriptor(
    id="kaggle",
    name="Kaggle datasets (listings)",
    domain=Domain.DATASETS,
    modalities=frozenset({Modality.TEXT}),
    access=Access.KEY,
    credential_env="KAGGLE_KEY",
    licence=(
        "Per dataset licence name is shown in the record. Kaggle terms NOT VERIFIED; "
        "endpoint not live-tested. Owner to confirm."
    ),
    terms_url="https://www.kaggle.com/terms",
    rate_limit_per_second=1,
    terms_checked=TERMS_CHECKED,
)

GDELT = SourceDescriptor(
    id="gdelt",
    name="GDELT DOC API (news articles, 7 days)",
    domain=Domain.NEWS,
    modalities=frozenset({Modality.TEXT}),
    access=Access.KEYLESS,
    licence=(
        "GDELT Project: free use and redistribution with citation and a link to "
        "gdeltproject.org (about page). DOC API terms NOT VERIFIED. Owner to confirm."
    ),
    terms_url="https://www.gdeltproject.org/about.html",
    rate_limit_per_second=0.2,
    terms_checked=TERMS_CHECKED,
)

WIKIPEDIA = SourceDescriptor(
    id="wikipedia",
    name="Wikipedia (English article search)",
    domain=Domain.WEB,
    modalities=frozenset({Modality.TEXT}),
    access=Access.KEYLESS,
    licence=(
        "Article text CC BY-SA 4.0 with attribution. Wikimedia terms of use NOT "
        "VERIFIED. Owner to confirm."
    ),
    terms_url="https://foundation.wikimedia.org/wiki/Policy:Terms_of_Use",
    rate_limit_per_second=1,
    terms_checked=TERMS_CHECKED,
)

WIKIDATA = SourceDescriptor(
    id="wikidata",
    name="Wikidata (entity search)",
    domain=Domain.WEB,
    modalities=frozenset({Modality.STRUCTURED_RECORD}),
    access=Access.KEYLESS,
    licence="Data CC0 1.0 (Wikidata). Not verified on the page here. Owner to confirm.",
    terms_url="https://www.wikidata.org/wiki/Wikidata:Licensing",
    rate_limit_per_second=1,
    terms_checked=TERMS_CHECKED,
)

STACK_EXCHANGE = SourceDescriptor(
    id="stackexchange",
    name="Stack Exchange API (Stack Overflow questions)",
    domain=Domain.CODE,
    modalities=frozenset({Modality.TEXT}),
    access=Access.KEYLESS,
    boost_env="STACKEXCHANGE_API_KEY",
    licence=(
        "Content CC BY-SA with attribution; 2024 dump-licence change and API terms NOT "
        "VERIFIED (pages unreadable). Owner to confirm."
    ),
    terms_url="https://stackoverflow.com/legal/api-terms-of-use",
    rate_limit_per_second=1,
    terms_checked=TERMS_CHECKED,
)

NOMINATIM = SourceDescriptor(
    id="nominatim",
    name="Nominatim geocoding (OpenStreetMap)",
    domain=Domain.WEB,
    modalities=frozenset({Modality.STRUCTURED_RECORD}),
    access=Access.IDENTIFIER,
    credential_env="NOMINATIM_CONTACT",
    licence=(
        "OSM data © OpenStreetMap contributors, ODbL. Usage policy: 1 request per "
        "second, cache results, identifying User-Agent. Licence to be verified. "
        "Owner to confirm."
    ),
    terms_url="https://operations.osmfoundation.org/policies/nominatim/",
    rate_limit_per_second=1,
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
    NPM,
    PYPI,
    CRATES,
    USGS_QUAKES,
    BLS,
    CENSUS,
    NOAA_CDO,
    ERIC,
    URBAN_EDUCATION,
    OPENSTAX,
    FOOTBALL_DATA,
    MLB_STATS,
    BALLDONTLIE,
    EPO_OPS,
    PATENTSVIEW,
    HF_DATASETS,
    ZENODO,
    KAGGLE,
    GDELT,
    WIKIPEDIA,
    WIKIDATA,
    STACK_EXCHANGE,
    NOMINATIM,
)
