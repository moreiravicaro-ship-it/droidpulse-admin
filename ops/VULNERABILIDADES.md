# Gestão de vulnerabilidades e revisão de código — rotina gratuita

## O que já está ativo
- **Dependabot** (`.github/dependabot.yml`): PRs semanais de atualização
  npm (raiz), pip (`backend/`) e mensais de GitHub Actions.
- **Branch protection** na `main` (repo público, gratuito): sem force-push
  e sem exclusão da branch. Admin não travado para não bloquear o dono.
- Auditoria local em 2026-12-29: `pip-audit` sem vulnerabilidades conhecidas;
  `npm audit` bloqueado pela rede local (roda no CI).

## Instalar o CI (1x, manual — token atual sem escopo `workflow`)
GitHub → Add file → Create new file, duas vezes:
1. `.github/workflows/ci.yml` ← conteúdo de `ops/ci-workflow.yml`
   (testes backend, typecheck+build, `npm audit --audit-level=high`,
   `pip-audit`; roda em push/PR e varredura mensal dia 1).
2. `.github/workflows/backup.yml` ← conteúdo de `ops/backup-workflow.yml`
   (ver `ops/BACKUP.md`).
Alternativa: reconectar o GitHub com escopo `workflow` e dar push dos arquivos.

Depois do CI verde 1x, endurecer a proteção (opcional, Settings → Branches):
exigir status checks `backend`/`frontend` e PR antes de mesclar na `main`.

## Rotina mensal (15 min, dia 1 ou no resumo de segunda)
1. Aba Actions: conferir CI mensal verde; se vermelho, tratar como incidente.
2. Aba Pull requests: revisar PRs do Dependabot (changelog, CI verde), mesclar
   os seguros; major com breaking change = testar antes, nunca mesclar no escuro.
3. Aba Security → Dependabot alerts: zerar high/critical; registrar o que ficou.
4. Rodar local se preciso: `npm audit` e `backend/.venv/bin/pip-audit -r backend/requirements.txt`.
5. Anotar data/resultado no controle da IVC (planilha/aprendizados).

## Revisão de código
- Mudança relevante = PR com CI verde + leitura do diff antes de mesclar.
- Commit direto na `main` só para correção urgente pequena, com testes locais
  rodados e registro no commit. Nunca commitar segredo (conferir `git diff`).
