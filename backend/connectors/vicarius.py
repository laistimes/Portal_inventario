"""
Conector do Vicarius vRx.

Modo mock (padrao): le backend/sample_data/vicarius_assets.json.
Modo real: chama a API do vRx usando a API key gerada no proprio produto
(vRx > Settings > API Keys). Os nomes exatos de endpoint/campos podem
variar conforme a versao do vRx de voces -- ajuste _fetch_from_api()
depois de conferir a documentacao/API reference da conta de voces.
"""

import json
import os
from pathlib import Path

import httpx

SAMPLE_FILE = Path(__file__).parent.parent / "sample_data" / "vicarius_assets.json"


def _use_mock() -> bool:
    return os.getenv("USE_MOCK_DATA", "true").lower() == "true" or not os.getenv("VICARIUS_API_KEY")


def _fetch_from_api() -> list[dict]:
    base_url = os.environ["VICARIUS_BASE_URL"].rstrip("/")
    api_key = os.environ["VICARIUS_API_KEY"]

    headers = {"Authorization": f"Bearer {api_key}"}
    # Ajuste o path abaixo conforme a API reference real da conta de voces.
    url = f"{base_url}/api/v1/assets"

    with httpx.Client(timeout=30) as client:
        resp = client.get(url, headers=headers)
        resp.raise_for_status()
        return resp.json().get("data", [])


def get_assets() -> list[dict]:
    """Retorna a lista bruta de ativos/vulnerabilidades do Vicarius."""
    if _use_mock():
        return json.loads(SAMPLE_FILE.read_text(encoding="utf-8"))
    return _fetch_from_api()
