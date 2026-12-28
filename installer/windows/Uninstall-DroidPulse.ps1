<#
.SYNOPSIS
  DroidPulse - desinstalador Windows (seguro por padrao).

.DESCRIPTION
  Padrao: para os containers SEM apagar volumes, remove atalhos e arquivos
  do app e PRESERVA um backup do .env em <InstallDir>\dados-preservados\.
  So apaga dados de verdade com -RemoveData (+ confirmacao explicita).

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\Uninstall-DroidPulse.ps1 -DryRun
  powershell -ExecutionPolicy Bypass -File .\Uninstall-DroidPulse.ps1
  powershell -ExecutionPolicy Bypass -File .\Uninstall-DroidPulse.ps1 -RemoveData
#>
[CmdletBinding()]
param(
    [string]$InstallDir = (Join-Path $env:LOCALAPPDATA 'DroidPulse'),
    [switch]$RemoveData,
    [switch]$DryRun,
    [switch]$Yes,
    [switch]$FromInno
)

$ErrorActionPreference = 'Stop'
$AppDir = Join-Path $InstallDir 'app'
$EnvFile = Join-Path $AppDir '.env'

function Invoke-Step {
    param([string]$Description, [scriptblock]$Block)
    if ($DryRun) {
        Write-Host "  [dry-run] $Description"
    } else {
        Write-Host "  $Description"
        & $Block
    }
}

# Trava de seguranca: so apaga diretorio que o instalador marcou como nosso.
$marker = Join-Path $InstallDir '.droidpulse-install'
if (-not (Test-Path $marker)) {
    throw "$InstallDir nao tem o marcador .droidpulse-install. Recusando apagar um diretorio que nao foi criado pelo instalador do DroidPulse."
}
$resolved = (Resolve-Path $InstallDir).Path
if ($resolved -in @($env:USERPROFILE, $env:LOCALAPPDATA, [IO.Path]::GetPathRoot($resolved))) {
    throw "InstallDir perigoso demais: $resolved"
}

Write-Host "Desinstalando DroidPulse de $InstallDir"
if ($DryRun) { Write-Host '(-DryRun: nada sera alterado)' }

if ($RemoveData -and -not $DryRun -and -not $Yes) {
    Write-Host 'ATENCAO: -RemoveData apaga volumes do Postgres/backups e o .env. Sem volta.'
    $answer = Read-Host 'Digite APAGAR para confirmar'
    if ($answer -ne 'APAGAR') { Write-Host 'Cancelado.'; return }
}

# 1. Para a stack (com ou sem volumes)
if ((Test-Path (Join-Path $AppDir 'docker-compose.yml')) -and
    (Get-Command docker -ErrorAction SilentlyContinue)) {
    $downArgs = @('compose', '--project-directory', $AppDir, 'down', '--remove-orphans')
    if ($RemoveData) { $downArgs += '-v' }
    Invoke-Step "docker $($downArgs -join ' ')" {
        & docker @downArgs
        if ($LASTEXITCODE -ne 0) {
            Write-Host '  AVISO: docker compose down falhou (daemon parado?); seguindo com a remocao de arquivos.'
        }
    }
} else {
    Write-Host '  Docker/app nao encontrados; pulando parada dos containers.'
}

# 2. Atalhos (Area de Trabalho + Menu Iniciar)
$desktop = [Environment]::GetFolderPath('Desktop')
$startMenu = Join-Path ([Environment]::GetFolderPath('Programs')) 'DroidPulse'
$shortcutNames = @(
    'DroidPulse - Iniciar.lnk', 'DroidPulse - Parar.lnk', 'DroidPulse - Status.lnk',
    'DroidPulse - Abrir Painel.lnk', 'DroidPulse - Desinstalar.lnk'
)
foreach ($name in $shortcutNames) {
    $path = Join-Path $desktop $name
    if (Test-Path $path) {
        Invoke-Step "Remover atalho $path" { Remove-Item $path -Force }
    }
}
if (Test-Path $startMenu) {
    Invoke-Step "Remover pasta do Menu Iniciar $startMenu" {
        Remove-Item $startMenu -Recurse -Force
    }
}

# 3. Arquivos do app / dados
# Com -FromInno, quem apaga os arquivos instalados e o desinstalador do
# Inno Setup; aqui so paramos a stack, removemos atalhos e preservamos o .env.
if ($RemoveData) {
    if (-not $FromInno) {
        Invoke-Step "Remover $InstallDir por completo" {
            Remove-Item $InstallDir -Recurse -Force
        }
    }
    Write-Host 'DroidPulse removido por completo (incluindo dados e volumes).'
} else {
    $preserveDir = Join-Path $InstallDir 'dados-preservados'
    if (Test-Path $EnvFile) {
        Invoke-Step "Preservar backup do .env em $preserveDir\env.backup" {
            New-Item -ItemType Directory -Force -Path $preserveDir | Out-Null
            Copy-Item $EnvFile (Join-Path $preserveDir 'env.backup') -Force
            try {
                & icacls (Join-Path $preserveDir 'env.backup') /inheritance:r /grant:r "$($env:USERNAME):F" | Out-Null
            } catch { }
        }
    }
    if (-not $FromInno) {
        Invoke-Step "Remover arquivos do app em $AppDir" {
            if (Test-Path $AppDir) { Remove-Item $AppDir -Recurse -Force }
        }
    }
    Write-Host ''
    Write-Host 'DroidPulse desinstalado. Dados preservados:'
    Write-Host '  - Volumes Docker (Postgres/backups): intactos'
    Write-Host "  - Backup do .env: $preserveDir\env.backup (segredos locais; guarde ou apague)"
    Write-Host 'Para apagar tudo depois: Uninstall-DroidPulse.ps1 -RemoveData'
    Write-Host 'Para reinstalar reaproveitando: copie env.backup para app\.env apos instalar.'
}

if (-not $DryRun -and [Environment]::UserInteractive -and -not $FromInno) {
    Read-Host 'Pressione Enter para fechar' | Out-Null
}
