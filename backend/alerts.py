"""Alert evaluation only. External notifications/tickets are not dispatched."""
from datetime import datetime, timezone
from pydantic import BaseModel
from models import Device, Printer


class Alert(BaseModel):
    rule_id: str
    rule_name: str
    severity: str
    action: str = "exibir_no_painel"
    target_type: str
    target_id: str
    target_name: str
    message: str
    data_status: str


RULES = [
    {"id": "disco_baixo", "name": "Disco abaixo de 15%"},
    {"id": "cpu_alta", "name": "CPU acima de 90% por 10 min"},
    {"id": "ram_alta", "name": "RAM acima de 95%"},
    {"id": "offline", "name": "Offline ha mais de 30 min"},
    {"id": "servico_ndd", "name": "Servico NDD parado"},
    {"id": "backup_falhou", "name": "Backup falhou"},
    {"id": "impressora_toner", "name": "Impressora sem toner"},
    {"id": "sem_bitlocker", "name": "Windows sem BitLocker"},
    {"id": "impressora_externa", "name": "Impressora fora da rede corporativa instalada"},
]
for rule in RULES:
    rule.update(action="exibir_no_painel", data_status="depende_da_fonte")
RULES_BY_ID = {r["id"]: r for r in RULES}


def _make(rule_id, target, message, severity, source, target_type="device"):
    return Alert(rule_id=rule_id, rule_name=RULES_BY_ID[rule_id]["name"],
                 target_type=target_type, target_id=target.id, target_name=target.name,
                 message=message, severity=severity,
                 data_status="disponivel" if source == "real" else "simulado")


def _elapsed(timestamp: str | None, now: datetime) -> float | None:
    if not timestamp:
        return None
    try:
        value = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        if value.tzinfo is None:
            return None
        seconds = (now - value).total_seconds()
        return seconds if seconds >= 0 else None
    except (TypeError, ValueError):
        return None


def evaluate_device_alerts(device: Device, now: datetime | None = None) -> list[Alert]:
    now = now or datetime.now(timezone.utc)
    result = []

    def add(rule, message, severity="warning", source=None):
        source = source or device.signal_data_status
        if source in {"real", "mock"}:
            result.append(_make(rule, device, message, severity, source))

    if device.total_storage_gb and device.total_storage_gb > 0 and device.free_storage_gb is not None:
        pct = device.free_storage_gb / device.total_storage_gb * 100
        if pct < 15:
            add("disco_baixo", f"Disco com {pct:.0f}% livre", "critical", device.inventory_data_status)

    # A collector must supply a continuous-window measurement. Repeated refresh
    # of a single CPU reading cannot prove ten minutes of high usage.
    age = _elapsed(device.telemetry_collected_at, now)
    if age is not None and age <= 120:
        if (device.cpu_percent is not None and device.cpu_percent > 90
                and device.cpu_high_duration_seconds is not None
                and device.cpu_high_duration_seconds >= 600):
            add("cpu_alta", f"CPU em {device.cpu_percent:.0f}% por pelo menos 10 minutos")
        if device.ram_percent is not None and device.ram_percent > 95:
            add("ram_alta", f"RAM em {device.ram_percent:.0f}%")

    offline_for = _elapsed(device.last_seen, now)
    if device.online is False and offline_for is not None and offline_for > 1800:
        add("offline", f"Sem conexao desde {device.last_seen}")
    if device.service_ndd_status == "stopped":
        add("servico_ndd", "Servico NDD nao esta em execucao", "critical")
    if device.backup_status == "failed":
        add("backup_falhou", "Ultimo backup falhou", "critical")
    if device.os == "Windows" and device.bitlocker_status == "disabled":
        add("sem_bitlocker", "BitLocker desabilitado neste dispositivo Windows", "critical")
    for printer in device.installed_printers:
        if printer.connection == "network" and printer.is_corporate is False:
            add("impressora_externa", f"Impressora '{printer.name}' fora da rede corporativa ({printer.ip})",
                source=device.printer_data_status)
    return result


def evaluate_printer_alerts(printer: Printer) -> list[Alert]:
    if printer.toner_ok is False and printer.data_status in {"real", "mock"}:
        return [_make("impressora_toner", printer, "Toner baixo", "warning",
                      printer.data_status, "printer")]
    return []
