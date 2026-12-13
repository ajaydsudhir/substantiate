from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # .env also holds provider keys and other variables this class does not read.
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    database_url: str
