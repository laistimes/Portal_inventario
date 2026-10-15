"""Explicit demonstration/production boundary; no fallback to fake production data."""
import os


def demo_mode() -> bool:
    value = os.getenv("USE_MOCK_DATA", "true").lower()
    if value not in {"true", "false"}:
        raise RuntimeError("USE_MOCK_DATA deve ser true ou false")
    return value == "true"


def vicarius_enabled() -> bool:
    return os.getenv("VICARIUS_ENABLED", "false").lower() == "true"


def validate_configuration() -> None:
    if demo_mode():
        return
    required = ["AUTH_TENANT_ID", "AUTH_API_CLIENT_ID", "AUTH_REQUIRED_GROUP_ID",
                "INTUNE_TENANT_ID", "INTUNE_CLIENT_ID", "INTUNE_CLIENT_SECRET",
                "CORS_ALLOWED_ORIGINS"]
    if vicarius_enabled():
        required += ["VICARIUS_BASE_URL", "VICARIUS_API_KEY", "VICARIUS_ASSETS_PATH"]
    missing = [key for key in required if not os.getenv(key, "").strip()]
    if missing:
        raise RuntimeError("Configuracao de producao incompleta: " + ", ".join(missing))
    origins = os.environ["CORS_ALLOWED_ORIGINS"].split(",")
    if any(not origin.strip().startswith("https://") or "*" in origin for origin in origins):
        raise RuntimeError("Producao exige origens CORS HTTPS explicitas")
    if vicarius_enabled() and not os.environ["VICARIUS_BASE_URL"].startswith("https://"):
        raise RuntimeError("Vicarius exige HTTPS em producao")
