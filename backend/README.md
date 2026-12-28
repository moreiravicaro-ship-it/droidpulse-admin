# DroidPulse API

Backend FastAPI da farm DroidPulse. Local/testes usam SQLite; produção usa
PostgreSQL via `DATABASE_URL`. O worker consome a fila `tasks` e chama o
provedor configurado (`simulated`, `vmos` ou `redroid`).

## Rodar localmente

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Edite .env com e-mail/senha/token fortes e exporte as variáveis no shell.
set -a; source .env; set +a
uvicorn app:app --reload --port 8000
```

Com `DROIDPULSE_INLINE_WORKER=1`, a API processa tarefas em thread interna.
Em produção, rode `python worker.py` como serviço separado e defina
`DROIDPULSE_INLINE_WORKER=0` na API.

## Endpoints principais

Admin (`X-Admin-Token`): `GET /health`, `GET /admin/stats`,
`GET|POST /admin/licenses`, `POST /admin/create-license`,
`GET /admin/devices`, `PATCH /admin/devices/{id}/assign`,
`GET /admin/tasks`, `GET /admin/shifts`, turnos legados em `/devices/*`.

Cliente (`Authorization: Bearer ...`): `POST /customer/register`,
`POST /customer/login`, `POST /customer/activate-license`, `GET /customer/me`,
`GET|POST /customer/tasks`, `POST /customer/devices/{id}/start|stop`.

Detalhes operacionais, VMOS, redroid, proxy e limites estão em `../FARM.md`.
