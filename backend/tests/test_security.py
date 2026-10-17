from datetime import datetime, timedelta, timezone

from jose import jwt
from pydantic import SecretStr
import pytest

from app.core.security import create_access_token, decode_access_token
from app.core.settings import settings
from app.db.database import engine
from app.models.user_model import UserRole


def test_access_token_contains_identity_and_expiration(monkeypatch) -> None:
    monkeypatch.setattr(settings, "jwt_secret_key", SecretStr("test-only-secret"))

    token = create_access_token(7, "manager", UserRole.MANAGER)
    payload = decode_access_token(token)

    assert payload is not None
    assert payload["sub"] == "7"
    assert payload["username"] == "manager"
    assert payload["role"] == "manager"
    assert payload["exp"] > datetime.now(timezone.utc).timestamp()


def test_expired_and_invalid_tokens_are_rejected(monkeypatch) -> None:
    monkeypatch.setattr(settings, "jwt_secret_key", SecretStr("test-only-secret"))
    expired = jwt.encode(
        {"sub": "7", "exp": datetime.now(timezone.utc) - timedelta(minutes=1)},
        "test-only-secret",
        algorithm=settings.jwt_algorithm,
    )

    assert decode_access_token(expired) is None
    assert decode_access_token("not-a-jwt") is None


def test_token_creation_requires_configured_secret(monkeypatch) -> None:
    monkeypatch.setattr(settings, "jwt_secret_key", None)

    with pytest.raises(RuntimeError, match="TRAVELCORE_JWT_SECRET_KEY"):
        create_access_token(7, "manager", UserRole.MANAGER)


def test_database_engine_does_not_log_sql_parameters() -> None:
    assert engine.echo is False
