from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "TravelCore"
    duffel_access_token: SecretStr | None = Field(
        default=None,
        alias="DUFFEL_ACCESS_TOKEN",
    )
    travelpayouts_token: SecretStr | None = Field(
        default=None,
        alias="TRAVELPAYOUTS_TOKEN",
    )
    jwt_secret_key: SecretStr | None = Field(
        default=None,
        alias="TRAVELCORE_JWT_SECRET_KEY",
    )
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30

    model_config = SettingsConfigDict(
        env_file=".env",
        case_sensitive=False,
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
