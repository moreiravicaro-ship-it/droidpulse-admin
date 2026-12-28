# DroidPulse Farm — como operar

O DroidPulse já está preparado para vender e controlar uma farm de celulares
Android na nuvem. Ele **não contrata nada sozinho** e, por padrão, roda em
`simulated`: tarefas são registradas e concluídas como simulação, sem custo e
sem tocar em Android real.

## Arquitetura

```text
Cliente (portal /cliente)
        |
Painel Next.js + API FastAPI ---- PostgreSQL (clientes/licenças/tarefas)
        |                                  |
        +------------- Worker -------------+
                         |
          +--------------+----------------+
          |              |                |
     simulated        VMOS Cloud      redroid/ADB
     (sem custo)   (Android alugado)  (self-hosted)
```

- **Admin** cria a licença para o e-mail do cliente.
- **Cliente** cria conta com o mesmo e-mail, ativa a chave `drp_...` e só vê
  os aparelhos/tarefas da própria licença.
- **Worker** consome a fila persistida `tasks` e chama o provedor do aparelho.
- Tarefas: instalar app, abrir app/TikTok, rolar, tocar, esperar, rotina
  TikTok (abrir + rolagens), iniciar e parar aparelho.
- Planos atuais: Starter 2 aparelhos/R$ 129, Pro 5/R$ 299, Agency 15/R$ 799.

## Dá para montar algo como VMOS/Contabo?

Sim, em duas camadas diferentes:

1. **Como a Contabo/VPS**: o DroidPulse é o cérebro — painel, portal, API,
   banco, licenças, fila e worker. Isso roda bem em VPS barato.
2. **Como a VMOS**: os Androids são o motor. Você pode alugar da VMOS ou
   hospedar Androids com redroid em servidor dedicado/VDS forte.

Um VPS barato comum **não** deve ser vendido como farm: ele pode até abrir
1 Android de teste em alguns casos, mas normalmente falta CPU/RAM sustentada,
GPU, kernel com binder/ashmem, permissão para container privileged e margem
para vários aparelhos com vídeo/TikTok. O desenho seguro é:

- VPS barato = painel/API/Postgres/worker.
- VMOS = Androids alugados por aparelho.
- redroid = Androids próprios em dedicado/VDS adequado.

## Modo 1 — simulated (agora, sem cliente)

```env
DROIDPULSE_PROVIDER=simulated
```

Use para demonstrar, testar cadastro/ativação/fila e treinar o cliente.
Toda resposta e tela marcam **simulação**. Não prometa execução real neste modo.

## Modo 2 — VMOS Cloud (recomendado para começar a vender)

Quando houver cliente pagante:

1. Contrate **1 aparelho** VMOS primeiro, não a frota inteira.
2. No console VMOS, abra Developer → API e copie AK/SK para o `.env` do
   servidor (nunca para o GitHub/chat):

   ```env
   DROIDPULSE_PROVIDER=vmos
   VMOS_BASE_URL=https://api.vmoscloud.com
   VMOS_ACCESS_KEY=...
   VMOS_SECRET_KEY=...
   ```

   Se a whitelist de IP da API estiver ativa, libere o IP de saída do VPS.
3. Pegue o `padCode` do aparelho e vincule ao dispositivo do cliente:

   ```bash
   curl -X PATCH https://api.seudominio.com.br/admin/devices/ID/assign \
     -H 'Content-Type: application/json' \
     -H 'X-Admin-Token: SEU_TOKEN_ADMIN' \
     -d '{
       "provider": "vmos",
       "external_device_id": "PADCODE_DA_VMOS",
       "provider_status": "provisioned",
       "proxy_protocol": "socks5",
       "proxy_host": "proxy.exemplo.com",
       "proxy_port": 1080,
       "proxy_username": "usuario",
       "proxy_password": "senha-do-proxy",
       "proxy_status": "configured"
     }'
   ```

   A senha do proxy só é salva se `DROIDPULSE_SECRET_KEY` (Fernet) estiver
   definida; ela é criptografada e nunca volta nas respostas da API.
4. Configure o proxy brasileiro **no aparelho VMOS** (console/API do
   provedor) e confirme IP/cidade antes de entregar. O DroidPulse guarda os
   metadados do proxy; ele não inventa rotação real.
5. Valide 1 aparelho nesta ordem: iniciar → instalar TikTok por `apk_url`
   HTTPS confiável → abrir TikTok → login manual do cliente → rolar → rotina
   curta → conferir histórico. Só depois replique para 2/5/15.

A integração usa a OpenAPI pública da VMOS com assinatura V2 SHA-256
(`X-Access-Key`, `X-Timestamp`, `X-Sign`) e endpoints documentados:
`padDetails`, `uploadFileV3` (APK por URL com auto-install), `asyncCmd`
(ADB para abrir app/parar rotina), `simulateClick`, `simulateSwipe` e
`padTaskDetail` (polling). Instalar só pelo nome do pacote **não** baixa da
Play Store: no provedor real é obrigatória uma `apk_url` HTTPS confiável.

## Modo 3 — redroid/ADB self-hosted (sua própria “VMOS”)

Use quando quiser operar os Androids você mesmo e aceitar cuidar de servidor,
kernel, rede, backup e suporte.

### Requisitos reais do host

- Servidor **dedicado ou VDS** com CPU/RAM sustentadas; planeje algo como
  1 núcleo e 1,5–2 GB de RAM por aparelho ativo, mais folga do host, e valide
  com TikTok/vídeo antes de vender. Disco rápido (NVMe) e banda sobrando.
- Linux com **binder** (`binder_linux`/binderfs) e **ashmem_linux** ou
  `memfd`; em Ubuntu normalmente:
  `apt install linux-modules-extra-$(uname -r)`,
  `modprobe binder_linux devices="binder,hwbinder,vndbinder"` e
  `modprobe ashmem_linux`. Muitos VPS compartilhados não deixam carregar
  módulo nem rodar container privileged.
- Docker com container **privileged** por instância redroid e volume `/data`
  persistente por aparelho.
- **GPU** é opcional para começar (renderização por software/`guest`), mas
  vídeo/TikTok em vários aparelhos consome CPU; GPU host/Mesa ajuda quando o
  servidor e a imagem suportam.
- **KVM** não é o requisito central do redroid (ele usa o kernel Linux do
  host via binder), mas virtualização aninhada/KVM pode importar para outras
  imagens/emuladores. Não confunda “tem KVM” com “aguenta farm”.
- ADB somente em rede privada/VPN. **Nunca exponha a porta 5555 na internet**:
  quem acessa ADB controla o Android e pode comprometer o host.

Veja `docker-compose.redroid.example.yml` para 1 instância de exemplo. O
worker precisa estar na mesma rede privada e o aparelho deve ser vinculado com
`provider=redroid` e `external_device_id=redroid-1:5555` (ou outro host:porta
privado). O adaptador usa ADB para instalar APK HTTPS, abrir app, tocar,
rolar, iniciar/parar rotina.

### Limites que precisam ser testados

- **ARM x x86**: servidor ARM64 roda apps ARM nativos; servidor x86_64 pode
  depender de tradução ARM, com falhas/lentidão em alguns apps.
- **TikTok/Play Integrity**: Android em container, sem hardware real, sem
  certificação e/ou com proxy datacenter pode falhar em login, verificação,
  Play Integrity, Widevine e detecção de automação. Não prometa conta
  “indetectável” nem resultado garantido.
- **Google Play/GMS**: imagem redroid básica pode não trazer Play Store/GMS
  completos; instalar por APK exige fonte confiável e manutenção de versão.
- **Proxy/GPS/SIM**: redroid sozinho não cria IP brasileiro, GPS crível ou
  identidade de celular real. Proxy individual e localização precisam ser
  configurados e validados por aparelho.
- **Isolamento**: container privileged é superfície de risco. Separe host da
  farm do painel/banco quando possível, faça backup dos volumes e limite rede.

## Produção no VPS (cérebro)

```bash
cp .env.deploy.example .env
# Edite domínios, senhas, token e provedor. Nunca commite o .env.
docker compose --profile https up -d --build
docker compose ps
curl https://api.seudominio.com.br/health
```

Sobe painel, API, worker, PostgreSQL, backup diário do Postgres e Caddy/HTTPS.
Sem o profile `https`, painel/API ficam só em `127.0.0.1:3000/8000` para você
colocar seu próprio proxy reverso.

Local/testes continuam em SQLite. Produção usa PostgreSQL via `DATABASE_URL`
(o Compose monta a URL a partir de `POSTGRES_*`).

## Fluxo de venda manual inicial

1. Cliente paga o plano.
2. Admin cria licença com o e-mail exato do cliente.
3. Você provisiona/vincula os aparelhos reais (VMOS ou redroid) e proxies.
4. Cliente entra em `/cliente`, cria conta com o mesmo e-mail e ativa a chave.
5. Cliente inicia aparelhos e cria tarefas de casa.
6. No vencimento, pare/cancele aparelhos e proxies no provedor antes de
   renovar a licença. Pagamento automático ainda não está incluído.

## Checklist antes de cobrar

- [ ] 1 aparelho real validado com TikTok, proxy brasileiro e login persistente.
- [ ] Backup do PostgreSQL testado com restauração.
- [ ] HTTPS, CORS restrito e segredos fora do GitHub.
- [ ] ADB/redroid fora da internet pública.
- [ ] Custo por aparelho + proxy + taxas abaixo do preço do plano.
- [ ] Termos claros: automação pode violar regras de apps; sem garantia de
      conta, alcance ou resultado.

## Portal comercial interligado

Cliente e admin compartilham FastAPI e banco. O cliente escolhe plano em
`/planos`, cadastra-se em `/cliente`, cria pedido, recebe instruções de Pix
manual configuradas por ambiente, informa o pagamento e abre suporte. O admin
vê cadastro, pedido, comprovante textual, tarefas e tickets; aprova/ativa,
renova, suspende/reativa e edita aparelho/provedor/proxy/status. O cliente
reflete essas mudanças por atualização automática. Suspensão bloqueia novas
tarefas/início de aparelho.

Pix automático não está incluído: falta conta/credenciais em PSP/gateway,
cobrança dinâmica, webhook assinado, idempotência por txid, conciliação,
expiração e reembolso. Até lá, conferência e aprovação são manuais.
