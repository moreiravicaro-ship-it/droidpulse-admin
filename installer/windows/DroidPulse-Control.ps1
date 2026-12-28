<#
.SYNOPSIS
  DroidPulse - controle local no Windows (usado pelos atalhos).

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\DroidPulse-Control.ps1 -Action Start
  powershell -ExecutionPolicy Bypass -File .\DroidPulse-Control.ps1 -Action Status
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('Start', 'Stop', 'Restart', 'Status', 'Open', 'Logs')]
    [string]$Action,
    [string]$InstallDir = (Join-Path $env:LOCALAPPDATA 'DroidPulse'),
    [switch]$NoPause
)

$ErrorActionPreference = 'Stop'
$AppDir = Join-Path $InstallDir 'app'
$PanelUrl = 'http://localhost:3000'
$HealthUrl = 'http://127.0.0.1:8000/health'

function Test-DockerDaemon {
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { return $false }
    $job = Start-Job -ScriptBlock { docker info --format '{{.ServerVersion}}' 2>$null }
    try {
        if (Wait-Job $job -Timeout 10) {
            return [bool](Receive-Job $job -ErrorAction SilentlyContinue)
        }
        return $false
    } finally {
        Stop-Job $job -ErrorAction SilentlyContinue
        Remove-Job $job -Force -ErrorAction SilentlyContinue
    }
}

function Assert-Ready {
    if (-not (Test-Path (Join-Path $AppDir 'docker-compose.yml'))) {
        throw "DroidPulse nao encontrado em $AppDir. Rode o instalador primeiro."
    }
    if (-not (Test-Path (Join-Path $AppDir '.env'))) {
        throw "$AppDir\.env ausente. Rode o instalador para gerar os segredos locais."
    }
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
        throw 'Docker nao instalado. Instale o Docker Desktop (winget install --id Docker.DockerDesktop --exact).'
    }
}

function Invoke-Compose {
    param([string[]]$ComposeArgs)
    Push-Location $AppDir
    try {
        & docker compose @ComposeArgs
        if ($LASTEXITCODE -ne 0) { throw "docker compose $($ComposeArgs -join ' ') falhou (codigo $LASTEXITCODE)." }
    } finally { Pop-Location }
}

function Start-Stack {
    Assert-Ready
    if (-not (Test-DockerDaemon)) {
        $dockerDesktop = Join-Path $env:ProgramFiles 'Docker\Docker\Docker Desktop.exe'
        if (Test-Path $dockerDesktop) {
            Write-Host 'Abrindo o Docker Desktop e aguardando o daemon (ate 2 min)...'
            Start-Process $dockerDesktop | Out-Null
            $deadline = (Get-Date).AddSeconds(120)
            while ((Get-Date) -lt $deadline -and -not (Test-DockerDaemon)) {
                Start-Sleep -Seconds 5
            }
        }
    }
    if (-not (Test-DockerDaemon)) {
        throw 'Daemon Docker nao responde. Abra o Docker Desktop, aguarde ficar pronto e tente de novo.'
    }
    Invoke-Compose @('up', '-d', '--build')
    $healthy = $false
    foreach ($i in 1..60) {
        try {
            if (Invoke-RestMethod -Uri $HealthUrl -TimeoutSec 2) { $healthy = $true; break }
        } catch { Start-Sleep -Seconds 2 }
    }
    if ($healthy) { Write-Host "API saudavel: $HealthUrl" }
    else { Write-Host "AVISO: API ainda nao respondeu em $HealthUrl (veja a acao Logs)." }
    Write-Host "Painel: $PanelUrl  |  Portal do cliente: $PanelUrl/cliente"
}

function Stop-Stack {
    Assert-Ready
    Invoke-Compose @('down')
    Write-Host 'Parado. Volumes (Postgres, backups) preservados.'
}

try {
    switch ($Action) {
        'Start'   { Start-Stack }
        'Stop'    { Stop-Stack }
        'Restart' { Stop-Stack; Start-Stack }
        'Open'    {
            Write-Host "Abrindo $PanelUrl (se nao carregar, use a acao Start primeiro)."
            Start-Process $PanelUrl
        }
        'Logs'    {
            Assert-Ready
            Push-Location $AppDir
            try { & docker compose logs -f --tail 200 } finally { Pop-Location }
        }
        'Status'  {
            Assert-Ready
            if (Test-DockerDaemon) {
                Push-Location $AppDir
                try { & docker compose ps } finally { Pop-Location }
            } else {
                Write-Host 'Daemon Docker nao responde (Docker Desktop fechado?).'
            }
            try {
                $health = Invoke-RestMethod -Uri $HealthUrl -TimeoutSec 3
                Write-Host "API: OK ($HealthUrl) -> $($health | ConvertTo-Json -Compress)"
            } catch { Write-Host "API: sem resposta em $HealthUrl" }
            try {
                $null = Invoke-WebRequest -Uri $PanelUrl -TimeoutSec 3 -UseBasicParsing
                Write-Host "Painel: OK ($PanelUrl)"
            } catch { Write-Host "Painel: sem resposta em $PanelUrl" }
            $providerLine = Get-Content (Join-Path $AppDir '.env') |
                Where-Object { $_ -match '^DROIDPULSE_PROVIDER=' } | Select-Object -First 1
            if ($providerLine) { Write-Host "Provedor no .env: $($providerLine.Split('=')[1])" }
        }
    }
} catch {
    Write-Host "ERRO: $($_.Exception.Message)" -ForegroundColor Red
    if (-not $NoPause -and [Environment]::UserInteractive) {
        Read-Host 'Pressione Enter para fechar' | Out-Null
    }
    exit 1
}

if (-not $NoPause -and [Environment]::UserInteractive -and $Action -ne 'Open') {
    Read-Host 'Pressione Enter para fechar' | Out-Null
}
