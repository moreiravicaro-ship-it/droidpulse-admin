# DroidPulse — instaladores (Windows e Linux)

Instaladores locais do DroidPulse: painel + portal do cliente (`/cliente`) +
API + worker + PostgreSQL via Docker Compose, **só em `127.0.0.1:3000/8000`**
(nada exposto na rede), com o provedor **`simulated`** por padrão (sem
Android real, sem custo). Você troca para `vmos` ou `redroid` no `.env`
quando for operar de verdade — veja `../FARM.md`.

> **A verdade sobre a farm local (redroid):**
> - **Windows:** redroid **não roda nativo** e nenhum instalador daqui promete
>   isso. No Windows o suportado é painel local + `simulated`/`vmos`.
> - **WSL2:** só serve para farm se o kernel do WSL2 tiver **binder** — o
>   kernel padrão da Microsoft normalmente **não tem**. Confirme com
>   `installer/linux/install.sh --check` dentro do Ubuntu do WSL2 antes de
>   contar com isso.
> - **Ubuntu em dual boot (recomendado para farm própria):** kernel completo,
>   binder/ashmem ou memfd, Docker privileged e GPU do host acessível.
>
> Referência de dimensionamento (ex.: Ryzen 5 2600X 6c/12t, RX 6600, 32 GB,
> internet 1 Gb): o painel é leve. Para aparelhos Android, planeje
> **~1 núcleo e 1,5–2 GB de RAM por aparelho ativo**, mais a folga do host e
> do painel, e **valide com 1 aparelho** (TikTok/vídeo) antes de escalar.
> Com renderização por software (`guest`), vídeo consome muita CPU; não
> conte com a GPU do host dentro do redroid sem testar (Mesa/host nem sempre
> funciona). Não prometa quantidade de aparelhos a cliente sem esse teste.

## O que tem aqui

| Arquivo | Para quê |
|---|---|
| `windows/Install-DroidPulse.ps1` | Instalador Windows (diagnóstico, winget com confirmação, `.env`, atalhos) |
| `windows/Install-DroidPulse.bat` | Atalho de dois cliques para o instalador acima |
| `windows/DroidPulse-Control.ps1` | Iniciar/Parar/Status/Abrir Painel/Logs (usado pelos atalhos) |
| `windows/Uninstall-DroidPulse.ps1` | Desinstalador seguro (preserva dados por padrão) |
| `windows/DroidPulse.iss` | Fonte do instalador `.exe` (Inno Setup 6) |
| `linux/install.sh` | Instalador Ubuntu/Debian idempotente (diagnóstico, apt com confirmação, systemd de usuário) |
| `linux/droidpulse.sh` | Comando `droidpulse start/stop/status/logs/open/doctor` |
| `linux/uninstall.sh` | Desinstalador seguro (preserva dados por padrão) |
| `linux/docker-compose.redroid.local.yml` | Override com **1 aparelho redroid**, ADB só na rede interna |
| `build.ps1` / `build.sh` | Build do `.exe` (Windows) e do pacote-fonte + checksums |
| `MANIFEST.sha256` | Checksums SHA-256 das fontes deste instalador |

Segredos: nenhum valor real vai no pacote. O `.env` é **gerado na sua
máquina**, com senhas/token/chave aleatórios, **nunca exibidos** pelo
instalador. Para entrar no painel, abra o `.env` local e leia
`DROIDPULSE_ADMIN_PASSWORD` (e-mail padrão `admin@localhost`). Nunca commite
nem compartilhe esse arquivo.

---

## Windows 11 (painel local)

Pré-requisitos: Windows 10 2004+ ou 11, virtualização (SVM/VT-x) ligada na
BIOS/UEFI. Docker Desktop usa o backend WSL2.

### 1. Diagnóstico (não instala nada, sem rede, sem admin)

```powershell
powershell -ExecutionPolicy Bypass -File installer\windows\Install-DroidPulse.ps1 -Check
powershell -ExecutionPolicy Bypass -File installer\windows\Install-DroidPulse.ps1 -DryRun
```

`-Check` mostra Windows/virtualização/WSL2/Docker/Git/Node/Python/portas e o
veredito sobre redroid. `-DryRun` mostra também o plano de instalação.
Nenhum dos dois escreve arquivo, baixa nada ou pede admin.

### 2. Instalar

```powershell
powershell -ExecutionPolicy Bypass -File installer\windows\Install-DroidPulse.ps1
```

Ou dois cliques em `installer\windows\Install-DroidPulse.bat`.

O que acontece, nesta ordem:

1. Diagnóstico igual ao `-Check`.
2. Para cada dependência que falta (Docker Desktop, Git, Node LTS, Python
   3.12), pergunta antes de rodar `winget install --id ... --exact`.
   **Nada é instalado sem a sua confirmação** (`-Yes` confirma tudo de uma
   vez, se você preferir). Docker Desktop pode pedir admin e reiniciar.
3. Se o WSL2 não estiver pronto, ele **não** eleva privilégio sozinho:
   mostra o comando para você rodar num PowerShell como Administrador
   (`wsl --install -d Ubuntu`) e reiniciar.
4. Copia o app para `%LOCALAPPDATA%\DroidPulse\app` (sem `.git`,
   `node_modules`, `.next`, `.venv` nem `.env` antigo).
5. Gera `%LOCALAPPDATA%\DroidPulse\app\.env` com segredos aleatórios e ACL
   só do seu usuário. Se já existir `.env`, ele é **preservado** (reinstalar
   não troca suas senhas nem o provedor).
6. Cria atalhos na Área de Trabalho e no Menu Iniciar (pasta *DroidPulse*):
   **Iniciar, Parar, Status, Abrir Painel, Desinstalar**.
7. Sobe a stack (`docker compose up -d --build`; na primeira vez baixa
   imagens e compila, pode demorar) e espera o health da API.

Opções úteis: `-InstallDir D:\DroidPulse`, `-AdminEmail voce@exemplo.com`,
`-PromptAdminPassword` (você digita a senha do admin em vez de gerar),
`-NoStart`, `-OpenPanel`, `-SkipShortcuts`.

### 3. Usar

- Painel: <http://localhost:3000> · Portal do cliente:
  <http://localhost:3000/cliente> · Health: <http://127.0.0.1:8000/health>
- Login do admin: e-mail escolhido + senha em
  `%LOCALAPPDATA%\DroidPulse\app\.env` (`DROIDPULSE_ADMIN_PASSWORD`).
- Dia a dia pelos atalhos, ou:
  `powershell -ExecutionPolicy Bypass -File "$env:LOCALAPPDATA\DroidPulse\DroidPulse-Control.ps1" -Action Status`
  (ações: `Start`, `Stop`, `Restart`, `Status`, `Open`, `Logs`).

### 4. Desinstalar (Windows)

Atalho **DroidPulse - Desinstalar**, ou:

```powershell
powershell -ExecutionPolicy Bypass -File "$env:LOCALAPPDATA\DroidPulse\Uninstall-DroidPulse.ps1" -DryRun
powershell -ExecutionPolicy Bypass -File "$env:LOCALAPPDATA\DroidPulse\Uninstall-DroidPulse.ps1"
```

Por padrão: para os containers **sem apagar volumes**, remove atalhos e os
arquivos do app e guarda backup do `.env` em
`%LOCALAPPDATA%\DroidPulse\dados-preservados\env.backup`. Só apaga dados de
verdade (volumes + diretório inteiro) com `-RemoveData` e confirmação
digitando `APAGAR`. O desinstalador se recusa a apagar diretório sem o
marcador `.droidpulse-install` criado pelo instalador.

### 5. Gerar o `.exe` (Inno Setup)

O `.exe` é compilado **no Windows** (Inno Setup é ferramenta Windows; não
existe binário pré-compilado neste repositório). Na raiz do repo:

```powershell
winget install --id JRSoftware.InnoSetup --exact
powershell -ExecutionPolicy Bypass -File installer\build.ps1
```

Isso prepara `installer\payload\app` (cópia limpa, sem `.env`), compila
`installer\windows\DroidPulse.iss` e gera
`installer\dist\DroidPulse-Setup-8.0.0.exe` +
`installer\dist\SHA256SUMS.txt` + pacote-fonte `.zip`. Sem o Inno Setup, o
`build.ps1` avisa e mostra o comando — ele não finge binário.
`-PackageOnly` gera só o `.zip` das fontes.

O instalador `.exe` instala por usuário (sem admin) em
`%LOCALAPPDATA%\DroidPulse`, cria os atalhos e, ao final, oferece rodar a
configuração (`Install-DroidPulse.ps1`), que faz diagnóstico, winget com
confirmação, `.env` local e subida da stack. Desinstalar pelo Windows para
os containers e preserva `.env`/volumes; apagar dados continua sendo o
`-RemoveData` manual.

---

## Linux Ubuntu/Debian (painel + farm local opcional)

### 1. Diagnóstico (não instala nada, sem rede, sem sudo)

```bash
installer/linux/install.sh --check
installer/linux/install.sh --dry-run
```

Mostra distro/kernel, CPU/RAM/disco, **KVM, binder, ashmem/memfd, GPU**
(`/dev/dri`), Docker/Compose/ADB, systemd de usuário, portas e o veredito
do redroid neste kernel. `--dry-run` mostra o plano sem escrever nada.

### 2. Instalar

```bash
installer/linux/install.sh
```

1. Diagnóstico igual ao `--check`.
2. Se faltar Docker/Compose/ADB, pergunta antes de
   `sudo apt-get install docker.io docker-compose-v2 adb`, habilita o
   serviço Docker e pergunta antes de adicionar você ao grupo `docker`
   (exige logout/login para valer). Com `--yes`, confirma tudo de uma vez.
   O instalador **não** carrega módulo de kernel nem adiciona repositório
   externo sozinho.
3. Copia o app para `~/.local/share/droidpulse/app` (idempotente: rodar de
   novo atualiza o código e **preserva o `.env`**).
4. Gera `~/.local/share/droidpulse/app/.env` com segredos aleatórios,
   `chmod 600`, valores não exibidos.
5. Cria serviço **systemd de usuário** (sem root)
   `~/.config/systemd/user/droidpulse.service`, o comando
   `~/.local/bin/droidpulse` e atalho de desktop. Habilitar o serviço
   (subir no login) só com confirmação ou `--enable-service`; para subir
   mesmo sem login gráfico: `loginctl enable-linger $USER`.
6. Sobe a stack e espera o health da API.

Opções úteis: `--install-dir DIR`, `--source-dir DIR`,
`--admin-email voce@exemplo.com`, `--prompt-admin-password`, `--no-start`.

### 3. Usar

```bash
droidpulse start      # sobe painel/API/worker/Postgres
droidpulse status     # containers + health + provedor
droidpulse logs       # logs (Ctrl+C só sai dos logs)
droidpulse open       # abre http://localhost:3000
droidpulse stop       # para (volumes/dados preservados)
droidpulse doctor     # diagnóstico rápido (binder/KVM/GPU/Docker)
systemctl --user start|stop|status droidpulse   # se habilitou o serviço
```

Painel <http://localhost:3000>, portal <http://localhost:3000/cliente>,
login do admin com a senha de `DROIDPULSE_ADMIN_PASSWORD` em
`~/.local/share/droidpulse/app/.env`.

### 4. Farm local: 1 aparelho redroid (opt-in)

Só depois do `--check` confirmar **binder** no kernel. Se faltar, no Ubuntu:

```bash
sudo apt install linux-modules-extra-$(uname -r)
sudo modprobe binder_linux devices="binder,hwbinder,vndbinder"
sudo modprobe ashmem_linux   # se a imagem pedir; imagens novas usam memfd
```

Subir 1 aparelho junto com a stack:

```bash
droidpulse start --redroid
```

Isso usa `linux/docker-compose.redroid.local.yml` como override: container
`privileged`, volume próprio e **nenhuma porta publicada** — o ADB (5555)
só existe na rede interna do Compose e o worker alcança o aparelho como
`redroid-1:5555`. **Nunca** adicione `ports: ["5555:5555"]`: quem acessa
ADB controla o Android e pode comprometer o host.

Para o DroidPulse usar o aparelho: no `.env`,
`DROIDPULSE_PROVIDER=redroid`, `droidpulse restart`, e vincule o aparelho
do cliente com `provider=redroid`, `external_device_id=redroid-1:5555`
(fluxo completo em `../FARM.md`). Comece com 1, valide TikTok/proxy/login,
só depois replique o serviço no override para mais aparelhos.

### 5. Desinstalar (Linux)

```bash
installer/linux/uninstall.sh --dry-run
installer/linux/uninstall.sh
```

Por padrão: para os containers **sem apagar volumes**, remove serviço
systemd de usuário, comando, atalho e arquivos do app, e preserva backup do
`.env` em `~/.local/share/droidpulse/dados-preservados/env.backup`. Apagar
tudo (volumes + diretório) só com `--purge-data` e confirmação digitando
`APAGAR`. Sem o marcador `.droidpulse-install`, ele se recusa a apagar.

---

## Build e checksums a partir do Linux

```bash
installer/build.sh           # valida sintaxe, gera MANIFEST.sha256 e o pacote-fonte
installer/build.sh --check   # valida sintaxe e confere o MANIFEST.sha256
sha256sum -c installer/MANIFEST.sha256   # (rode dentro de installer/)
```

Gera `installer/dist/droidpulse-installer-8.0.0.tar.gz` +
`installer/dist/SHA256SUMS.txt`. O `.exe` do Windows **não** é compilável
no Linux: o `build.sh` imprime o comando exato para compilar no Windows
(seção Windows, passo 5). `dist/` e `payload/` são artefatos locais,
ignorados pelo Git.

## Segurança (resumo)

- Painel/API só em loopback (`127.0.0.1`); para expor, use o deploy com
  HTTPS de `../DEPLOY.md`, não abra porta na mão.
- `.env` local com segredos aleatórios, permissão restrita, fora do Git e
  fora de qualquer pacote. Backup de desinstalação idem — guarde ou apague.
- ADB/redroid nunca público; container `privileged` é superfície de risco:
  separe o host da farm do painel/banco quando a operação crescer.
- winget/apt/sudo/grupo `docker`/systemd só com confirmação explícita
  (ou `-Yes`/`--yes` que você mesmo passou).
- Provedor padrão `simulated`: nenhuma tarefa toca Android real nem gera
  custo até você trocar o provedor e provisionar aparelhos.

## Problemas comuns

- **Docker Desktop aberto mas daemon não responde (Windows):** aguarde o
  ícone ficar estável, confira WSL2 (`wsl --list --verbose`) e virtualização
  na BIOS; depois atalho **Iniciar**.
- **`docker: permission denied` (Linux):** você entrou no grupo `docker`
  mas não relogou. Faça logout/login ou `newgrp docker`.
- **Porta 3000/8000 em uso:** outro serviço ou uma instalação anterior
  rodando; `droidpulse status` / atalho **Status** mostram o estado.
- **Redroid morre no boot (Linux):** quase sempre binder/ashmem do kernel.
  Rode `installer/linux/install.sh --check` e `droidpulse logs redroid-1`.
- **Esqueci a senha do admin:** ela está no `.env` local
  (`DROIDPULSE_ADMIN_PASSWORD`). Trocá-la = editar o `.env` e reiniciar.
- **Reinstalar sem perder nada:** rode o instalador de novo; código atualiza,
  `.env` e volumes ficam. Backup do `.env` da desinstalação pode ser
  copiado de volta para `app/.env` após instalar.
