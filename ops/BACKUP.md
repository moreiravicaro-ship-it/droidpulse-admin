# Backup e restauração — DroidPulse

## Como funciona (gratuito)
- `ops/backup-workflow.yml` (instalar em `.github/workflows/backup.yml`, ver abaixo) roda todo dia (~03:17 BRT) no GitHub Actions,
  fora do Render/Neon, e gera dump PostgreSQL cifrado (AES-256 + PBKDF2) com
  checksum SHA-256 via `ops/backup-postgres.sh`.
- O arquivo fica como **artifact privado** do GitHub por **30 dias**.
  1x/mês, baixe o artifact mais recente e guarde cópia offline
  (pendrive/Drive externo). Artifact expirado some — a cópia offline é o cofre.

## Instalar o workflow (1x, manual — token atual não tem escopo `workflow`)
GitHub → repositório → Add file → Create new file → nome
`.github/workflows/backup.yml` → cole o conteúdo de `ops/backup-workflow.yml`
→ Commit. (Alternativa: reconectar o GitHub com escopo workflow e dar push.)

## Passo manual único do dono (sem isso o backup não roda)
GitHub → repositório `droidpulse-admin` → Settings → Secrets and variables →
Actions → New repository secret:
1. `DATABASE_URL` — connection string do Neon (a mesma do Render).
2. `BACKUP_ENCRYPTION_PASSPHRASE` — frase longa inventada por você.
   Guarde também **offline** (papel/cofre de senhas). Sem ela, o backup
   não abre. Nunca cole esses valores em chat, código ou commit.
Depois: aba Actions → "Backup cifrado do banco" → Run workflow (teste manual).

## Teste de restauração (fazer 1x/mês, nunca direto em produção)
1. Baixe um artifact e confira o checksum:
   `sha256sum -c droidpulse-*.dump.enc.sha256`
2. Crie um banco descartável (branch gratuita no Neon ou Postgres local).
3. Restaure nele:
   `TARGET_DATABASE_URL=... BACKUP_ENCRYPTION_PASSPHRASE=... CONFIRM_RESTORE=RESTAURAR sh ops/restore-postgres.sh arquivo.dump.enc`
4. Confira contagens básicas (clientes/pedidos) e apague o banco descartável.
5. Registre data/resultado no controle da IVC. Restore não testado = backup não comprovado.

## Restauração real (incidente)
Snapshot do destino antes, janela combinada, mesmo comando acima apontando
para o banco de produção, depois conferir `/ready` e login admin/cliente.

## Teste de restauração descartável

`python3 ops/restore-test.py` — cria banco temporário sem dados reais,
backup cifrado, restaura e confere integridade. Rodado com sucesso em
2026-12-29. O teste mensal em PostgreSQL descartável (Neon branch/projeto
temporário) continua manual: restaurar o artifact, conferir contagens e
`/ready` apontando para o banco temporário, depois apagar.
