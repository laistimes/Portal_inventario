"""
Conector do Microsoft Intune (via Microsoft Graph).

Modo mock (padrao): le backend/sample_data/intune_devices.json.
Modo real: autentica via MSAL (client credentials) com um App Registration
no Entra ID que tenha a permissao de aplicativo
"DeviceManagementManagedDevices.Read.All" (com admin consent), e chama
GET https://graph.microsoft.com/v1.0/deviceManagement/managedDevices

Documentacao oficial:
https://learn.microsoft.com/en-us/graph/api/intune-devices-manageddevice-list
"""

import json
import os
from pathlib import Path

import httpx

SAMPLE_DIR = Path(__file__).parent.parent / "sample_data"
SAMPLE_FILE = SAMPLE_DIR / "intune_devices.json"
SAMPLE_DETECTED_APPS_FILE = SAMPLE_DIR / "intune_detected_apps.json"
SAMPLE_HARDWARE_EXTENDED_FILE = SAMPLE_DIR / "intune_hardware_extended.json"

GRAPH_SCOPE = "https://graph.microsoft.com/.default"
GRAPH_BASE = "https://graph.microsoft.com/v1.0"
GRAPH_BETA = "https://graph.microsoft.com/beta"
GRAPH_DEVICES_URL = f"{GRAPH_BASE}/deviceManagement/managedDevices"


def _use_mock() -> bool:
    return os.getenv("USE_MOCK_DATA", "true").lower() == "true" or not os.getenv("INTUNE_CLIENT_SECRET")


def _get_access_token() -> str:
    import msal

    tenant_id = os.environ["INTUNE_TENANT_ID"]
    client_id = os.environ["INTUNE_CLIENT_ID"]
    client_secret = os.environ["INTUNE_CLIENT_SECRET"]

    app = msal.ConfidentialClientApplication(
        client_id,
        authority=f"https://login.microsoftonline.com/{tenant_id}",
        client_credential=client_secret,
    )
    result = app.acquire_token_for_client(scopes=[GRAPH_SCOPE])
    if "access_token" not in result:
        raise RuntimeError(f"Falha ao autenticar no Graph: {result.get('error_description')}")
    return result["access_token"]


def get_devices() -> list[dict]:
    """Retorna a lista bruta de dispositivos, no formato do Graph API."""
    if _use_mock():
        return json.loads(SAMPLE_FILE.read_text(encoding="utf-8"))

    token = _get_access_token()
    headers = {"Authorization": f"Bearer {token}"}
    devices: list[dict] = []
    url = GRAPH_DEVICES_URL

    with httpx.Client(timeout=30) as client:
        while url:
            resp = client.get(url, headers=headers)
            resp.raise_for_status()
            data = resp.json()
            devices.extend(data.get("value", []))
            url = data.get("@odata.nextLink")

    return devices


def get_detected_apps(device_id: str) -> list[str]:
    """
    Lista de software detectado num dispositivo especifico.

    Graph: GET /deviceManagement/managedDevices/{id}/detectedApps
    Requer a mesma permissao de aplicativo usada em get_devices().
    """
    if _use_mock():
        all_apps = json.loads(SAMPLE_DETECTED_APPS_FILE.read_text(encoding="utf-8"))
        return all_apps.get(device_id, [])

    token = _get_access_token()
    headers = {"Authorization": f"Bearer {token}"}
    url = f"{GRAPH_DEVICES_URL}/{device_id}/detectedApps"

    apps: list[str] = []
    with httpx.Client(timeout=30) as client:
        while url:
            resp = client.get(url, headers=headers)
            resp.raise_for_status()
            data = resp.json()
            for app in data.get("value", []):
                name = app.get("displayName", "")
                version = app.get("version", "")
                apps.append(f"{name} {version}".strip())
            url = data.get("@odata.nextLink")

    return apps


def get_hardware_extended(device_id: str) -> dict | None:
    """
    CPU / RAM / BIOS de um dispositivo, quando disponivel.

    Graph beta (Intune Device Inventory, hoje limitado a Windows 11):
        GET /deviceManagement/managedDevices('{id}')/deviceInventories('Cpu')?$expand=instances(...)
        GET /deviceManagement/managedDevices('{id}')/deviceInventories('Memory')?$expand=instances(...)

    Essa API ainda e beta e nem sempre retorna dado (depende da versao do
    Windows e do agente). Onde nao estiver disponivel, uma alternativa
    comum e um script de deteccao via Intune que grava CPU/RAM/BIOS como
    Extension Attribute -- ai o merge aqui simplesmente le esse atributo
    em vez de chamar o endpoint beta. Retorna None quando nao ha dado.
    """
    if _use_mock():
        all_hw = json.loads(SAMPLE_HARDWARE_EXTENDED_FILE.read_text(encoding="utf-8"))
        return all_hw.get(device_id)

    token = _get_access_token()
    headers = {"Authorization": f"Bearer {token}"}

    try:
        with httpx.Client(timeout=30) as client:
            cpu_resp = client.get(
                f"{GRAPH_BETA}/deviceManagement/managedDevices('{device_id}')/deviceInventories('Cpu')"
                "?$expand=instances($expand=Microsoft.Graph.deviceInventorySimpleItem/properties)",
                headers=headers,
            )
            if cpu_resp.status_code != 200:
                return None
            # A forma exata do payload varia; ajuste o parsing conforme o
            # retorno real da sua tenant antes de confiar neste valor.
            return {"cpu": None, "ram_gb": None, "bios_version": None, "raw": cpu_resp.json()}
    except httpx.HTTPError:
        return None


def sync_device(device_id: str) -> dict:
    """
    Aciona uma sincronizacao imediata do agente Intune na maquina --
    equivalente ao botao "Sync" no admin center. Acao real, documentada:
    POST /deviceManagement/managedDevices/{id}/syncDevice
    https://learn.microsoft.com/en-us/graph/api/intune-devices-manageddevice-syncdevice
    """
    if _use_mock():
        return {"status": "simulado", "detail": "Modo mock -- nenhuma chamada real foi feita."}

    token = _get_access_token()
    headers = {"Authorization": f"Bearer {token}"}
    url = f"{GRAPH_DEVICES_URL}/{device_id}/syncDevice"
    with httpx.Client(timeout=30) as client:
        resp = client.post(url, headers=headers)
        resp.raise_for_status()
    return {"status": "ok"}


def run_remediation(device_id: str) -> dict:
    """
    Tenta acionar sob demanda a Proactive Remediation configurada em
    INTUNE_CLEANUP_REMEDIATION_ID (o mesmo "Remediate.ps1" citado no
    README) para este device.

    ATENCAO -- igual ao aviso em connectors/vicarius.py: ao contrario do
    syncDevice, nao ha hoje um endpoint publico do Graph documentado e
    estavel para "rodar agora" uma Proactive Remediation especifica num
    device especifico (ela roda no schedule configurado no proprio
    assignment). O endpoint abaixo e um palpite razoavel a partir do
    padrao beta de deviceHealthScripts -- confirme contra a documentacao
    mais recente do Graph beta antes de confiar nesta acao em producao,
    ou substitua por outra automacao equivalente.
    """
    remediation_id = os.getenv("INTUNE_CLEANUP_REMEDIATION_ID", "")
    if _use_mock() or not remediation_id:
        return {
            "status": "simulado",
            "detail": "Modo mock ou INTUNE_CLEANUP_REMEDIATION_ID nao configurado -- nenhuma chamada real foi feita.",
        }

    token = _get_access_token()
    headers = {"Authorization": f"Bearer {token}"}
    url = f"{GRAPH_BETA}/deviceManagement/deviceHealthScripts/{remediation_id}/run"
    payload = {"deviceIds": [device_id]}
    with httpx.Client(timeout=30) as client:
        resp = client.post(url, headers=headers, json=payload)
        resp.raise_for_status()
    return {"status": "ok"}
