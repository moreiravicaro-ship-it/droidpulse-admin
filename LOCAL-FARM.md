# Servidor local da farm — PC do operador (Ubuntu)

Arquitetura: **Lovable** = vitrine pública · **nuvem** (`app/admin/api`) =
portal, admin, banco e fila · **este PC** = agente local + Androids redroid.
O agente conecta **de dentro para fora** (HTTPS para a API). Nenhuma porta do
PC, do Docker ou do ADB é aberta para a internet; se o PC desligar, site e
dados continuam no ar e só os aparelhos ficam indisponíveis.

```text
Cliente ──HTTPS──> app.droidpulse.com.br ──> api.droidpulse.com.br (nuvem)
                                                    ^  |
                                     heartbeat/tarefas (HTTPS, saída)
                                                    |  v
PC Ubuntu: agente ──ADB rede interna──> redroid-1..4 (Androids)
```

## Hardware e capacidade realista

PC informado: **Ryzen 5 2600X (6c/12t), RX 6600, 32 GB RAM, HD 2 TB,
NVMe 480 GB, Windows 11, internet de 1 Gb**.

- Estimativa: **3–4 Androids rodando TikTok ao mesmo tempo** com fluidez e
  **até 5 em tarefas leves** ou alternando horários. RAM/disco sobram; o
  gargalo é CPU (Android + vídeo + tradução ARM). A RX 6600 não acelera o
  redroid por padrão (renderização `guest`/software).
- Comece com **4 slots** (`local-farm/docker-compose.yml`) e no máximo 4
  tarefas simultâneas. Starter (2 aparelhos) é tranquilo; Pro (5) exige
  limites/alternância; **Agency (15) não roda neste PC** — só com servidor
  dedicado ou provedor na nuvem.
- Use **cabo de rede**, nunca Wi-Fi, e um nobreak simples se possível.
- TikTok em ambiente virtual pode travar ou detectar emulação (GPU, sensores,
  Play Integrity). Teste com **conta descartável**, nunca a principal, antes
  de vender.

## Windows 11 + Ubuntu: dual boot ou SSD separado

Redroid precisa de kernel Linux com binder/ashmem (ou memfd) e container
privileged. **Não rode a farm dentro do Windows/WSL2 para cliente pagante.**

Opção recomendada — **SSD separado para o Ubuntu** (não mexe no Windows):

1. Instale um SSD dedicado (240 GB+ já resolve; NVMe se houver slot).
2. Baixe Ubuntu 24.04 LTS, grave pendrive com Rufus/balenaEtcher.
3. Desative Inicialização Rápida do Windows; na BIOS/UEFI, boot pelo pendrive.
4. Instale o Ubuntu **somente no SSD novo** (confira o disco duas vezes;
   não formate o NVMe do Windows). Partição raiz ext4 + swap pequeno.
5. Atualize (`sudo apt update && sudo apt upgrade`), instale driver de rede e
   deixe o Ubuntu como boot padrão se a farm for ficar ligada.
6. Ative login automático só se o PC ficar em local seguro e com disco
   cifrado (LUKS) — o token do agente e os dados dos Androids moram aqui.

Dual boot no mesmo disco também funciona, mas SSD separado evita o Windows
Update/GRUB quebrarem a farm. Deixe o PC ligado no Ubuntu enquanto houver
cliente ativo; suspender/hibernar derruba os aparelhos.

### Binder no Ubuntu

```bash
sudo apt install -y linux-modules-extra-$(uname -r)
sudo modprobe binder_linux devices="binder,hwbinder,vndbinder" || true
ls /dev/binder* 2>/dev/null; grep binder /proc/filesystems
```

Se o kernel não expuser binder, o redroid não sobe — `./install.sh --check`
diagnostica. Não desative Secure Boot nem compile kernel sem entender o risco;
prefira kernel Ubuntu padrão que já traga o módulo.

## Instalação e pareamento

Pré-requisitos: Ubuntu instalado, Docker (o script oferece instalar),
API na nuvem no ar em HTTPS e acesso ao admin.

```bash
cd local-farm
./install.sh --check     # só diagnostica: CPU/RAM/KVM/binder/Docker
./install.sh             # prepara .env e valida o Compose
```

No **admin na nuvem**, crie o nó da farm (capacidade 4, simultâneas 4) e gere
o código de pareamento de uso único (vale ~15 minutos):

```bash
./pair.sh dp-pair-...    # troca o código por token do nó (arquivo 0600)
./start.sh               # sobe agente + redroid-1..4, sem publicar portas
./status.sh              # containers, slots e confirmação de zero portas
./logs.sh agent          # logs sanitizados (sem token/URL de APK)
```

Depois, no admin, atribua cada aparelho do cliente a este nó e a um slot
(1–4). O aparelho passa a `provider=local`; tarefas dele só são entregues a
este agente. Aparelho sem atribuição não é executado localmente.

## Segurança do nó local

- **Outbound-only:** agente → API por HTTPS com verificação de certificado;
  API nunca conecta no PC. Sem port-forward no roteador, sem túnel de entrada,
  sem expor ADB 5555. `./status.sh` deve mostrar **nenhuma porta publicada**.
- **Token do nó:** nasce no pareamento, é mostrado uma vez, fica em arquivo
  `0600` no volume `agent-data`, expira (padrão 90 dias) e pode ser
  **revogado/rotacionado no admin** a qualquer momento. Revogou = agente para
  de receber tarefas na hora. Nunca cole o token em chat/Git/print.
- **Escopo:** o nó só reivindica tarefas de aparelhos atribuídos a ele, com
  licença ativa; resultado só é aceito do nó que reivindicou, dentro do lease.
  Lease vencida (PC desligou) devolve a tarefa para a fila.
- **Allowlist de tarefas:** instalar/abrir app, tocar, rolar, esperar, rotina
  TikTok, ligar/parar rotina. **Nenhum shell/comando arbitrário** da nuvem; o
  alvo ADB é derivado do slot (`redroid-<slot>:5555`), nunca de texto livre.
- **APK:** só URL HTTPS pública, sem rede interna, com teto de tamanho e
  checagem de assinatura ZIP. Defina `DROIDPULSE_APK_HOST_ALLOWLIST` no `.env`.
- **Isolamento:** cada Android tem volume próprio; agente roda sem privilégio
  (`cap_drop: ALL`). Redroid exige `privileged: true` — por isso o host deve
  ser dedicado à farm, sem dados pessoais nem outros serviços expostos.
- **Logs sanitizados:** sem token, código de pareamento ou URL de APK.
- **Atualizações:** Ubuntu e Docker atualizados; reinicie em janela combinada
  e confirme `./status.sh` + heartbeat no admin depois.

## Operação diária

- `./status.sh` — saúde local; no admin, confira nó **online** e slots.
- PC desligado/sem internet: tarefas locais ficam na fila até o lease expirar
  e o agente voltar; nada é executado “no escuro”.
- Trocar de PC ou suspeitar de vazamento: **revogue o nó no admin**, gere novo
  pareamento e rode `./pair.sh` de novo. Rotação de token também invalida o
  anterior imediatamente.
- Backup: os volumes `redroid-*-data` guardam os Androids (contas logadas).
  Snapshot só com a stack parada e mídia cifrada; nunca copie para nuvem
  pública sem criptografia.
- Capacidade: se CPU passar de ~85% sustentado ou o TikTok engasgar, reduza
  simultâneas para 3 antes de vender mais aparelhos neste PC.

## Limitações honestas

- Sem teste real ainda: TikTok, proxy brasileiro por aparelho, login
  persistente e tela remota (scrcpy/WebRTC) precisam ser validados em
  **1 aparelho** antes de cobrar.
- Proxy por aparelho ainda é metadado no sistema; aplicar proxy dentro de
  cada Android é etapa separada e deve ser testada sem vazar o IP de casa.
- Queda de energia/internet em casa = farm fora do ar. Para SLA de verdade,
  migre os aparelhos para servidor dedicado/provedor mantendo a mesma API.
