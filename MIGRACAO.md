# Migração do DroidPulse sem prender a um provedor

Objetivo: terminar o site, hospedar primeiro do jeito combinado e depois
migrar **sem perder clientes, licenças, sessões, pedidos, suporte, aparelhos
ou farm nodes**, seja para Oracle Always Free, Google Cloud Run, Contabo/VPS
ou outro provedor compatível com Docker + PostgreSQL.

> Regra central: provedor fornece apenas computação, rede/HTTPS, cofre de
> variáveis e, opcionalmente, PostgreSQL. Regras de negócio, schema, backup
> e domínio ficam sob controle do DroidPulse.

## Arquitetura portátil

| Camada | Onde pode ficar | Contrato |
|---|---|---|
| Vitrine | Lovable em `droidpulse.com.br`/`www` | Só páginas públicas e CTA; sem dados/login/pagamento |
| Portal/admin | Render, Oracle, Cloud Run, Contabo/VPS | Imagem Docker do frontend; navegador usa `/api-proxy` |
| API/worker | Mesmo provedor ou outro | Imagem Docker da API; configuração só por ambiente |
| Banco | Neon ou PostgreSQL do provedor/VPS | `DATABASE_URL`; schema versionado e idempotente |
| Backup | Drive/outra conta/região | Dump/bundle cifrado + SHA-256, fora do servidor |
| Farm | PC do operador | Agente outbound-only para `api.droidpulse.com.br`; sem porta aberta |

O frontend não precisa ser reconstruído ao trocar a API: ele chama
`/api-proxy` na mesma origem e o servidor Next reescreve para
`DROIDPULSE_API_UPSTREAM_URL` em runtime. `NEXT_PUBLIC_API_URL` continua
aceito como legado, mas o padrão portátil é `/api-proxy`.

## O que já está pronto no código

- Configuração validada em `backend/portability.py`; inventário sem valores
  em `ops/env_inventory.py`.
- URLs públicas configuráveis: site, app, admin e API.
- `GET /health`: liveness do processo, para o provedor reiniciar container.
- `GET /ready`: readiness de cutover — banco, schema e configuração, sem
  segredos. Retorna `503` se algo essencial estiver errado.
- `schema_migrations`: versão atual **1 (`portable-baseline`)**, aplicada de
  forma idempotente na subida e por `backend/migrate.py`.
- Dockerfiles com imagens base multi-arch (amd64/arm64) e healthchecks.
- Compose genérico com banco externo e override opcional de banco local.
- Perfis/modelos em `deploy/` e `render.yaml`.
- Backup/restore PostgreSQL e SQLite, export/import com checksum e
  transferência SQLite → PostgreSQL em `ops/`.

## Inventário de variáveis (sem valores)

Antes de migrar, gere o inventário no ambiente atual e no destino. Ele mostra
presença/finalidade e erros, **nunca valores**:

```bash
python3 ops/env_inventory.py --check
python3 ops/env_inventory.py --env-file .env --format json > /tmp/inventario.json
```

Copie os valores pelo cofre/painel seguro do provedor ou por canal cifrado.
Nunca cole segredo em Git, chat, ticket, print ou comando com URL de banco na
linha de comando.

### Variáveis que precisam atravessar a migração iguais

Para não invalidar sessões, campos cifrados e farm nodes, mantenha iguais:

- `DROIDPULSE_SESSION_SIGNING_KEY` — sessões JWT continuam válidas até expirar.
- `DROIDPULSE_SECRET_KEY` — sem ela, nome/telefone/comprovante/TOTP/proxy
  cifrados não abrem.
- `DROIDPULSE_ADMIN_EMAIL` e `DROIDPULSE_ADMIN_PASSWORD` — login do operador.
- `DROIDPULSE_ADMIN_TOKEN` — segredo interno.
- Dados do banco, incluindo `revoked_sessions`, `admin_security`,
  `customers.token_version`, `farm_nodes.token_hash` e licenças.
- `BACKUP_ENCRYPTION_PASSPHRASE` — guardada fora do servidor; sem ela o
  backup cifrado não restaura.

Trocar chave de sessão de propósito invalida sessões. Trocar
`DROIDPULSE_SECRET_KEY` sem recifrar campos quebra leitura de dados cifrados.
Rotação é projeto separado, com janela e recifragem; não faça durante cutover.

## Perfis de provedor

### 1. Render temporário + Neon

- Use `render.yaml` e `deploy/common.env.example` + `deploy/render.env.example`.
- API e frontend no Render; `DATABASE_URL` do Neon persistente.
- `DROIDPULSE_API_UPSTREAM_URL` do frontend aponta para a API pública.
- Worker inline pode ficar ligado no começo. Se escalar instâncias, desligue
  inline e use worker dedicado para não duplicar processamento.
- Não use SQLite em `/tmp` com clientes: ele some em reinício/deploy.

### 2. Oracle Cloud Always Free (ARM64)

```bash
cp .env.deploy.example .env
# Preencha .env fora do Git. Para banco externo, mantenha DATABASE_URL Neon.
docker compose -f docker-compose.yml -f docker-compose.oracle.yml --profile https up -d --build

# Alternativa com PostgreSQL local no mesmo host:
docker compose -f docker-compose.yml -f docker-compose.local-db.yml \
  -f docker-compose.oracle.yml --profile https up -d --build
```

- Libere somente 80/443 no firewall/security list. Banco, API interna,
  frontend interno e ADB não são públicos.
- Confirme capacidade ARM, backup externo e risco de recuperação de VM ociosa.
- Caddy emite HTTPS para `app`, `admin` e `api` quando o DNS já aponta certo.

### 3. Google Cloud Run

- Modelos: `deploy/cloud-run-api.yaml` e `deploy/cloud-run-frontend.yaml`.
- Segredos no Secret Manager; banco Neon ou Cloud SQL via `DATABASE_URL`.
- API/frontend podem escalar a zero. Worker precisa de serviço sempre ligado,
  job agendado ou decisão consciente de worker inline com instância mínima.
- Rate limit em memória é por instância; com várias instâncias, use limite no
  balanceador/gateway ou Redis antes de crescer.
- Domínios personalizados `app/admin/api` apontam para os serviços; a vitrine
  continua no Lovable.

### 4. Contabo ou VPS genérica

```bash
cp .env.deploy.example .env
# Banco externo:
docker compose --profile https up -d --build
# Banco local:
docker compose -f docker-compose.yml -f docker-compose.local-db.yml \
  --profile https up -d --build
```

Serve para amd64 ou arm64. Atualizações do sistema, firewall, disco, backup
externo e monitoramento são responsabilidade do operador.

### Build multi-arch opcional

```bash
IMAGE_PREFIX=registry.example.com/droidpulse TAG=8.3.0 ./ops/build-multiarch.sh
# Publicar somente quando houver registry escolhido:
IMAGE_PREFIX=registry.example.com/droidpulse TAG=8.3.0 ./ops/build-multiarch.sh --push
```

## Banco e schema

- Produção: PostgreSQL. SQLite é local/teste ou exceção temporária explícita
  com `DROIDPULSE_ALLOW_SQLITE_PRODUCTION=1`.
- Subida da API e `python backend/migrate.py` aplicam o schema idempotente.
- Novas migrações devem ser **aditivas e compatíveis** durante o cutover:
  primeiro adicionar coluna/tabela, depois código novo, só remover em versão
  posterior quando rollback não precisar mais da estrutura antiga.
- Nunca rode migração destrutiva direto em produção sem backup restaurável e
  teste em cópia.

## Backup, exportação e restauração

### PostgreSQL

```bash
export DATABASE_URL='postgresql://...'          # só no ambiente, sem ecoar
export BACKUP_ENCRYPTION_PASSPHRASE='...'       # cofre, fora do servidor
./ops/backup-postgres.sh

export TARGET_DATABASE_URL='postgresql://...'   # destino de teste/cutover
CONFIRM_RESTORE=RESTAURAR ./ops/restore-postgres.sh backups/droidpulse-AAAAMMDD-HHMMSS.dump.enc
```

Gera `.dump.enc` AES-256/PBKDF2 e `.sha256`. Envie os dois para fora do
servidor (Drive/outra conta), com acesso mínimo. Backup no mesmo disco não é
backup de migração.

### SQLite temporário atual

```bash
export SOURCE_SQLITE_PATH=/caminho/droidpulse.db
export BACKUP_ENCRYPTION_PASSPHRASE='...'
./ops/backup-sqlite.sh
```

### Bundle portátil e SQLite → PostgreSQL

Útil para sair do SQLite do Render ou mover entre bancos sem depender de
ferramenta do provedor. O bundle contém dados pessoais: cifre antes de enviar
para Drive/nuvem e apague cópias temporárias.

```bash
export SOURCE_SQLITE_PATH=/caminho/droidpulse.db
python3 ops/data_transfer.py export --from sqlite --out /tmp/droidpulse-bundle.json
python3 ops/data_transfer.py verify --in /tmp/droidpulse-bundle.json

export TARGET_DATABASE_URL='postgresql://...'
python3 ops/data_transfer.py import --to postgres --in /tmp/droidpulse-bundle.json --yes

# Ou direto, sem bundle em disco:
python3 ops/data_transfer.py sqlite-to-postgres --yes
```

A importação preserva IDs, valida checksum/contagens, recusa destino ocupado
sem `--replace`, reseta sequências do PostgreSQL e mantém licenças, sessões
revogadas, 2FA, pedidos, tickets, aparelhos e farm nodes.

### Teste de restauração

Faça antes do cutover e trimestralmente:

1. Restaure em banco temporário isolado, nunca por cima de produção.
2. Rode `GET /ready` apontando para a cópia.
3. Confira contagens de clientes, licenças, pedidos, aparelhos e farm nodes.
4. Teste login admin/cliente de teste, abertura de licença e heartbeat de um
   farm node de teste.
5. Registre data, arquivo, checksum, responsável e resultado.

## DNS, TTL e rollback

Domínio ainda não comprado nesta etapa. Quando registrar:

| Registro | Destino inicial | Migração |
|---|---|---|
| `@` e `www` | Lovable | Não muda ao trocar app/API |
| `app` | Frontend atual | Trocar para novo frontend |
| `admin` | Frontend atual | Trocar para novo frontend |
| `api` | API atual | Trocar para nova API |

Plano:

1. **48–24h antes:** baixe TTL de `app/admin/api` para 300s, se o provedor
   permitir. Não baixe TTL da vitrine sem necessidade.
2. Suba destino com domínio temporário e valide `/health`, `/ready`, login,
   portal, admin, pedido de teste e farm node de teste.
3. Congele escrita por janela curta: pause cadastro/pedido/tarefas ou coloque
   manutenção. Farm local pode ficar ligado; tarefas em lease expiram e voltam
   à fila se o nó não reportar.
4. Faça backup final, restaure/importe no destino e confira contagens.
5. Aponte `api` primeiro, valide; depois `app/admin`. Mantenha CORS com os
   domínios finais durante toda a janela.
6. Rode `./ops/smoke.sh` com as URLs públicas finais.
7. Observe logs/erros/fila/heartbeat. Mantenha origem intacta e somente
   leitura durante a janela de rollback combinada.
8. Depois de estabilizar, volte TTL para 3600s ou valor padrão.

**Rollback:** se o destino falhar antes de receber escrita nova, volte DNS
para a origem. Se já houve escrita no destino, não volte DNS cegamente:
exporte o delta/banco do destino, restaure na origem ou corrija no destino.
Por isso a janela de escrita congelada e o backup final são obrigatórios.

## Checklist de cutover

### Preparação

- [ ] Inventário de variáveis da origem e destino, sem valores no Git/chat.
- [ ] Mesmas chaves de sessão/campo e credenciais admin copiadas pelo cofre.
- [ ] Banco destino criado, TLS confirmado e `DATABASE_URL` testada.
- [ ] Backup final cifrado + checksum fora do servidor.
- [ ] Restauração testada em banco temporário.
- [ ] Imagens amd64/arm64 conforme destino; `/health` e `/ready` verdes.
- [ ] CORS somente com `app/admin` finais; URLs públicas HTTPS corretas.
- [ ] TTL baixado e plano de rollback com responsável/horário.

### Janela

- [ ] Manutenção/congelamento de escrita comunicado.
- [ ] Worker origem pausado; tarefas em execução aguardadas ou lease expirado.
- [ ] Backup final e contagens registradas.
- [ ] Restore/import no destino e contagens conferidas.
- [ ] `api`, depois `app/admin`, apontados para destino.
- [ ] Smoke: site, portal, admin, API, login, planos e pedido de teste.
- [ ] Farm node real reconectou por heartbeat sem novo pareamento.
- [ ] Cliente de teste vê só os próprios aparelhos/licença.

### Depois

- [ ] Monitorar erros, fila, disco, banco e heartbeat.
- [ ] Manter origem intacta até fim da janela de rollback.
- [ ] Rotacionar segredos que tenham passado por canal inseguro.
- [ ] Atualizar inventário, runbook e data do próximo teste de restore.
- [ ] Só então desligar origem e apagar cópias temporárias com segurança.

## Limites honestos

- Cloud Run/Render com várias instâncias exigem rate limit compartilhado para
  proteção forte; hoje o limite é por processo.
- Worker dedicado é preferível em produção. Inline é conveniência inicial.
- Streaming/tela remota, proxy por aparelho e TikTok real continuam dependendo
  de validação no PC/servidor da farm, independente do provedor do site/API.
- Nenhum provedor gratuito garante permanência de oferta. O desenho acima
  permite sair sem reescrever o sistema.
