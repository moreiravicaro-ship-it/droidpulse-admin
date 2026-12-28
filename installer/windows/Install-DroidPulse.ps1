<#
.SYNOPSIS
  DroidPulse - instalador Windows (PowerShell 5.1+ / PowerShell 7).

.DESCRIPTION
  Diagnostica Windows/virtualizacao/WSL2/Docker Desktop/Git/Node/Python,
  oferece instalar o que falta via winget (somente com confirmacao), copia
  o app para %LOCALAPPDATA%\DroidPulse\app, gera .env local com segredos
  aleatorios (nunca exibidos), cria atalhos Iniciar/Parar/Status/Abrir
  Painel/Desinstalar e sobe painel+API+worker+Postgres via Docker Compose
  em 127.0.0.1:3000/8000, provedor "simulated" por padrao.

  IMPORTANTE - Redroid/farm: Android real (redroid) NAO roda nativo no
  Windows e este instalador nao promete isso. Farm local exige Linux com
  kernel compativel (binder/ashmem ou memfd): Ubuntu em dual boot
  (recomendado) ou WSL2 somente se o diagnostico confirmar binder no
  kernel do WSL2 (o kernel padrao da Microsoft normalmente NAO tem).
  No Windows, o caminho suportado e painel local + simulated/VMOS.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\Install-DroidPulse.ps1 -Check
  powershell -ExecutionPolicy Bypass -File .\Install-DroidPulse.ps1 -DryRun
  powershell -ExecutionPolicy Bypass -File .\Install-DroidPulse.ps1
#>
[CmdletBinding()]
param(
    [switch]$Check,
    [switch]$DryRun,
    [switch]$Yes,
    [switch]$NoStart,
    [switch]$OpenPanel,
    [switch]$SkipShortcuts,
    [switch]$PromptAdminPassword,
    [string]$InstallDir = (Join-Path $env:LOCALAPPDATA 'DroidPulse'),
    [string]$SourceDir = '',
    [string]$AdminEmail = 'admin@localhost'
)

$ErrorActionPreference = 'Stop'
$script:AppDir = Join-Path $InstallDir 'app'
$script:EnvFile = Join-Path $script:AppDir '.env'

if (-not $SourceDir) {
    if ($PSScriptRoot) {
        # installer\windows -> raiz do repositorio
        $SourceDir = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
    } else {
        $SourceDir = (Get-Location).Path
    }
}

function Write-Ok   { param([string]$Msg) Write-Host "  [OK]    $Msg" }
function Write-Warn { param([string]$Msg) Write-Host "  [AVISO] $Msg" }
function Write-Miss { param([string]$Msg) Write-Host "  [FALTA] $Msg" }
function Write-Info { param([string]$Msg) Write-Host $Msg }

function Test-Cmd {
    param([string]$Name)
    return [bool](Get-Command $Name -ErrorAction SilentlyContinue)
}

function Get-CmdVersion {
    param([string]$Name, [string[]]$VersionArgs = @('--version'))
    try {
        $out = & $Name @VersionArgs 2>$null | Select-Object -First 1
        if ($LASTEXITCODE -ne 0 -or -not $out) { return $null }
        return ([string]$out).Trim()
    } catch { return $null }
}

function Confirm-Action {
    param([string]$Prompt)
    if ($Yes) { Write-Info "  (confirmado via -Yes) $Prompt"; return $true }
    if (-not [Environment]::UserInteractive) {
        Write-Warn "Sessao nao interativa e sem -Yes; pulando: $Prompt"
        return $false
    }
    $answer = Read-Host "  $Prompt [s/N]"
    return ($answer -match '^(s|sim|y|yes)$')
}

function New-RandomBase64Url {
    param([int]$Bytes)
    $buf = New-Object byte[] $Bytes
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($buf) } finally { $rng.Dispose() }
    return [Convert]::ToBase64String($buf).TrimEnd('=').Replace('+', '-').Replace('/', '_')
}

function New-FernetKey {
    # Chave Fernet = 32 bytes em base64url COM padding (44 caracteres).
    $buf = New-Object byte[] 32
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($buf) } finally { $rng.Dispose() }
    return [Convert]::ToBase64String($buf).Replace('+', '-').Replace('/', '_')
}

function Test-DockerDaemon {
    if (-not (Test-Cmd 'docker')) { return $false }
    $job = Start-Job -ScriptBlock { docker info --format '{{.ServerVersion}}' 2>$null }
    try {
        if (Wait-Job $job -Timeout 10) {
            $out = Receive-Job $job -ErrorAction SilentlyContinue
            return [bool]$out
        }
        return $false
    } finally {
        Stop-Job $job -ErrorAction SilentlyContinue
        Remove-Job $job -Force -ErrorAction SilentlyContinue
    }
}

function Invoke-Diagnose {
    Write-Info '== Diagnostico do host =='
    $flags = @{
        Docker = $false; Compose = $false; Daemon = $false; Wsl2 = $false
        Winget = $false; Git = $false; Node = $false; Python = $false
    }

    try {
        $os = Get-CimInstance Win32_OperatingSystem
        Write-Ok "Sistema: $($os.Caption) build $($os.BuildNumber) ($($os.OSArchitecture))"
        if ([int]$os.BuildNumber -lt 19041) {
            Write-Warn 'Build antigo: Docker Desktop/WSL2 pedem Windows 10 2004 (19041)+ ou Windows 11.'
        }
    } catch { Write-Warn "Nao consegui ler a versao do Windows: $($_.Exception.Message)" }

    try {
        $cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
        $cs = Get-CimInstance Win32_ComputerSystem
        $ramGb = [math]::Round($cs.TotalPhysicalMemory / 1GB, 1)
        Write-Ok "CPU: $($cpu.Name.Trim()) ($($cpu.NumberOfCores) nucleos / $($cpu.NumberOfLogicalProcessors) threads)"
        Write-Ok "RAM total: $ramGb GB"
        Write-Info '       Referencia farm: ~1 nucleo e 1,5-2 GB de RAM por aparelho Android ativo,'
        Write-Info '       mais a folga do host/painel. Valide com 1 aparelho antes de escalar.'
        if ($cpu.VirtualizationFirmwareEnabled) {
            Write-Ok 'Virtualizacao no firmware (BIOS/UEFI): habilitada'
        } elseif ($cs.HypervisorPresent) {
            Write-Ok 'Hypervisor presente (virtualizacao ativa, ex.: Hyper-V/WSL2 ja rodando)'
        } else {
            Write-Miss 'Virtualizacao nao detectada: habilite SVM/AMD-V ou VT-x na BIOS/UEFI.'
            Write-Info '       Sem isso, WSL2 e Docker Desktop nao sobem.'
        }
    } catch { Write-Warn "Nao consegui ler CPU/RAM: $($_.Exception.Message)" }

    try {
        $drive = Get-PSDrive -Name ([IO.Path]::GetPathRoot($InstallDir).TrimEnd(':\')) -ErrorAction Stop
        Write-Ok "Disco livre no destino: $([math]::Round($drive.Free / 1GB, 1)) GB"
    } catch { Write-Warn 'Nao consegui medir o disco livre do destino.' }

    if (Test-Cmd 'winget') {
        $flags.Winget = $true
        Write-Ok "winget: $(Get-CmdVersion 'winget')"
    } else {
        Write-Miss 'winget: ausente (instale "Instalador de Aplicativo" na Microsoft Store).'
    }

    if (Test-Cmd 'wsl') {
        $wslList = ''
        try { $wslList = (& wsl.exe --list --verbose 2>$null | Out-String) } catch { $wslList = '' }
        # wsl.exe emite UTF-16; remove NULs para o parse funcionar no PS 5.1.
        $wslList = $wslList -replace "`0", ''
        $hasWsl2Distro = $false
        foreach ($line in ($wslList -split "`r?`n")) {
            $tokens = $line.Trim() -split '\s+'
            if ($tokens.Count -ge 3 -and $tokens[-1] -eq '2') { $hasWsl2Distro = $true }
        }
        if ($hasWsl2Distro) {
            $flags.Wsl2 = $true
            Write-Ok 'WSL2: distro instalada na versao 2'
        } elseif ($wslList -match '\S') {
            Write-Warn 'WSL presente, mas nenhuma distro WSL2 confirmada (wsl --list --verbose).'
        } else {
            Write-Miss 'WSL2: nenhuma distro instalada.'
        }
    } else {
        Write-Miss 'WSL2: wsl.exe nao encontrado.'
    }
    if (-not $flags.Wsl2) {
        Write-Info '       Para instalar (PowerShell como Administrador, depois reiniciar):'
        Write-Info '         wsl --install -d Ubuntu'
        Write-Info '       Este instalador NAO eleva privilegio nem habilita recurso do Windows sozinho.'
    }

    if (Test-Cmd 'docker') {
        $flags.Docker = $true
        Write-Ok "Docker: $(Get-CmdVersion 'docker')"
        $composeVersion = Get-CmdVersion 'docker' @('compose', 'version', '--short')
        if ($composeVersion) {
            $flags.Compose = $true
            Write-Ok "Docker Compose v2: $composeVersion"
        } else {
            Write-Miss 'Docker Compose v2: plugin "docker compose" nao responde.'
        }
        if (Test-DockerDaemon) {
            $flags.Daemon = $true
            Write-Ok 'Daemon Docker: acessivel (Docker Desktop rodando)'
        } else {
            Write-Warn 'Daemon Docker: nao responde (abra o Docker Desktop e aguarde ficar verde).'
        }
    } else {
        Write-Miss 'Docker Desktop: nao instalado.'
    }

    $gitV = Get-CmdVersion 'git'
    if ($gitV) { $flags.Git = $true; Write-Ok "Git: $gitV" }
    else { Write-Warn 'Git: ausente (opcional p/ rodar; util p/ atualizar o codigo).' }

    $nodeV = Get-CmdVersion 'node'
    if ($nodeV) { $flags.Node = $true; Write-Ok "Node: $nodeV" }
    else { Write-Warn 'Node: ausente (opcional - o painel roda em container).' }

    $pyV = Get-CmdVersion 'python'
    if (-not $pyV) { $pyV = Get-CmdVersion 'py' }
    if ($pyV) { $flags.Python = $true; Write-Ok "Python: $pyV" }
    else { Write-Warn 'Python: ausente (opcional - a API roda em container; cuidado com o atalho da Microsoft Store).' }

    foreach ($port in 3000, 8000) {
        try {
            $listening = Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction Stop
            if ($listening) { Write-Warn "Porta $port ja em uso (outro servico ou DroidPulse ja rodando)." }
        } catch {
            Write-Ok "Porta $port livre"
        }
    }

    Write-Info ''
    Write-Info 'Veredito farm/redroid no Windows:'
    Write-Info '  - Painel + API + simulated/VMOS: suportado aqui via Docker Desktop.'
    Write-Info '  - Redroid nativo no Windows: NAO suportado e NAO prometido.'
    Write-Info '  - Farm local real: Ubuntu em dual boot (recomendado) ou WSL2 apenas se o'
    Write-Info '    kernel do WSL2 tiver binder (o padrao da Microsoft normalmente nao tem;'
    Write-Info '    confirme dentro do Ubuntu com installer/linux/install.sh --check).'
    Write-Info 'Painel local: http://localhost:3000  |  Portal do cliente: http://localhost:3000/cliente'
    Write-Info 'API/health:   http://127.0.0.1:8000/health  (so loopback, nada exposto na rede)'
    return $flags
}

function Install-Dependencies {
    param([hashtable]$Flags)
    $packages = @()
    if (-not $Flags.Docker) { $packages += @{ Id = 'Docker.DockerDesktop'; Name = 'Docker Desktop (pode pedir admin + reiniciar)' } }
    if (-not $Flags.Git)    { $packages += @{ Id = 'Git.Git';              Name = 'Git' } }
    if (-not $Flags.Node)   { $packages += @{ Id = 'OpenJS.NodeJS.LTS';    Name = 'Node.js LTS (opcional)' } }
    if (-not $Flags.Python) { $packages += @{ Id = 'Python.Python.3.12';   Name = 'Python 3.12 (opcional)' } }

    if ($packages.Count -eq 0) {
        Write-Ok 'Dependencias presentes; nada para instalar via winget.'
        return
    }
    if (-not $Flags.Winget) {
        Write-Warn 'Sem winget nao instalo nada automaticamente. Instale manualmente:'
        foreach ($pkg in $packages) { Write-Info "       - $($pkg.Name): https://learn.microsoft.com/windows/package-manager/ (id $($pkg.Id))" }
        return
    }
    foreach ($pkg in $packages) {
        if (Confirm-Action "Instalar $($pkg.Name) via winget (id $($pkg.Id))?") {
            Write-Info "  winget install --id $($pkg.Id) --exact ..."
            & winget install --id $pkg.Id --exact --source winget `
                --accept-package-agreements --accept-source-agreements
            if ($LASTEXITCODE -ne 0) {
                Write-Warn "winget retornou $LASTEXITCODE para $($pkg.Id). Veja a saida acima; pode exigir admin/reiniciar."
            }
        } else {
            Write-Warn "Pulado: $($pkg.Name). Manual: winget install --id $($pkg.Id) --exact"
        }
    }
    # Atualiza o PATH da sessao com o que os instaladores registraram.
    $machinePath = [Environment]::GetEnvironmentVariable('Path', 'Machine')
    $userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
    $env:Path = "$machinePath;$userPath"
}

function Copy-App {
    $resolvedSource = (Resolve-Path $SourceDir).Path
    if ($resolvedSource -eq $script:AppDir) {
        Write-Info 'Fonte ja e o diretorio do app; copia pulada.'
        return
    }
    if ($script:AppDir.StartsWith($resolvedSource + '\', [StringComparison]::OrdinalIgnoreCase)) {
        throw "Destino $($script:AppDir) fica dentro da fonte $resolvedSource; escolha -InstallDir fora do repositorio."
    }
    New-Item -ItemType Directory -Force -Path $script:AppDir | Out-Null
    Write-Info "Copiando app de $SourceDir para $($script:AppDir) ..."
    $robocopyArgs = @(
        $SourceDir, $script:AppDir, '/MIR', '/NFL', '/NDL', '/NJH', '/NJS', '/NP',
        '/XD', '.git', 'node_modules', '.next', '.venv', '__pycache__', '.pytest_cache', 'dist', 'payload',
        '/XF', '.env', '.env.local', '*.db'
    )
    & robocopy @robocopyArgs | Out-Null
    if ($LASTEXITCODE -ge 8) {
        throw "robocopy falhou (codigo $LASTEXITCODE). Confira permissoes/espaco em $InstallDir."
    }
}

function Write-EnvFile {
    $adminPassword = $null
    if ($PromptAdminPassword) {
        $secure = Read-Host "Senha do admin ($AdminEmail) - nao sera exibida" -AsSecureString
        $ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
        try { $adminPassword = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr) }
        finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr) }
        if (-not $adminPassword) { throw 'Senha vazia; abortando.' }
    } else {
        $adminPassword = New-RandomBase64Url 18
    }
    $stamp = Get-Date -Format 'yyyy-MM-dd HH:mm:ss zzz'
    $lines = @(
        "# DroidPulse - .env LOCAL gerado pelo instalador em $stamp.",
        '# Segredos aleatorios desta maquina. NUNCA commite, nunca compartilhe.',
        '# Para entrar no painel, leia DROIDPULSE_ADMIN_PASSWORD neste arquivo.',
        'PANEL_DOMAIN=localhost',
        'API_DOMAIN=localhost',
        'NEXT_PUBLIC_API_URL=http://localhost:8000',
        'NEXT_PUBLIC_WS_URL=ws://localhost:8000',
        'DROIDPULSE_CORS_ORIGINS=http://localhost:3000',
        '',
        "DROIDPULSE_ADMIN_EMAIL=$AdminEmail",
        "DROIDPULSE_ADMIN_PASSWORD=$adminPassword",
        "DROIDPULSE_ADMIN_TOKEN=$(New-RandomBase64Url 36)",
        "DROIDPULSE_SECRET_KEY=$(New-FernetKey)",
        '',
        'POSTGRES_DB=droidpulse',
        'POSTGRES_USER=droidpulse',
        "POSTGRES_PASSWORD=$(New-RandomBase64Url 24)",
        'BACKUP_INTERVAL_SECONDS=86400',
        'BACKUP_RETENTION_DAYS=14',
        '',
        '# simulated = sem custo/sem Android real (padrao seguro).',
        '# vmos = Android alugado (preencha as chaves). redroid = farm Linux (ver README).',
        'DROIDPULSE_PROVIDER=simulated',
        'VMOS_BASE_URL=https://api.vmoscloud.com',
        'VMOS_ACCESS_KEY=',
        'VMOS_SECRET_KEY=',
        'REDROID_ADB_HOST=',
        'DROIDPULSE_WORKER_POLL_SECONDS=2'
    )
    # UTF-8 sem BOM: o Docker Compose le o .env sem tropecar.
    [IO.File]::WriteAllLines($script:EnvFile, $lines, (New-Object Text.UTF8Encoding($false)))
    try {
        & icacls $script:EnvFile /inheritance:r /grant:r "$($env:USERNAME):F" | Out-Null
    } catch {
        Write-Warn 'Nao consegui restringir a ACL do .env; confira as permissoes manualmente.'
    }
}

function New-Shortcuts {
    $control = Join-Path $InstallDir 'DroidPulse-Control.ps1'
    $uninstall = Join-Path $InstallDir 'Uninstall-DroidPulse.ps1'
    $desktop = [Environment]::GetFolderPath('Desktop')
    $startMenu = Join-Path ([Environment]::GetFolderPath('Programs')) 'DroidPulse'
    New-Item -ItemType Directory -Force -Path $startMenu | Out-Null

    $shell = New-Object -ComObject WScript.Shell
    $defs = @(
        @{ Name = 'DroidPulse - Iniciar';      Script = $control;   Args = "-Action Start -InstallDir `"$InstallDir`"" },
        @{ Name = 'DroidPulse - Parar';        Script = $control;   Args = "-Action Stop -InstallDir `"$InstallDir`"" },
        @{ Name = 'DroidPulse - Status';       Script = $control;   Args = "-Action Status -InstallDir `"$InstallDir`"" },
        @{ Name = 'DroidPulse - Abrir Painel'; Script = $control;   Args = "-Action Open -InstallDir `"$InstallDir`"" },
        @{ Name = 'DroidPulse - Desinstalar';  Script = $uninstall; Args = "-InstallDir `"$InstallDir`"" }
    )
    foreach ($def in $defs) {
        foreach ($folder in @($desktop, $startMenu)) {
            $lnk = $shell.CreateShortcut((Join-Path $folder "$($def.Name).lnk"))
            $lnk.TargetPath = 'powershell.exe'
            $lnk.Arguments = "-NoProfile -ExecutionPolicy Bypass -File `"$($def.Script)`" $($def.Args)"
            $lnk.WorkingDirectory = $InstallDir
            $lnk.Description = $def.Name
            $lnk.Save()
        }
    }
    Write-Ok 'Atalhos criados na Area de Trabalho e no Menu Iniciar (pasta DroidPulse).'
}

function Start-Stack {
    param([hashtable]$Flags)
    if ($NoStart) { Write-Info 'Subida pulada (-NoStart). Depois: atalho "DroidPulse - Iniciar".'; return }
    if (-not (Test-Cmd 'docker')) {
        Write-Warn 'Docker ausente; stack nao subida. Instale o Docker Desktop e use o atalho Iniciar.'
        return
    }
    if (-not (Test-DockerDaemon)) {
        $dockerDesktop = Join-Path $env:ProgramFiles 'Docker\Docker\Docker Desktop.exe'
        if (Test-Path $dockerDesktop) {
            Write-Info 'Abrindo o Docker Desktop e aguardando o daemon (ate 2 min)...'
            Start-Process $dockerDesktop | Out-Null
            $deadline = (Get-Date).AddSeconds(120)
            while ((Get-Date) -lt $deadline -and -not (Test-DockerDaemon)) {
                Start-Sleep -Seconds 5
            }
        }
    }
    if (-not (Test-DockerDaemon)) {
        Write-Warn 'Daemon Docker ainda nao responde; stack nao subida.'
        Write-Info '       Abra o Docker Desktop, aguarde ficar pronto e use o atalho "DroidPulse - Iniciar".'
        return
    }
    Write-Info 'Subindo containers (primeira vez baixa imagens e compila: pode demorar)...'
    Push-Location $script:AppDir
    try {
        & docker compose up -d --build
        if ($LASTEXITCODE -ne 0) { throw "docker compose up falhou (codigo $LASTEXITCODE)." }
    } finally { Pop-Location }

    $healthy = $false
    foreach ($i in 1..60) {
        try {
            $resp = Invoke-RestMethod -Uri 'http://127.0.0.1:8000/health' -TimeoutSec 2
            if ($resp) { $healthy = $true; break }
        } catch { Start-Sleep -Seconds 2 }
    }
    if ($healthy) { Write-Ok 'API saudavel: http://127.0.0.1:8000/health' }
    else { Write-Warn 'API ainda nao respondeu; veja o atalho Status ou: docker compose logs' }
    if ($OpenPanel) { Start-Process 'http://localhost:3000' }
}

# ---------------------------------------------------------------------- main
Write-Info 'DroidPulse - instalador Windows'
Write-Info "Fonte:   $SourceDir"
Write-Info "Destino: $InstallDir"
Write-Info ''

if (-not (Test-Path (Join-Path $SourceDir 'docker-compose.yml'))) {
    throw "$SourceDir\docker-compose.yml nao encontrado. Rode a partir do repo ou use -SourceDir."
}

$flags = Invoke-Diagnose
Write-Info ''

if ($Check) {
    Write-Info 'Modo -Check: nada foi instalado, baixado ou alterado (sem rede, sem admin).'
    return
}

if ($DryRun) {
    Write-Info '== Plano (-DryRun, nada sera escrito) =='
    Write-Info '  1. Dependencias faltantes seriam oferecidas via winget, uma a uma, com confirmacao.'
    Write-Info "  2. Copiaria o app de $SourceDir para $($script:AppDir) (sem .git/node_modules/.next/.venv/.env)."
    if (Test-Path $script:EnvFile) {
        Write-Info "  3. .env existente seria PRESERVADO: $($script:EnvFile)"
    } else {
        Write-Info "  3. Geraria $($script:EnvFile) com segredos aleatorios (ACL so do seu usuario, sem exibir)."
    }
    Write-Info '  4. Criaria atalhos Iniciar/Parar/Status/Abrir Painel/Desinstalar.'
    Write-Info '  5. Subiria a stack com "docker compose up -d --build" (provedor simulated).'
    Write-Info 'Modo -DryRun: nada foi instalado, baixado ou alterado.'
    return
}

Install-Dependencies -Flags $flags

New-Item -ItemType Directory -Force -Path $InstallDir | Out-Null
$marker = Join-Path $InstallDir '.droidpulse-install'
@('droidpulse-install', 'version=8.0.0', "installed_at=$(Get-Date -Format 'yyyy-MM-ddTHH:mm:sszzz')") |
    Set-Content -Path $marker -Encoding ASCII

# Scripts de controle/desinstalacao ao lado do app (atalhos apontam para ca).
foreach ($scriptName in 'DroidPulse-Control.ps1', 'Uninstall-DroidPulse.ps1', 'Install-DroidPulse.ps1') {
    $src = Join-Path $PSScriptRoot $scriptName
    $dst = Join-Path $InstallDir $scriptName
    if ((Test-Path $src) -and ($src -ne $dst)) {
        Copy-Item $src $dst -Force
    }
}

# Preserva .env existente mesmo com robocopy /MIR (backup defensivo).
$envBackup = $null
if (Test-Path $script:EnvFile) {
    $envBackup = [IO.Path]::GetTempFileName()
    Copy-Item $script:EnvFile $envBackup -Force
}
Copy-App
if ($envBackup) {
    New-Item -ItemType Directory -Force -Path $script:AppDir | Out-Null
    Copy-Item $envBackup $script:EnvFile -Force
    Remove-Item $envBackup -Force -ErrorAction SilentlyContinue
    Write-Ok '.env existente preservado (segredos e provedor mantidos).'
} else {
    Write-EnvFile
    Write-Ok '.env local gerado com segredos aleatorios (valores nao exibidos).'
}

if (-not $SkipShortcuts) { New-Shortcuts }
Start-Stack -Flags $flags

Write-Info ''
Write-Info '== DroidPulse instalado =='
Write-Info 'Painel:         http://localhost:3000'
Write-Info 'Portal cliente: http://localhost:3000/cliente'
Write-Info "Admin:          $AdminEmail  (senha: leia DROIDPULSE_ADMIN_PASSWORD em $($script:EnvFile))"
Write-Info 'Provedor:       simulated (sem Android real, sem custo) - troque no .env quando for vender'
Write-Info 'Atalhos:        Area de Trabalho / Menu Iniciar > DroidPulse'
Write-Info 'Desinstalar:    atalho "DroidPulse - Desinstalar" (preserva dados por padrao)'
Write-Warn 'Farm local (redroid) NAO roda nativo no Windows: use Ubuntu dual boot ou VMOS. Ver installer\README.md.'
