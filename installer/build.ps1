<#
.SYNOPSIS
  DroidPulse - build do instalador Windows (Inno Setup) e/ou pacote-fonte.

.DESCRIPTION
  Prepara installer\payload\app (copia limpa do repositorio, sem .git,
  node_modules, .next, .venv, .env ou bancos), compila
  installer\windows\DroidPulse.iss com o ISCC.exe do Inno Setup 6 e
  gera installer\dist\DroidPulse-Setup-8.0.0.exe + SHA256SUMS.txt.

  Se o Inno Setup nao estiver instalado, NAO finge binario: mostra o
  comando exato para instalar a ferramenta e compilar. Use -PackageOnly
  para gerar apenas o .zip com as fontes do instalador.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File installer\build.ps1
  powershell -ExecutionPolicy Bypass -File installer\build.ps1 -PackageOnly
#>
[CmdletBinding()]
param(
    [switch]$PackageOnly,
    [string]$IsccPath = ''
)

$ErrorActionPreference = 'Stop'
$InstallerDir = $PSScriptRoot
$RepoDir = (Resolve-Path (Join-Path $InstallerDir '..')).Path
$PayloadApp = Join-Path $InstallerDir 'payload\app'
$DistDir = Join-Path $InstallerDir 'dist'
$Version = '8.0.0'

function Stage-Payload {
    Write-Host "Preparando payload em $PayloadApp ..."
    if (Test-Path (Join-Path $InstallerDir 'payload')) {
        Remove-Item (Join-Path $InstallerDir 'payload') -Recurse -Force
    }
    New-Item -ItemType Directory -Force -Path $PayloadApp | Out-Null
    $robocopyArgs = @(
        $RepoDir, $PayloadApp, '/MIR', '/NFL', '/NDL', '/NJH', '/NJS', '/NP',
        '/XD', '.git', 'node_modules', '.next', '.venv', '__pycache__', '.pytest_cache', 'dist', 'payload',
        '/XF', '.env', '.env.local', '*.db'
    )
    & robocopy @robocopyArgs | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "robocopy falhou (codigo $LASTEXITCODE)." }
    # Trava: segredo local nunca entra no pacote.
    if (Test-Path (Join-Path $PayloadApp '.env')) {
        throw 'Payload contem .env; abortando para nao vazar segredo no instalador.'
    }
}

function Find-Iscc {
    if ($IsccPath) { return $IsccPath }
    $candidates = @(
        (Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 6\ISCC.exe'),
        (Join-Path $env:ProgramFiles 'Inno Setup 6\ISCC.exe')
    )
    foreach ($candidate in $candidates) {
        if ($candidate -and (Test-Path $candidate)) { return $candidate }
    }
    $cmd = Get-Command ISCC.exe -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    return $null
}

New-Item -ItemType Directory -Force -Path $DistDir | Out-Null
Stage-Payload

if (-not $PackageOnly) {
    $iscc = Find-Iscc
    if (-not $iscc) {
        Write-Host ''
        Write-Host 'Inno Setup 6 nao encontrado; nenhum .exe foi gerado (sem fingir binario).'
        Write-Host 'Para compilar no Windows:'
        Write-Host '  winget install --id JRSoftware.InnoSetup --exact'
        Write-Host '  powershell -ExecutionPolicy Bypass -File installer\build.ps1'
        Write-Host 'O payload ja ficou pronto em installer\payload\app.'
    } else {
        Write-Host "Compilando com $iscc ..."
        & $iscc (Join-Path $InstallerDir 'windows\DroidPulse.iss')
        if ($LASTEXITCODE -ne 0) { throw "ISCC falhou (codigo $LASTEXITCODE)." }
        $exe = Join-Path $DistDir "DroidPulse-Setup-$Version.exe"
        if (-not (Test-Path $exe)) { throw "ISCC terminou sem gerar $exe." }
        Write-Host "Gerado: $exe"
    }
}

# Pacote-fonte (sempre): instaladores + README, sem payload/dist/.env.
$zip = Join-Path $DistDir "droidpulse-installer-$Version.zip"
if (Test-Path $zip) { Remove-Item $zip -Force }
$sourceFiles = @(
    (Join-Path $InstallerDir 'README.md'),
    (Join-Path $InstallerDir 'build.ps1'),
    (Join-Path $InstallerDir 'build.sh'),
    (Join-Path $InstallerDir 'linux'),
    (Join-Path $InstallerDir 'windows')
)
Compress-Archive -Path $sourceFiles -DestinationPath $zip
Write-Host "Gerado: $zip"

# Checksums de tudo que esta em dist.
$sumsFile = Join-Path $DistDir 'SHA256SUMS.txt'
$lines = Get-ChildItem $DistDir -File |
    Where-Object { $_.Name -ne 'SHA256SUMS.txt' } |
    Sort-Object Name |
    ForEach-Object { "$((Get-FileHash $_.FullName -Algorithm SHA256).Hash.ToLower())  $($_.Name)" }
[IO.File]::WriteAllLines($sumsFile, $lines, (New-Object Text.UTF8Encoding($false)))
Write-Host "Checksums: $sumsFile"
$lines | ForEach-Object { Write-Host "  $_" }
