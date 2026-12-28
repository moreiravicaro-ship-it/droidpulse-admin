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

O painel fica na porta `3000` e a API na porta `8000`. O banco padrão é PostgreSQL externo via `DATABASE_URL`; use `docker-compose.local-db.yml` para PostgreSQL local.

Variáveis obrigatórias:

- `DROIDPULSE_ADMIN_EMAIL` e `DROIDPULSE_ADMIN_PASSWORD`: login do painel. `DROIDPULSE_ADMIN_TOKEN`: segredo interno da sessão. Nunca envie esses valores para o GitHub.
- `DROIDPULSE_API_UPSTREAM_URL`: upstream interno da API para o proxy do frontend.
- URLs públicas HTTPS de site/app/admin/API nas variáveis `DROIDPULSE_PUBLIC_*`.
- `DROIDPULSE_CORS_ORIGINS`: URL pública do painel, por exemplo `https://admin.seudominio.com.br`.

O padrão atual usa `/api-proxy` na mesma origem; trocar provedor da API não exige rebuild do frontend.

## Opção 2: Render

O arquivo `render.yaml` prepara dois serviços Docker:

- `droidpulse-api`, no plano gratuito, usando PostgreSQL persistente externo via `DATABASE_URL` (ex.: Neon).
- `droidpulse-admin`, com o painel Next.js.

Depois de enviar o repositório ao GitHub, crie um Blueprint no Render apontando para este repositório e preencha as variáveis marcadas como `sync: false`:

1. No serviço da API, defina banco, e-mail, senha, token interno, chave de sessão, chave Fernet, CORS e URLs públicas.
2. Publique primeiro a API e copie sua URL HTTPS.
3. No frontend, defina `DROIDPULSE_API_UPSTREAM_URL` com a URL HTTPS da API.
4. Valide `/health`, `/ready` e o smoke de `ops/smoke.sh`.
5. Faça um novo deploy dos dois serviços para aplicar as variáveis.

## Checklist antes de produção

- Usar HTTPS no painel e na API.
- Gerar um token administrativo longo e aleatório.
- Restringir o CORS ao domínio do painel.
- Fazer backup cifrado do PostgreSQL fora do servidor e testar restauração.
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


## Portabilidade e migração entre provedores

O caminho oficial está em [MIGRACAO.md](MIGRACAO.md): Lovable só vitrine,
frontend/API em Docker, PostgreSQL por `DATABASE_URL`, backup cifrado fora do
servidor e farm local outbound-only. Perfis prontos: Render temporário + Neon,
Oracle Always Free ARM64, Google Cloud Run e Contabo/VPS genérica.

Resumo operacional:

- Frontend chama `/api-proxy`; troque `DROIDPULSE_API_UPSTREAM_URL` em runtime
  sem reconstruir imagem.
- `GET /health` é liveness; `GET /ready` é o critério de cutover.
- `DROIDPULSE_STRICT_CONFIG=1` bloqueia produção mal configurada.
- Banco externo: `docker compose --profile https up -d --build`.
- Banco local: combine `docker-compose.local-db.yml`.
- Oracle/ARM64: combine também `docker-compose.oracle.yml`.
- Inventário sem valores: `python3 ops/env_inventory.py --check`.
- Backup/restore/export/import: scripts em `ops/`, descritos em MIGRACAO.md.
