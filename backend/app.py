"""
Portal de Inventario - backend.

Junta dados do Intune (hardware/compliance) com dados do Vicarius vRx
(risco/vulnerabilidades) num modelo unico de dispositivo, exposto via
uma API REST simples para o frontend consumir. Os dados ficam num cache
em memoria (ver cache.py) atualizado em background a cada
REFRESH_INTERVAL_SECONDS, e /api/stream empurra atualizacoes via
Server-Sent Events assim que um refresh novo termina -- e o que da o
efeito de "quase tempo real" sem precisar de infraestrutura extra
(Redis, fila, websocket).

Rodar localmente:
    cd backend
    pip install -r requirements.txt
    uvicorn app:app --reload --port 8000

Depois abra frontend/index.html no navegador (ele aponta pra
http://localhost:8000 por padrao).
"""

import json
import logging
import os
import secrets
from contextlib import asynccontextmanager

from dotenv import load_dotenv

load_dotenv()

from fastapi import Depends, FastAPI, HTTPException, Header, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

import auth
import cache as cache_module
from connectors import intune, vicarius, signals
from models import Device, Printer, InstalledPrinter
import alerts as alerts_module
import printer_reports

logger = logging.getLogger("uvicorn.error")

device_cache: cache_module.DeviceCache | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global device_cache
    device_cache = cache_module.DeviceCache(_build_devices, _build_alerts)
    # Primeiro carregamento e sincrono, pra a primeira requisicao ja
    # vir com dado (senao o frontend abriria com a lista vazia ate o
    # primeiro ciclo do scheduler rodar).
    await device_cache.refresh_once()
    device_cache.start()
    yield
    await device_cache.stop()


app = FastAPI(title="Portal de Inventario", version="0.2.0", lifespan=lifespan)

# Em producao, restrinja CORS_ALLOWED_ORIGINS (.env) ao dominio real do
# frontend -- "*" so e aceitavel rodando 100% local/prototipo.
_cors_origins = [o.strip() for o in os.getenv("CORS_ALLOWED_ORIGINS", "*").split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Chave usada pelo script Get-InstalledPrinters.ps1 pra autenticar o POST.
# Isso e so pra prototipo -- em producao, trocar por autenticacao de
# verdade (ex: client credentials do Entra ID), nao um valor fixo em .env.
PRINTER_REPORT_API_KEY = os.getenv("PRINTER_REPORT_API_KEY", "dev-only-change-me")

if not intune._use_mock() and PRINTER_REPORT_API_KEY == "dev-only-change-me":
    logger.warning(
        "PRINTER_REPORT_API_KEY continua no valor padrao de desenvolvimento "
        "enquanto o backend ja esta configurado para dados reais. Troque essa "
        "chave no .env antes de expor este backend fora da sua maquina."
    )


def _bytes_to_gb(value) -> float | None:
    if value is None:
        return None
    return round(value / (1024**3), 1)


def _build_devices() -> list[Device]:
    intune_devices = intune.get_devices()
    vicarius_assets = vicarius.get_assets()

    # indexa ativos do Vicarius por hostname (case-insensitive) pra merge rapido
    vicarius_by_host = {a["hostname"].lower(): a for a in vicarius_assets}

    devices: list[Device] = []
    for d in intune_devices:
        hostname = d.get("deviceName", "")
        vrx = vicarius_by_host.get(hostname.lower())

        sources = ["intune"]
        if vrx:
            sources.append("vicarius")

        device_id = d.get("id", hostname)

        # Software: uniao de detectedApps (Intune) + installedApps (Vicarius), deduplicado
        intune_apps = intune.get_detected_apps(device_id)
        vicarius_apps = vrx.get("installedApps", []) if vrx else []
        merged_apps = sorted(dict.fromkeys(intune_apps + vicarius_apps))

        # Hardware estendido (CPU/RAM/BIOS) -- None quando indisponivel
        hw = intune.get_hardware_extended(device_id) or {}

        # Sinais usados pelo motor de alertas (ver connectors/signals.py
        # para o mapa de qual fonte real substitui cada mock)
        sig = signals.get_alert_signals(device_id)

        # Impressoras instaladas nesta maquina, reportadas por
        # scripts/Get-InstalledPrinters.ps1 (ver printer_reports.py)
        installed_printers = [
            InstalledPrinter(**p) for p in printer_reports.get_installed_printers(hostname)
        ]

        devices.append(
            Device(
                id=device_id,
                name=hostname,
                serial_number=d.get("serialNumber"),
                model=d.get("model"),
                manufacturer=d.get("manufacturer"),
                os=d.get("operatingSystem"),
                os_version=d.get("osVersion"),
                user_principal_name=d.get("userPrincipalName"),
                compliance_state=d.get("complianceState"),
                last_sync=d.get("lastSyncDateTime"),
                total_storage_gb=_bytes_to_gb(d.get("totalStorageSpaceInBytes")),
                free_storage_gb=_bytes_to_gb(d.get("freeStorageSpaceInBytes")),
                cpu=hw.get("cpu"),
                ram_gb=hw.get("ram_gb"),
                bios_version=hw.get("bios_version"),
                risk_score=vrx.get("riskScore") if vrx else None,
                vulnerabilities_count=vrx.get("vulnerabilitiesCount") if vrx else None,
                os_patch_status=vrx.get("osPatchStatus") if vrx else None,
                installed_apps=merged_apps,
                sources=sources,
                bitlocker_status=sig.get("bitlocker_status"),
                online=sig.get("online"),
                last_seen=sig.get("last_seen"),
                cpu_percent=sig.get("cpu_percent"),
                ram_percent=sig.get("ram_percent"),
                service_ndd_status=sig.get("service_ndd_status"),
                backup_status=sig.get("backup_status"),
                installed_printers=installed_printers,
            )
        )

    # ativos do Vicarius que nao tem par no Intune (ex: Linux/servidor sem agente Intune)
    intune_hosts = {d.get("deviceName", "").lower() for d in intune_devices}
    for a in vicarius_assets:
        if a["hostname"].lower() not in intune_hosts:
            devices.append(
                Device(
                    id=a["assetId"],
                    name=a["hostname"],
                    risk_score=a.get("riskScore"),
                    vulnerabilities_count=a.get("vulnerabilitiesCount"),
                    os_patch_status=a.get("osPatchStatus"),
                    installed_apps=a.get("installedApps", []),
                    sources=["vicarius"],
                )
            )

    return devices


def _build_alerts(devices: list[Device]) -> list[alerts_module.Alert]:
    result: list[alerts_module.Alert] = []
    for d in devices:
        result.extend(alerts_module.evaluate_device_alerts(d))
    for p in signals.get_printers():
        result.extend(alerts_module.evaluate_printer_alerts(Printer(**p)))
    return result


def _get_cache() -> cache_module.DeviceCache:
    assert device_cache is not None, "cache ainda nao inicializado (lifespan nao rodou)"
    return device_cache


@app.get("/api/devices", response_model=list[Device])
def list_devices(user=Depends(auth.require_user)):
    return _get_cache().devices


@app.get("/api/devices/{device_id}", response_model=Device)
def get_device(device_id: str, user=Depends(auth.require_user)):
    device = _get_cache().find_device(device_id)
    if device is None:
        raise HTTPException(status_code=404, detail="Dispositivo nao encontrado")
    return device


@app.post("/api/devices/{device_id}/actions/sync")
def sync_device_action(device_id: str, user=Depends(auth.require_user)):
    device = _get_cache().find_device(device_id)
    if device is None:
        raise HTTPException(status_code=404, detail="Dispositivo nao encontrado")
    if "intune" not in device.sources:
        raise HTTPException(status_code=400, detail="Acao disponivel apenas para dispositivos com origem Intune")
    return intune.sync_device(device_id)


@app.post("/api/devices/{device_id}/actions/remediation")
def run_remediation_action(device_id: str, user=Depends(auth.require_user)):
    device = _get_cache().find_device(device_id)
    if device is None:
        raise HTTPException(status_code=404, detail="Dispositivo nao encontrado")
    if "intune" not in device.sources:
        raise HTTPException(status_code=400, detail="Acao disponivel apenas para dispositivos com origem Intune")
    return intune.run_remediation(device_id)


@app.post("/api/devices/report-printers")
def report_printers(payload: dict, authorization: str = Header(default="")):
    """
    Recebe o relatorio do scripts/Get-InstalledPrinters.ps1.

    Corpo esperado: {"deviceName": "...", "collectedAt": "...", "printers": [...]}
    Autenticacao: header Authorization: Bearer <PRINTER_REPORT_API_KEY>
    (trocar por algo de verdade -- ex: validar um token do Entra ID --
    antes de ir pra producao). Nao usa auth.require_user porque quem
    chama aqui e um script rodando como SYSTEM na maquina do usuario, nao
    uma pessoa logada no portal.
    """
    expected = f"Bearer {PRINTER_REPORT_API_KEY}"
    if not secrets.compare_digest(authorization, expected):
        raise HTTPException(status_code=401, detail="Nao autorizado")

    device_name = payload.get("deviceName")
    raw_printers = payload.get("printers", [])
    if not device_name:
        raise HTTPException(status_code=400, detail="deviceName e obrigatorio")

    # O script PowerShell manda camelCase (portName/isCorporate); o modelo
    # InstalledPrinter usa snake_case. Normaliza aqui antes de persistir,
    # pra guardar sempre no mesmo formato.
    printers = [
        {
            "name": p.get("name"),
            "driver": p.get("driver"),
            "port_name": p.get("portName", p.get("port_name")),
            "ip": p.get("ip"),
            "connection": p.get("connection"),
            "is_corporate": p.get("isCorporate", p.get("is_corporate")),
        }
        for p in raw_printers
    ]

    printer_reports.save_report(device_name, printers)
    return {"status": "ok", "deviceName": device_name, "printersReceived": len(printers)}


@app.get("/api/printers", response_model=list[Printer])
def list_printers(user=Depends(auth.require_user)):
    return [Printer(**p) for p in signals.get_printers()]


@app.get("/api/alerts", response_model=list[alerts_module.Alert])
def list_alerts(user=Depends(auth.require_user)):
    return _get_cache().alerts


@app.get("/api/alerts/rules")
def list_alert_rules(user=Depends(auth.require_user)):
    """Cataloga as regras configuradas e se a fonte de dados ja e real ou simulada."""
    return alerts_module.RULES


@app.post("/api/refresh")
async def force_refresh(user=Depends(auth.require_user)):
    """Forca um ciclo de atualizacao imediato (botao 'atualizar agora' no frontend)."""
    await _get_cache().refresh_once()
    return {"status": "ok", "updatedAt": _get_cache().updated_at}


def _snapshot_payload(c: cache_module.DeviceCache) -> str:
    payload = {
        "devices": [d.model_dump() for d in c.devices],
        "alerts": [a.model_dump() for a in c.alerts],
        "updatedAt": c.updated_at,
    }
    return f"data: {json.dumps(payload, default=str)}\n\n"


@app.get("/api/stream")
async def stream_devices(request: Request, user=Depends(auth.require_user)):
    """
    Server-Sent Events: manda o snapshot atual assim que conecta, e um
    novo snapshot toda vez que o cache atualiza (ver cache.py). E o que
    aproxima o portal de "tempo real" sem precisar de websocket/infra
    extra -- so uma conexao HTTP de longa duracao com o navegador.

    Usa fetch()+ReadableStream no frontend (nao o EventSource nativo),
    porque o EventSource do navegador nao permite mandar o header
    Authorization -- e essa rota tambem exige login como as outras.
    """
    c = _get_cache()

    async def event_generator():
        if await request.is_disconnected():
            return
        yield _snapshot_payload(c)
        last_version = c.version
        while not await request.is_disconnected():
            new_version = await c.wait_for_update(last_version, timeout=25.0)
            if new_version != last_version:
                yield _snapshot_payload(c)
                last_version = new_version
            else:
                yield ": heartbeat\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/api/health")
def health():
    return {"status": "ok", "mock_mode": intune._use_mock() and vicarius._use_mock()}
