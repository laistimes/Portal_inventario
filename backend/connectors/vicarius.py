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
from settings import demo_mode, vicarius_enabled

SAMPLE_FILE = Path(__file__).parent.parent / "sample_data" / "vicarius_assets.json"


def _use_mock() -> bool:
    return demo_mode()


def _fetch_from_api() -> list[dict]:
    base_url = os.environ["VICARIUS_BASE_URL"].rstrip("/")
    api_key = os.environ["VICARIUS_API_KEY"]

    headers = {"Authorization": f"Bearer {api_key}"}
    # Ajuste o path abaixo conforme a API reference real da conta de voces.
    path = os.environ["VICARIUS_ASSETS_PATH"]
    if not path.startswith("/") or path.startswith("//") or "?" in path:
        raise RuntimeError("VICARIUS_ASSETS_PATH deve ser um caminho absoluto sem query")
    url = base_url + path

    with httpx.Client(timeout=30) as client:
        resp = client.get(url, headers=headers)
        resp.raise_for_status()
        payload = resp.json()
        assets = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(assets, list):
            raise RuntimeError("Resposta Vicarius incompativel: adaptar mapeamento da conta")
        for asset in assets:
            if not isinstance(asset, dict) or not all(isinstance(asset.get(k), str) and asset[k] for k in ("assetId", "hostname")):
                raise RuntimeError("Ativo Vicarius sem assetId/hostname: adaptar mapeamento")
        return assets


def get_assets() -> list[dict]:
    """Retorna a lista bruta de ativos/vulnerabilidades do Vicarius."""
    if _use_mock():
        return json.loads(SAMPLE_FILE.read_text(encoding="utf-8"))
    if not vicarius_enabled():
        return []
    return _fetch_from_api()
