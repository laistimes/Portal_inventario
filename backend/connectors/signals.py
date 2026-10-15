"""
Conector "guarda-chuva" para os sinais usados pelo motor de alertas que
ainda nao tem fonte real definida ou que ainda depende de um sistema a
ser implantado. Hoje: 100% mock. Quando cada fonte for implantada de
verdade, o ideal e separar isso em conectores proprios (ex:
connectors/meshcentral.py, connectors/azure_monitor.py,
connectors/backup.py) em vez de manter tudo junto aqui.

Mapa de onde cada campo deve vir, na vida real:
- bitlocker_status   -> Microsoft Intune (ja é uma fonte real, so nao foi
                        ligada ainda no conector do Intune)
- online / last_seen -> MeshCentral (status de conexao do agente)
- service_ndd_status -> Intune Remediation (script de deteccao do servico)
- cpu_percent/ram_percent -> SEM fonte definida. Intune nao tem telemetria
                        continua; precisaria de Azure Monitor Agent (ou
                        equivalente) reportando metricas pro Log Analytics.
- backup_status      -> SEM fonte definida. Depende de qual ferramenta de
                        backup a Unicred usa (Veeam, Azure Backup, outra).
"""

import json
from settings import demo_mode
from pathlib import Path

SAMPLE_SIGNALS_FILE = Path(__file__).parent.parent / "sample_data" / "alert_signals.json"
SAMPLE_PRINTERS_FILE = Path(__file__).parent.parent / "sample_data" / "printers.json"


def get_alert_signals(device_id: str) -> dict:
    """Sinais extras usados pelas regras de alerta, para um dispositivo."""
    if not demo_mode():
        return {}
    all_signals = json.loads(SAMPLE_SIGNALS_FILE.read_text(encoding="utf-8"))
    return all_signals.get(device_id, {})


def get_printers() -> list[dict]:
    """Lista de impressoras monitoradas (100% simulado por enquanto)."""
    if not demo_mode():
        return []
    return [dict(p, data_status="mock") for p in json.loads(SAMPLE_PRINTERS_FILE.read_text(encoding="utf-8"))]
