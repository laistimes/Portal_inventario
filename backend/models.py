"""
Modelo unificado de dispositivo.

Junta os campos que vem do Intune (Microsoft Graph - deviceManagement/managedDevices)
com os campos que vem do Vicarius vRx (inventario de ativos / vulnerabilidades).
O merge acontece pelo hostname (deviceName do Intune == hostname do Vicarius).
"""

from typing import Optional
from pydantic import BaseModel


class InstalledPrinter(BaseModel):
    name: str
    driver: Optional[str] = None
    port_name: Optional[str] = None
    ip: Optional[str] = None
    connection: Optional[str] = None  # "network" | "local_or_usb"
    is_corporate: Optional[bool] = None  # None quando nao foi possivel avaliar


class Device(BaseModel):
    # Identificacao
    id: str
    name: str
    serial_number: Optional[str] = None
    model: Optional[str] = None
    manufacturer: Optional[str] = None

    # Origem: Intune
    os: Optional[str] = None
    os_version: Optional[str] = None
    user_principal_name: Optional[str] = None
    compliance_state: Optional[str] = None
    last_sync: Optional[str] = None
    total_storage_gb: Optional[float] = None
    free_storage_gb: Optional[float] = None

    # Origem: Intune - inventario estendido de hardware
    # (via Intune Device Inventory beta ou script de deteccao customizado --
    # ver connectors/intune.py::get_hardware_extended. None quando indisponivel,
    # o que e esperado hoje fora do Windows 11 / sem o script customizado.)
    cpu: Optional[str] = None
    ram_gb: Optional[float] = None
    bios_version: Optional[str] = None

    # Origem: Vicarius
    risk_score: Optional[str] = None
    vulnerabilities_count: Optional[int] = None
    os_patch_status: Optional[str] = None

    # Software instalado, unido de Intune (detectedApps) + Vicarius (installedApps),
    # deduplicado. installed_apps_sources indica de onde cada app apareceu.
    installed_apps: list[str] = []

    # --- Campos usados pelo motor de alertas (ver alerts.py) ---
    # bitlocker_status: real hoje, via Intune (encryption report / compliance).
    bitlocker_status: Optional[str] = None  # "enabled" | "disabled" | "unknown"
    # online/last_seen: real quando o MeshCentral estiver implantado (o agente
    # mantem conexao permanente e sabe na hora quando a maquina cai).
    online: Optional[bool] = None
    last_seen: Optional[str] = None
    # cpu_percent/ram_percent: NAO disponivel hoje via Intune (sem telemetria
    # continua). Simulado ate decidir uma fonte (Azure Monitor Agent, etc).
    cpu_percent: Optional[float] = None
    ram_percent: Optional[float] = None
    # service_ndd_status: real quando existir um Intune Remediation checando
    # o servico. Simulado por enquanto.
    service_ndd_status: Optional[str] = None  # "running" | "stopped" | "unknown"
    # backup_status: NAO disponivel -- depende de qual ferramenta de backup
    # a Unicred usa. Simulado ate essa integracao ser definida.
    backup_status: Optional[str] = None  # "ok" | "failed" | "unknown"

    # Impressoras instaladas NESTA maquina (via Get-InstalledPrinters.ps1,
    # ver scripts/Get-InstalledPrinters.ps1). Real assim que o script for
    # implantado via Intune -- cobre o caso de impressora pessoal/externa
    # instalada pelo usuario fora da rede corporativa, que nenhum
    # inventario de rede (SNMP/Universal Print) consegue enxergar.
    installed_printers: list[InstalledPrinter] = []

    # De onde este device veio: "intune", "vicarius", ou os dois. Usado
    # pelo frontend (rodape da tela de detalhe) e pelas rotas de acao
    # (sync/remediacao so fazem sentido pra device com origem Intune).
    sources: list[str] = []


class Printer(BaseModel):
    """
    Modelo separado pra impressoras de rede monitoradas centralmente
    (nao sao 'Device' -- sem usuario/SO da forma como modelamos).
    Fonte de dados ainda NAO definida: precisa ser Universal Print (se a
    Unicred usar) ou a API/SNMP do fabricante das impressoras. Por
    enquanto, 100% simulado. Nao confundir com InstalledPrinter, que e
    por maquina (essas sim, ja tem um caminho real de implementacao).
    """
    id: str
    name: str
    location: Optional[str] = None
    toner_ok: Optional[bool] = None
    toner_level_percent: Optional[float] = None

    # Meta
    sources: list[str] = []
