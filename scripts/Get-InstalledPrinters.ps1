# Get-InstalledPrinters.ps1
#
# Descobre TODAS as impressoras instaladas na maquina (nao so as de rede
# corporativa cadastradas por IP), e reporta pro Portal UniControl.
# Resolve o problema de usuarios instalarem impressoras pessoais/externas
# (ex: impressora de casa, via configuracoes do Windows) que nao aparecem
# em nenhum inventario de rede.
#
# Deploy recomendado: Intune > Scripts and remediations > Platform scripts
# (ou Remediations, so com o script de deteccao/relatorio, sem remediacao),
# rodando como SYSTEM, recorrente (o agendamento de check-in do Intune ja
# cobre a frequencia -- nao precisa de logica de agendamento aqui).
#
# IMPORTANTE: ajuste $ApiBase e $ApiKey antes de usar, e ajuste
# $CorporateRanges pras faixas de IP reais da rede da Unicred.

$ApiBase = "https://SEU-PORTAL-INTERNO/api"
$ApiKey  = "TROCAR_PELA_CHAVE_DE_INGESTAO"

# Faixas de IP consideradas "rede corporativa". Ajuste pras faixas reais.
$CorporateRanges = @(
    @{ Network = "10.0.0.0";    Prefix = 8 },
    @{ Network = "172.16.0.0";  Prefix = 12 }
)

function ConvertTo-UInt32IP {
    param([string]$IpAddress)
    $bytes = [System.Net.IPAddress]::Parse($IpAddress).GetAddressBytes()
    [Array]::Reverse($bytes)
    return [BitConverter]::ToUInt32($bytes, 0)
}

function Test-IpIsCorporate {
    param([string]$IpAddress)
    if ([string]::IsNullOrWhiteSpace($IpAddress)) { return $false }
    try {
        $ipNum = ConvertTo-UInt32IP -IpAddress $IpAddress
    } catch {
        return $false
    }
    foreach ($range in $CorporateRanges) {
        try {
            $netNum  = ConvertTo-UInt32IP -IpAddress $range.Network
            $mask    = [uint32]([math]::Pow(2, 32) - [math]::Pow(2, 32 - $range.Prefix))
            if (($ipNum -band $mask) -eq ($netNum -band $mask)) { return $true }
        } catch { continue }
    }
    return $false
}

# Regex simples pra pegar um IPv4 dentro do nome/porta (cobre portas do
# tipo "IP_192.168.1.50" e afins)
function Get-IpFromPortName {
    param([string]$PortName)
    if ($PortName -match "(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})") {
        return $Matches[1]
    }
    return $null
}

$report = @()

Get-Printer -ErrorAction SilentlyContinue | ForEach-Object {
    $printer = $_
    $portInfo = Get-PrinterPort -Name $printer.PortName -ErrorAction SilentlyContinue

    $ip = $null
    if ($portInfo -and $portInfo.PrinterHostAddress) {
        $ip = $portInfo.PrinterHostAddress
    } else {
        $ip = Get-IpFromPortName -PortName $printer.PortName
    }

    $isNetwork = -not [string]::IsNullOrWhiteSpace($ip)
    $isCorporate = if ($isNetwork) { Test-IpIsCorporate -IpAddress $ip } else { $null }

    $report += [PSCustomObject]@{
        name        = $printer.Name
        driver      = $printer.DriverName
        portName    = $printer.PortName
        ip          = $ip
        connection  = if ($isNetwork) { "network" } else { "local_or_usb" }
        isCorporate = $isCorporate
    }
}

$body = @{
    deviceName = $env:COMPUTERNAME
    collectedAt = (Get-Date).ToUniversalTime().ToString("o")
    printers   = $report
} | ConvertTo-Json -Depth 5

try {
    Invoke-RestMethod -Uri "$ApiBase/devices/report-printers" `
        -Method POST `
        -Headers @{ Authorization = "Bearer $ApiKey" } `
        -ContentType "application/json" `
        -Body $body `
        -TimeoutSec 20 | Out-Null
    Write-Output "Relatorio de impressoras enviado: $($report.Count) impressora(s) encontrada(s)."
    exit 0
} catch {
    Write-Output "Falha ao enviar relatorio de impressoras: $($_.Exception.Message)"
    exit 1
}
