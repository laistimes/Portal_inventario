"""
Validacao do token Bearer emitido pelo Entra ID (Azure AD) para a API do
Portal UniControl -- isto e sobre QUEM pode logar no portal em si, e nao
deve ser confundido com PRINTER_REPORT_API_KEY (usado so pelo script
Get-InstalledPrinters.ps1) nem com as credenciais do Intune/Vicarius
(usadas pelo backend pra consultar essas APIs, nao pelo usuario).

O que precisa ser feito manualmente no Azure Portal ANTES disto funcionar
(mesmo time/padrao que ja registrou o app do Intune, ver README):
  1. Entra ID > App registrations > New registration -- "Portal UniControl".
  2. Expose an API > Add a scope (ex: "access_as_user").
  3. Enterprise Applications > (o mesmo app) > Properties > "Assignment
     required = Yes", depois Users and groups > atribuir o grupo de
     seguranca autorizado (ex: "TI central e Gestao" -- ver REMOTE_ACCESS.md
     pra decisao equivalente do MeshCentral). Isso sozinho ja restringe
     quem consegue obter um token, sem precisar de logica extra aqui.
  4. (Opcional, so se quiser checar o grupo tambem dentro do proprio
     codigo) Token configuration > Add groups claim.
  5. Preencher no .env: AUTH_TENANT_ID e AUTH_API_CLIENT_ID (esse ultimo
     e o Application (client) ID do app registration criado no passo 1 --
     e a "audience" que o token precisa ter).

Modo mock: se AUTH_TENANT_ID ou AUTH_API_CLIENT_ID nao estiverem
definidos, a validacao e pulada -- mesma logica de USE_MOCK_DATA usada
nos outros conectores, pra nao travar quem esta rodando o prototipo local
sem Entra ID configurado. Assim que as duas variaveis existirem, a
validacao passa a ser obrigatoria em toda rota protegida.
"""

import os

import jwt
from fastapi import Header, HTTPException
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
    if not _auth_enabled():
        return {"sub": "mock-user", "mock": True}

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
            issuer=f"https://login.microsoftonline.com/{AUTH_TENANT_ID}/v2.0",
        )
    except jwt.PyJWTError as exc:
        raise HTTPException(status_code=401, detail=f"Token invalido: {exc}")

    if AUTH_REQUIRED_GROUP_ID:
        groups = claims.get("groups", [])
        if AUTH_REQUIRED_GROUP_ID not in groups:
            raise HTTPException(status_code=403, detail="Usuario nao pertence ao grupo autorizado")

    return claims
