from decimal import Decimal
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

# Generate one with: python -c "import secrets; print(secrets.token_urlsafe(32))"
MIN_KEY_LENGTH = 32


class Settings(BaseSettings):
    # .env also holds provider keys and other variables this class does not read.
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    database_url: str
    # Search. Without a key the web search reports a gap; the app still starts.
    tavily_api_key: SecretStr | None = None
    # Model keys (base, ADR 0022). Read from .env here so they reach runs that the
    # process environment does not cover; LiteLLM still reads the environment.
    openai_api_key: SecretStr | None = None
    anthropic_api_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None
    tavily_credit_cap: float = Field(default=20.0, ge=0)
    # Optional read-only GitHub token. Without it GitHub allows 60 requests an hour
    # per IP, too few for the release and docs lookups; with it, 5,000 an hour.
    github_token: SecretStr | None = None
    # Optional Semantic Scholar key. Without it the public pool is shared and may
    # refuse calls (429); a refused call is reported as a gap, the others still answer.
    semantic_scholar_api_key: SecretStr | None = None
    # Contact address for Crossref's polite pool (sent as `mailto`). Without it the
    # public pool applies: 1 filter/query request a second. Use your own address here.
    crossref_mailto: str | None = None
    # Add-on keys (docs/api-keys.md). Each one unlocks the sources of one domain.
    # A source whose key is missing is skipped for the run and listed in the trace.
    # Contact strings are identifiers sent in requests, not secrets.
    sec_user_agent: str = ""  # SEC EDGAR requires "Name email"; no key is issued
    unpaywall_email: str = ""  # Unpaywall lookups need a contact email
    ncbi_api_key: SecretStr | None = None  # PubMed: higher rate limit
    core_api_key: SecretStr | None = None  # CORE open-access full text
    fred_api_key: SecretStr | None = None  # finance: macro series
    alpha_vantage_api_key: SecretStr | None = None  # finance: market data
    polygon_api_key: SecretStr | None = None  # finance: market data
    fmp_api_key: SecretStr | None = None  # finance: fundamentals
    courtlistener_token: SecretStr | None = None  # law: US case law
    govinfo_api_key: SecretStr | None = None  # law: US statutes and regulations
    bls_registration_key: SecretStr | None = None  # government: BLS v2 (higher limits)
    census_api_key: SecretStr | None = None  # government statistics
    noaa_cdo_token: SecretStr | None = None  # environment and climate
    football_data_api_key: SecretStr | None = None  # sports
    balldontlie_api_key: SecretStr | None = None  # sports: NBA
    openfda_api_key: SecretStr | None = None  # healthcare: higher openFDA limit
    epo_consumer_key: SecretStr | None = None  # patents (EPO OPS)
    epo_consumer_secret: SecretStr | None = None  # patents (EPO OPS)
    patentsview_api_key: SecretStr | None = None  # patents (verify issuance)
    hf_token: SecretStr | None = None  # gated Hugging Face datasets
    kaggle_username: str = ""  # datasets
    kaggle_key: SecretStr | None = None  # datasets
    zenodo_token: SecretStr | None = None  # research datasets
    brave_api_key: SecretStr | None = None  # second web search provider
    exa_api_key: SecretStr | None = None  # third web search provider
    stackexchange_api_key: SecretStr | None = None  # Q&A: higher daily quota
    # Contact for the Nominatim User-Agent (a policy requirement). Never hard-coded.
    nominatim_contact: str = ""
    # Where page images and figure crops are stored; the API serves them from here.
    page_store_dir: Path = Path("data/pages")
    # Uploaded files, stored once per content hash. Refused above the size cap.
    upload_dir: Path = Path("data/uploads")
    # Encrypts uploads at rest (ADR 0025): 32 random bytes, base64url. Losing it
    # makes stored uploads unreadable. How to generate one: docs/security (section 2).
    substantiate_data_key: SecretStr | None = None
    max_upload_bytes: int = Field(default=25 * 1024 * 1024, gt=0)
    # Transcripts of audio and video (2.12). The model ID is confirmed by the live test
    # (R4). The rate is an upper bound for budget checks; the quoted rates differ.
    transcriber_model: str = "gemini-3.5-flash-lite"
    transcriber_usd_per_minute: Decimal = Decimal("0.007")
    transcriber_max_seconds: float = Field(default=3600, gt=0)
    # Embeddings for ingested pages: "cpu" on demo hosts, "cuda" on the dev GPU.
    embedding_device: str = "cpu"
    # Cross-encoder reranker, loaded on CPU at the first stored-evidence lookup. It adds
    # about 1.7 GB of RAM. False skips it; retrieval then keeps the fused order.
    reranker_enabled: bool = True
    # Spending limits for one investigation. The gateway stops the run at the cap.
    investigation_cost_cap_usd: Decimal = Field(default=Decimal("0.50"), gt=0)
    investigation_iterations: int = Field(default=3, ge=1)
    # Odds multipliers per source tier in ranking; 1.0 is neutral (retrieval/fusion.py).
    tier_weight_primary: float = Field(default=1.0, gt=0)
    tier_weight_secondary: float = Field(default=0.8, gt=0)
    tier_weight_tertiary: float = Field(default=0.6, gt=0)
    tier_weight_unrated: float = Field(default=0.5, gt=0)
    # Cap for a question in low-cost mode (the UI toggle). Never above the normal cap.
    low_cost_cap_usd: Decimal = Field(default=Decimal("0.10"), gt=0)
    # The time gate (the UI toggle): once this many seconds have passed since the run
    # started, no new search round starts. The run answers with the evidence it has.
    time_gate_seconds: int = Field(default=300, gt=0)
    # Search requests one run's reviewer may make after a pause (ADR 0018). When the
    # limit is reached, the run gets no more review pauses and ends with what it has.
    review_search_limit: int = Field(default=2, ge=0)
    # How questions run (ADR 0024). inprocess: the API runs them in its own process.
    # queue: the API enqueues; `python -m substantiate.worker` runs them. Queued runs
    # use the server keys only and take no review or low-cost options.
    run_mode: Literal["inprocess", "queue"] = "inprocess"
    worker_lease_seconds: int = Field(default=120, gt=0)
    worker_heartbeat_seconds: int = Field(default=30, gt=0)
    worker_poll_seconds: float = Field(default=2.0, gt=0)
    # A job is tried this many times for transient errors; retry waits base * 2**(n-1).
    worker_max_attempts: int = Field(default=3, ge=1)
    worker_retry_base_seconds: int = Field(default=30, gt=0)
    # Spending limit for all investigations started in one UTC day. A run counts at its
    # per-investigation cap until it has finished. Set KILL_SWITCH=true to refuse every
    # question at once.
    daily_cost_cap_usd: Decimal = Field(default=Decimal("5.00"), gt=0)
    kill_switch: bool = False
    # Comma-separated. Empty api_keys leaves the API open: local development only.
    api_keys: str = ""
    # Serve /docs, /redoc and /openapi.json even with API_KEYS set. The schema holds
    # no secrets; the data routes still need X-API-Key. Off in production.
    api_docs: bool = False
    cors_origins: str = ""
    max_body_bytes: int = Field(default=16_384, gt=0)
    rate_limit_per_minute: int = Field(default=60, gt=0)
    # Health records (HL7 v2, FHIR, DICOM) are refused unless this is on. O3 in
    # docs/adr.md (health records); the owner must name the approved provider first.
    health_records_enabled: bool = False

    def key_set(self) -> frozenset[str]:
        """The configured API keys. Each must be at least MIN_KEY_LENGTH characters."""
        keys = frozenset(k.strip() for k in self.api_keys.split(",") if k.strip())
        # The message names the rule, never the key.
        if any(len(key) < MIN_KEY_LENGTH for key in keys):
            raise ValueError(
                f"every API key must be at least {MIN_KEY_LENGTH} characters"
            )
        return keys

    def origin_list(self) -> tuple[str, ...]:
        return tuple(o.strip() for o in self.cors_origins.split(",") if o.strip())
