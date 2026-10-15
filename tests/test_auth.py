import time
from types import SimpleNamespace
import pytest
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException
import auth
from settings import validate_configuration


@pytest.fixture
def token_factory(monkeypatch):
    monkeypatch.setenv("USE_MOCK_DATA", "false")
    monkeypatch.setenv("AUTH_REQUIRED_SCOPE", "access_as_user")
    monkeypatch.setattr(auth, "AUTH_TENANT_ID", "tenant")
    monkeypatch.setattr(auth, "AUTH_API_CLIENT_ID", "api-client")
    monkeypatch.setattr(auth, "AUTH_REQUIRED_GROUP_ID", "readers")
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    client = SimpleNamespace(get_signing_key_from_jwt=lambda token: SimpleNamespace(key=key.public_key()))
    monkeypatch.setattr(auth, "_get_jwks_client", lambda: client)
    def make(**changes):
        claims = {"sub": "user", "aud": "api-client", "iss": "https://login.microsoftonline.com/tenant/v2.0",
                  "iat": int(time.time()), "exp": int(time.time()) + 300, "scp": "access_as_user", "groups": ["readers"]}
        claims.update(changes)
        return "Bearer " + jwt.encode(claims, key, algorithm="RS256")
    return make


def test_valid_token(token_factory):
    assert auth.require_user(token_factory())["sub"] == "user"


@pytest.mark.parametrize("changes,status", [
    ({"aud": "another-api"}, 401), ({"exp": 1}, 401),
    ({"iss": "https://wrong-issuer"}, 401), ({"scp": "other_scope"}, 403),
    ({"groups": ["other_group"]}, 403),
])
def test_rejects_invalid_claims(token_factory, changes, status):
    with pytest.raises(HTTPException) as exc:
        auth.require_user(token_factory(**changes))
    assert exc.value.status_code == status


def test_production_configuration(monkeypatch):
    monkeypatch.setenv("USE_MOCK_DATA", "false")
    monkeypatch.setenv("VICARIUS_ENABLED", "false")
    for key in ["AUTH_TENANT_ID", "AUTH_API_CLIENT_ID", "AUTH_REQUIRED_GROUP_ID",
                "INTUNE_TENANT_ID", "INTUNE_CLIENT_ID", "INTUNE_CLIENT_SECRET"]:
        monkeypatch.setenv(key, "test-placeholder")
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", "https://portal.example")
    validate_configuration()
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", "*")
    with pytest.raises(RuntimeError):
        validate_configuration()
