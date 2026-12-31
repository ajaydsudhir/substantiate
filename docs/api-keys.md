# API keys and sources

This guide explains how to get each key Substantiate can use, what it unlocks, and where it goes in `.env`.

**Status of this guide:** the sign-up pages and steps were written from provider documentation as known at the time of writing, not re-checked live. Providers move pages and change free tiers. Each row marked *verify* must be checked on the provider's page before you rely on it. Never paste a key into an issue, a commit, a chat or a screenshot.

## How keys work

Three kinds of source access exist:

| Kind | Needs | Always on? |
|---|---|---|
| **Base keys** | A key in `.env` or entered in the UI | Yes. Required. Without them a question does not run |
| **Keyless sources** | Nothing (some ask for a contact email, which is an identifier, not a secret) | Yes. Free and always searched |
| **Add-on keys** | Optional key for one domain | No. Each key unlocks the sources of one domain. Without it those sources are skipped and the trace says so |

Rules:

- Base keys are checked before a question starts. A missing base key refuses the question with `422` and names the variable. No run starts and nothing is charged.
- An add-on key never changes answer status rules. It only adds sources.
- Keys sent from the UI stay in the browser session. Keys in `.env` are server-side defaults.
- Set a monthly spend limit on every paid account first.

## 1. Base keys (required)

| Variable | Used for | Get it at | Steps | Cost note |
|---|---|---|---|---|
| `OPENAI_API_KEY` | Cheap model tier; fallback for strong tier; audio transcription | https://platform.openai.com/api-keys | Sign in, create a project, create a secret key, copy it once | Pay per token. Set a monthly limit under Billing |
| `ANTHROPIC_API_KEY` | Strong model tier | https://console.anthropic.com/settings/keys | Sign in, create key, copy it | Pay per token. Set spend limit under Plans & Billing |
| `GEMINI_API_KEY` | Vision tier (tables, figures, images, charts) | https://aistudio.google.com/app/apikey | Sign in, create API key in a project | Free tier exists but may use data to improve Google products. Send public data only on free tier (verify current terms) |
| `TAVILY_API_KEY` | General web search | https://app.tavily.com | Sign up, copy the API key from the dashboard | Credit-based. `TAVILY_CREDIT_CAP` limits use per investigation |

Minimum to ask a live question: the four keys above.

## 2. Keyless sources (always on, no key)

No variable is needed. Two optional identifiers are listed in section 4.

| Source | Domain | Note |
|---|---|---|
| arXiv | Science, AI, mathematics | Full text is PDF; rate limit applies |
| OpenAlex | Scholarly metadata, all fields | Polite pool with a contact email is faster (optional) |
| Crossref | DOI and bibliographic metadata | Contact email improves service (optional) |
| PubMed (E-utilities) | Healthcare, biomedicine | Works without key; `NCBI_API_KEY` raises the limit |
| PubMed Central open access | Healthcare full text | Only open-access articles |
| ClinicalTrials.gov API v2 | Healthcare, clinical trials | |
| openFDA | Drug labels, adverse events, device recalls | Works without key with low limits (verify) |
| RxNav and MedlinePlus Connect | Drug names, consumer health information | (verify endpoints) |
| WHO Global Health Observatory API | Global health statistics | (verify) |
| SEC EDGAR (`data.sec.gov`) | Finance, company filings, XBRL facts | No key. You must set `SEC_USER_AGENT` to `Your Name your@email` |
| World Bank API | Economics, development statistics | |
| IMF data (SDMX) | Economics, finance | (verify) |
| ECB Data Portal | Euro-area finance | (verify) |
| Eurostat API | EU statistics | |
| US Census, BLS | Government statistics | Keys in section 4 raise limits (BLS key optional) |
| data.gov (CKAN) | Open government datasets | |
| USGS APIs | Earthquakes, water, geology | |
| Wikipedia and Wikidata | General reference, entities | Respect the API etiquette and user-agent rule |
| GDELT | News events and coverage | |
| legislation.gov.uk | UK statutes | (verify) |
| EUR-Lex / CELLAR | EU law | Reuse terms apply (verify) |
| Stack Exchange API | Programming and technical Q&A | Works without key; a key raises the daily quota |
| GitHub REST and GraphQL | Code, repositories, release notes | Unauthenticated limit is low; see `GITHUB_TOKEN` |
| PyPI, npm, crates.io | Package versions and metadata | |
| Open Library | Books metadata | (verify) |
| OpenStreetMap Nominatim | Geocoding | Strict usage policy; set a contact identifier (verify) |

## 3. Add-on keys (optional, unlock one domain)

Add a key to `.env` to enable the domain. Leave it out and those sources are skipped.

### Finance

| Variable | Unlocks | Get it at | Steps |
|---|---|---|---|
| `FRED_API_KEY` | Federal Reserve Economic Data: macro series | https://fredaccount.stlouisfed.org/apikeys | Create a free account, request a key |
| `ALPHA_VANTAGE_API_KEY` | Market prices, fundamentals (limited free tier) | https://www.alphavantage.co/support/#api-key | Enter email, copy key |
| `POLYGON_API_KEY` | Market prices and reference data (paid tiers, verify) | https://polygon.io/dashboard | Sign up, copy key from dashboard |
| `FMP_API_KEY` | Company fundamentals (paid tiers, verify) | https://site.financialmodelingprep.com/developer/docs | Sign up, copy key |

### Healthcare

| Variable | Unlocks | Get it at | Steps |
|---|---|---|---|
| `NCBI_API_KEY` | Higher PubMed and PMC request rate | https://www.ncbi.nlm.nih.gov/account/settings/ | Sign in with an NCBI account, create API key under settings |
| `OPENFDA_API_KEY` | Higher openFDA request limit (verify) | https://open.fda.gov/apis/authentication/ | Request key with email |

Medical records (FHIR, HL7, DICOM uploads) do not use a key. They are uploads. Sensitive records follow a written policy that the owner approves before these uploads are enabled.

### Law

| Variable | Unlocks | Get it at | Steps |
|---|---|---|---|
| `COURTLISTENER_TOKEN` | US case law opinions (Free Law Project) | https://www.courtlistener.com (create account, then API token in profile; see API docs) | Sign in, open profile, copy API token |
| `GOVINFO_API_KEY` | US statutes, regulations, Federal Register (verify) | https://api.data.gov/signup/ | Enter name and email, key is emailed |

### Government statistics and environment

| Variable | Unlocks | Get it at | Steps |
|---|---|---|---|
| `CENSUS_API_KEY` | US Census data | https://api.census.gov/data/key_signup.html | Request key with email |
| `BLS_REGISTRATION_KEY` | US labour statistics (higher limit) | https://data.bls.gov/registrationEngine/ | Register, key by email |
| `NOAA_CDO_TOKEN` | NOAA climate data (Climate Data Online) | https://www.ncdc.noaa.gov/cdo-web/token | Request token by email |

### Sports

| Variable | Unlocks | Get it at | Steps |
|---|---|---|---|
| `FOOTBALL_DATA_API_KEY` | Football (soccer) fixtures, results, tables | https://www.football-data.org/client/register | Register, key by email |

Other sports sources (MLB Stats API, NBA stats) have no official keys and terms that restrict reuse. They are added only after a terms check (plan task 7.x).

### Education

Education uses keyless sources (ERIC, Urban Institute Education Data, OpenStax) and the scholarly keys. No education-specific key is required (verify at connector build).

### Scholarly (all domains)

| Variable | Unlocks | Get it at | Steps |
|---|---|---|---|
| `SEMANTIC_SCHOLAR_API_KEY` | Higher Semantic Scholar rate limit | https://www.semanticscholar.org/product/api | Request key with form |
| `CORE_API_KEY` | CORE open-access full text | https://core.ac.uk/services/api | Register, copy key |
| `UNPAYWALL_EMAIL` | Open-access location lookups | Any email you control | Set to your email; it is sent as an identifier, not a secret |

### Code and software

| Variable | Unlocks | Get it at | Steps |
|---|---|---|---|
| `GITHUB_TOKEN` | Higher GitHub rate limit | https://github.com/settings/tokens | Create a fine-grained token with read-only public access |

### Patents

| Variable | Unlocks | Get it at | Steps |
|---|---|---|---|
| `EPO_CONSUMER_KEY`, `EPO_CONSUMER_SECRET` | European patent data (Open Patent Services) | https://developers.epo.org | Register an app, copy consumer key and secret |
| `PATENTSVIEW_API_KEY` | US patent data (verify whether a key is now required) | https://patentsview.org | Request key if required |

### Datasets

| Variable | Unlocks | Get it at | Steps |
|---|---|---|---|
| `HF_TOKEN` | Gated Hugging Face datasets | https://huggingface.co/settings/tokens | Create a read token |
| `KAGGLE_USERNAME`, `KAGGLE_KEY` | Kaggle datasets (each dataset has its own licence) | https://www.kaggle.com/settings | Create new API token; copy username and key |
| `ZENODO_TOKEN` | Zenodo research datasets | https://zenodo.org/account/settings/applications/ | Create personal access token with read scope |

### Web search (alternatives)

| Variable | Unlocks | Get it at | Steps |
|---|---|---|---|
| `BRAVE_API_KEY` | Second web search provider | https://brave.com/search/api/ | Sign up for a search plan, copy key |
| `EXA_API_KEY` | Third web search provider (neural search) | https://exa.ai | Sign up, copy key from dashboard |

## 4. Optional contact identifiers

| Variable | Used for |
|---|---|
| `SEC_USER_AGENT` | Required by SEC EDGAR: `Your Name your@email.example` |
| `UNPAYWALL_EMAIL` | Unpaywall lookups |

## 5. Putting keys in `.env`

```bash
cp .env.example .env
```

Fill only the keys you have. Empty values are treated as missing. Example:

```bash
# base
OPENAI_API_KEY=sk-...
ANTHROPIC_API_KEY=sk-ant-...
GEMINI_API_KEY=...
TAVILY_API_KEY=tvly-...
# add-on: finance and government statistics
FRED_API_KEY=...
CENSUS_API_KEY=...
SEC_USER_AGENT=Your Name you@example.com
```

Check which sources are active before a question: the trace of each run lists every source skipped for a missing key.

## 6. Keeping keys safe

- `.env` is git-ignored. The gitleaks hook blocks committed secrets.
- Use one key per project where the provider allows it, so you can revoke one without breaking the rest.
- Rotate a key that was pasted anywhere public, then revoke the old one in the provider's console.
