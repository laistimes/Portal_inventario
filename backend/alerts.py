"""
Motor de regras de alertas do Portal UniControl.

Cada regra abaixo corresponde a um item pedido:
  - Disco abaixo de 15%             -> abre chamado  [fonte real: Intune]
  - CPU acima de 90% por 10 min     -> notifica       [fonte pendente]
  - RAM acima de 95%                -> notifica       [fonte pendente]
  - Offline ha mais de 30 min       -> alerta          [fonte real: MeshCentral, quando implantado]
  - Servico NDD parado              -> alerta          [fonte real: Intune Remediation]
  - Backup falhou                   -> alerta          [fonte pendente]
  - Impressora sem toner            -> alerta          [fonte pendente]
  - Notebook sem BitLocker          -> abre chamado   [fonte real: Intune]
  - Impressora externa instalada    -> alerta          [fonte real: scripts/Get-InstalledPrinters.ps1]

"Fonte pendente" quer dizer: a regra ja esta implementada e pronta pra
funcionar, mas os dados que ela consome ainda sao simulados porque a
integracao real (telemetria continua, ferramenta de backup, gestao de
impressoras de rede) ainda nao foi definida/implantada.
"""

from typing import Optional
from pydantic import BaseModel

from models import Device, Printer


class Alert(BaseModel):
    rule_id: str
    rule_name: str
    severity: str  # "critical" | "warning"
    action: str  # "abre_chamado" | "notifica"
    target_type: str  # "device" | "printer"
    target_id: str
    target_name: str
    message: str
    data_status: str  # "disponivel" | "simulado_pendente_integracao"


RULES = [
    {"id": "disco_baixo", "name": "Disco abaixo de 15%", "action": "abre_chamado", "data_status": "disponivel"},
    {"id": "cpu_alta", "name": "CPU acima de 90% por 10 min", "action": "notifica", "data_status": "simulado_pendente_integracao"},
    {"id": "ram_alta", "name": "RAM acima de 95%", "action": "notifica", "data_status": "simulado_pendente_integracao"},
    {"id": "offline", "name": "Offline ha mais de 30 min", "action": "notifica", "data_status": "simulado_pendente_integracao"},
    {"id": "servico_ndd", "name": "Servico NDD parado", "action": "notifica", "data_status": "simulado_pendente_integracao"},
    {"id": "backup_falhou", "name": "Backup falhou", "action": "notifica", "data_status": "simulado_pendente_integracao"},
    {"id": "impressora_toner", "name": "Impressora sem toner", "action": "notifica", "data_status": "simulado_pendente_integracao"},
    {"id": "sem_bitlocker", "name": "Notebook sem BitLocker", "action": "abre_chamado", "data_status": "disponivel"},
    {"id": "impressora_externa", "name": "Impressora fora da rede corporativa instalada", "action": "notifica", "data_status": "disponivel"},
]
RULES_BY_ID = {r["id"]: r for r in RULES}


def _make(rule_id: str, target_type: str, target_id: str, target_name: str, message: str, severity: str) -> Alert:
    r = RULES_BY_ID[rule_id]
    return Alert(
        rule_id=rule_id, rule_name=r["name"], severity=severity, action=r["action"],
        target_type=target_type, target_id=target_id, target_name=target_name,
        message=message, data_status=r["data_status"],
    )


def evaluate_device_alerts(device: Device) -> list[Alert]:
    alerts: list[Alert] = []

    if device.total_storage_gb and device.free_storage_gb is not None and device.total_storage_gb > 0:
        pct_free = device.free_storage_gb / device.total_storage_gb * 100
        if pct_free < 15:
            alerts.append(_make(
                "disco_baixo", "device", device.id, device.name,
                f"Disco com apenas {pct_free:.0f}% livre ({device.free_storage_gb:.0f} GB de {device.total_storage_gb:.0f} GB)",
                "critical",
            ))

    if device.cpu_percent is not None and device.cpu_percent > 90:
        alerts.append(_make(
            "cpu_alta", "device", device.id, device.name,
            f"CPU em {device.cpu_percent:.0f}% (simulado -- precisa de telemetria continua por tras)",
            "warning",
        ))

    if device.ram_percent is not None and device.ram_percent > 95:
        alerts.append(_make(
            "ram_alta", "device", device.id, device.name,
            f"RAM em {device.ram_percent:.0f}% (simulado -- precisa de telemetria continua por tras)",
            "warning",
        ))

    if device.online is False:
        alerts.append(_make(
            "offline", "device", device.id, device.name,
            f"Sem conexao desde {device.last_seen or 'horario desconhecido'} (simulado -- real assim que o MeshCentral entrar no ar)",
            "warning",
        ))

    if device.service_ndd_status == "stopped":
        alerts.append(_make(
            "servico_ndd", "device", device.id, device.name,
            "Servico NDD nao esta em execucao (simulado -- real via Intune Remediation)",
            "critical",
        ))

    if device.backup_status == "failed":
        alerts.append(_make(
            "backup_falhou", "device", device.id, device.name,
            "Ultimo backup falhou (simulado -- precisa da integracao com a ferramenta de backup)",
            "critical",
        ))

    if device.os == "Windows" and device.bitlocker_status == "disabled":
        alerts.append(_make(
            "sem_bitlocker", "device", device.id, device.name,
            "BitLocker desabilitado neste notebook",
            "critical",
        ))

    for p in device.installed_printers:
        if p.connection == "network" and p.is_corporate is False:
            alerts.append(_make(
                "impressora_externa", "device", device.id, device.name,
                f"Impressora '{p.name}' instalada com IP fora da rede corporativa ({p.ip})",
                "warning",
            ))

    return alerts


def evaluate_printer_alerts(printer: Printer) -> list[Alert]:
    alerts: list[Alert] = []
    if printer.toner_ok is False:
        pct = f" ({printer.toner_level_percent:.0f}%)" if printer.toner_level_percent is not None else ""
        alerts.append(_make(
            "impressora_toner", "printer", printer.id, printer.name,
            f"Toner baixo{pct} (simulado -- precisa de Universal Print ou API do fabricante)",
            "warning",
        ))
    return alerts
