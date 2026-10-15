import os

import jwt
from fastapi import Depends, Header, HTTPException
from settings import demo_mode
from jwt import PyJWKClient

AUTH_TENANT_ID = os.getenv("AUTH_TENANT_ID", "")
AUTH_API_CLIENT_ID = os.getenv("AUTH_API_CLIENT_ID", "")
AUTH_REQUIRED_GROUP_ID = os.getenv("AUTH_REQUIRED_GROUP_ID", "")

_jwks_client: PyJWKClient | None = None


def _auth_enabled() -> bool:
    return bool(AUTH_TENANT_ID and AUTH_API_CLIENT_ID)


def _get_jwks_client() -> PyJWKClient:
    global _jwks_client
    if _jwks_client is None:
        _jwks_client = PyJWKClient(
            f"https://login.microsoftonline.com/{AUTH_TENANT_ID}/discovery/v2.0/keys",
            cache_keys=True,
        )
    return _jwks_client


def require_user(authorization: str = Header(default="")) -> dict:
    """
    Dependency do FastAPI. Uso: `Depends(require_user)` nas rotas que
    devem exigir login. Retorna as claims do token quando autenticado
    (ou um dict marcado como mock, quando a autenticacao esta desligada).
    """
    if demo_mode():
        return {"sub": "mock-user", "mock": True}
    if not _auth_enabled():
        raise HTTPException(status_code=503, detail="Autenticacao nao configurada")

    if not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Token de acesso ausente")
    token = authorization[len("Bearer "):]

    try:
        signing_key = _get_jwks_client().get_signing_key_from_jwt(token)
        claims = jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],
            audience=AUTH_API_CLIENT_ID,
            options={"require": ["exp", "iat", "sub"]},
            issuer=f"https://login.microsoftonline.com/{AUTH_TENANT_ID}/v2.0",
        )
    except jwt.PyJWTError as exc:
        raise HTTPException(status_code=401, detail=f"Token invalido: {exc}")

    if os.getenv("AUTH_REQUIRED_SCOPE", "access_as_user") not in claims.get("scp", "").split():
        raise HTTPException(status_code=403, detail="Escopo de acesso ausente")
    if not AUTH_REQUIRED_GROUP_ID:
        raise HTTPException(status_code=503, detail="Grupo de acesso nao configurado")
    if AUTH_REQUIRED_GROUP_ID:
        groups = claims.get("groups", [])
        if AUTH_REQUIRED_GROUP_ID not in groups:
            raise HTTPException(status_code=403, detail="Usuario nao pertence ao grupo autorizado")

    return claims


def require_operator(user=Depends(require_user)) -> dict:
    if user.get("mock"):
        return user
    group = os.getenv("AUTH_OPERATOR_GROUP_ID", "")
    if not group or group not in user.get("groups", []):
        raise HTTPException(status_code=403, detail="Permissao de operador necessaria")
    return user
