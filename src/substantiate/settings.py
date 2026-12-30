from decimal import Decimal
from pathlib import Path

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
    tavily_credit_cap: float = Field(default=20.0, ge=0)
    # Optional read-only GitHub token. Without it GitHub allows 60 requests an hour
    # per IP, too few for the release and docs lookups; with it, 5,000 an hour.
    github_token: SecretStr | None = None
    # Optional Semantic Scholar key. Without it the public pool is shared and may
    # refuse calls (429); a refused call is reported as a gap, the others still answer.
    semantic_scholar_api_key: SecretStr | None = None
    # Where page images and figure crops are stored; the API serves them from here.
    page_store_dir: Path = Path("data/pages")
    # Embeddings for ingested pages: "cpu" on demo hosts, "cuda" on the dev GPU.
    embedding_device: str = "cpu"
    # Cross-encoder reranker, loaded on CPU at the first stored-evidence lookup. It adds
    # about 1.7 GB of RAM. False skips it; retrieval then keeps the fused order.
    reranker_enabled: bool = True
    # Spending limits for one investigation. The gateway stops the run at the cap.
    investigation_cost_cap_usd: Decimal = Field(default=Decimal("0.50"), gt=0)
    investigation_iterations: int = Field(default=3, ge=1)
    # Cap for a question in low-cost mode (the UI toggle). Never above the normal cap.
    low_cost_cap_usd: Decimal = Field(default=Decimal("0.10"), gt=0)
    # Search requests one run's reviewer may make after a pause (ADR 0018). When the
    # limit is reached, the run gets no more review pauses and ends with what it has.
    review_search_limit: int = Field(default=2, ge=0)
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
