from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[2] 

MAX_FLIGHTS_PER_BOOKING = 10


class Settings(BaseSettings):
    app_name: str = "TravelCore"
    travelpayouts_token: SecretStr | None = Field(
        default=None,
        alias="TRAVELPAYOUTS_TOKEN",
    )
    visa_documents_dir: Path = Field(
        default_factory=lambda: Path.home() / ".travelcore" / "visa-documents",
        alias="TRAVELCORE_VISA_DOCUMENTS_DIR",
    )
    payments_test_mode: bool = Field(
        default=False,
        alias="TRAVELCORE_PAYMENTS_TEST_MODE",
    )
    flights_manual_enabled: bool = Field(
        default=True,
        alias="FLIGHTS_MANUAL_ENABLED",
    )
    flights_test_payment_enabled: bool = Field(
        default=False,
        alias="FLIGHTS_TEST_PAYMENT_ENABLED",
    )
    flights_test_mode: bool = Field(
        default=False,
        alias="TRAVELCORE_FLIGHTS_TEST_MODE",
    )
    jwt_secret_key: SecretStr | None = Field(
        default=None,
        alias="TRAVELCORE_JWT_SECRET_KEY",
    )
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30

    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        case_sensitive=False,
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
