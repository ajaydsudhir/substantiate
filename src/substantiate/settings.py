from decimal import Decimal
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # .env also holds provider keys and other variables this class does not read.
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    database_url: str
    # Search. Without a key the web search reports a gap; the app still starts.
    tavily_api_key: SecretStr | None = None
    tavily_credit_cap: float = Field(default=20.0, ge=0)
    # Where page images and figure crops are stored; the API serves them from here.
    page_store_dir: Path = Path("data/pages")
    # Embeddings for ingested pages: "cpu" on demo hosts, "cuda" on the dev GPU.
    embedding_device: str = "cpu"
    # Spending limits for one investigation. The gateway stops the run at the cap.
    investigation_cost_cap_usd: Decimal = Field(default=Decimal("0.50"), gt=0)
    investigation_iterations: int = Field(default=3, ge=1)
    # Spending limit for all investigations started in one UTC day. A run counts at its
    # per-investigation cap until it has finished. Set KILL_SWITCH=true to refuse every
    # question at once.
    daily_cost_cap_usd: Decimal = Field(default=Decimal("5.00"), gt=0)
    kill_switch: bool = False
    # Comma-separated. Empty api_keys leaves the API open: local development only.
    api_keys: str = ""
    cors_origins: str = ""
    max_body_bytes: int = Field(default=16_384, gt=0)
    rate_limit_per_minute: int = Field(default=60, gt=0)

    def key_set(self) -> frozenset[str]:
        return frozenset(k.strip() for k in self.api_keys.split(",") if k.strip())

    def origin_list(self) -> tuple[str, ...]:
        return tuple(o.strip() for o in self.cors_origins.split(",") if o.strip())
