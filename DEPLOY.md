# Deploy do DroidPulse

## Opção 1: Docker Compose em uma VPS

Pré-requisitos: Docker e Docker Compose instalados, domínio apontando para a VPS e HTTPS configurado no proxy reverso.

```bash
cp .env.deploy.example .env
# Edite .env com um token forte e as URLs públicas reais.
docker compose up -d --build
docker compose ps
curl http://localhost:8000/health
```

O painel fica na porta `3000`, a API na porta `8000` e o SQLite fica no volume `droidpulse-data`.

Variáveis obrigatórias:

- `DROIDPULSE_ADMIN_EMAIL` e `DROIDPULSE_ADMIN_PASSWORD`: login do painel. `DROIDPULSE_ADMIN_TOKEN`: segredo interno da sessão. Nunca envie esses valores para o GitHub.
- `NEXT_PUBLIC_API_URL`: URL pública HTTPS da API, por exemplo `https://api.seudominio.com.br`.
- `NEXT_PUBLIC_WS_URL`: URL pública WSS, por exemplo `wss://api.seudominio.com.br`.
- `DROIDPULSE_CORS_ORIGINS`: URL pública do painel, por exemplo `https://admin.seudominio.com.br`.

Como `NEXT_PUBLIC_API_URL` é incorporada ao build do Next.js, altere a variável antes de reconstruir a imagem do painel.

## Opção 2: Render

O arquivo `render.yaml` prepara dois serviços Docker:

- `droidpulse-api`, no plano gratuito, sem disco persistente; o SQLite fica temporário em `/tmp` e pode ser apagado em reinícios/deploys.
- `droidpulse-admin`, com o painel Next.js.

Depois de enviar o repositório ao GitHub, crie um Blueprint no Render apontando para este repositório e preencha as variáveis marcadas como `sync: false`:

1. No serviço da API, defina e-mail, senha e token interno fortes.
2. Publique primeiro a API e copie sua URL HTTPS.
3. No painel, defina `NEXT_PUBLIC_API_URL` com a URL HTTPS da API e `NEXT_PUBLIC_WS_URL` com a mesma URL trocando `https` por `wss`.
4. Depois que o painel tiver URL, volte à API e defina `DROIDPULSE_CORS_ORIGINS` com a URL HTTPS do painel.
5. Faça um novo deploy dos dois serviços para aplicar as variáveis.

## Checklist antes de produção

- Usar HTTPS no painel e na API.
- Gerar um token administrativo longo e aleatório.
- Restringir o CORS ao domínio do painel.
- Fazer backup do volume/disco do SQLite.
- Confirmar `GET /health` na API.
- Entrar no painel com o token e criar uma licença de teste.
- Ligar emuladores Android, proxies e GPS reais ao provedor de infraestrutura escolhido.

## Produção atual recomendada (farm)

Use o `docker-compose.yml` atual: painel, API, worker, PostgreSQL, backup e
Caddy opcional com `--profile https`. Copie `.env.deploy.example` para `.env`,
troque todos os placeholders e mantenha `DROIDPULSE_PROVIDER=simulated` até
contratar/vincular aparelhos reais. Para VMOS/redroid, proxy, requisitos de
host e validação de 1 aparelho/TikTok, siga [FARM.md](FARM.md).

## Instalação em casa

Use [installer/README.md](installer/README.md) para Windows 11 ou Ubuntu/Debian.
O instalador diagnostica virtualização/WSL2/Docker no Windows e
CPU/RAM/disco/KVM/binder/memfd/GPU no Linux, gera `.env` local com segredos
aleatórios sem exibi-los e mantém painel/API em loopback por padrão. Para
cliente externo acessar, use domínio/HTTPS ou túnel seguro; nunca exponha ADB
5555. Configure Pix manual e suporte apenas no `.env` local/servidor.

## Arquitetura escolhida: Lovable + nuvem + farm local

- `droidpulse.com.br`/`www` no **Lovable**: só vitrine pública, sem login,
  dados ou pagamento. Prompt, textos e DNS em [LOVABLE.md](LOVABLE.md).
- `app.droidpulse.com.br` (portal), `admin.droidpulse.com.br` (painel) e
  `api.droidpulse.com.br` (FastAPI + PostgreSQL) na **nuvem** (VPS/Render).
  CORS somente para `https://app.droidpulse.com.br` (e admin, se separado);
  `NEXT_PUBLIC_API_URL=https://api.droidpulse.com.br`.
- **PC do operador (Ubuntu)**: agente outbound-only + redroid em
  `local-farm/`, sem nenhuma porta publicada e sem ADB exposto. Guia em
  [LOCAL-FARM.md](LOCAL-FARM.md). O worker da nuvem ignora tarefas
  `provider=local`; só o agente pareado do nó atribuído as executa.
- Variáveis do nó (opcionais): `DROIDPULSE_FARM_NODE_TOKEN_TTL_DAYS=90`,
  `DROIDPULSE_FARM_PAIRING_TTL_MINUTES=15`,
  `DROIDPULSE_FARM_TASK_LEASE_SECONDS=180`.
