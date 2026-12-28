# DroidPulse API

Backend FastAPI + SQLite do DroidPulse Admin.

## Rodar localmente

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
DROIDPULSE_ADMIN_TOKEN=dev-admin-token uvicorn app:app --host 0.0.0.0 --port 8000
```

Em outro terminal, rode o painel com:

```bash
NEXT_PUBLIC_API_URL=http://localhost:8000 npm run dev
```

Entre no painel com `DROIDPULSE_ADMIN_EMAIL` e `DROIDPULSE_ADMIN_PASSWORD`. O `DROIDPULSE_ADMIN_TOKEN` é o segredo interno que assina a sessão. Em produção, troque o token, restrinja `DROIDPULSE_CORS_ORIGINS` ao domínio do painel e coloque a API atrás de HTTPS.

## Endpoints

- `GET /health`
- `GET /admin/stats`
- `GET /admin/licenses`
- `POST /admin/create-license`
- `GET /admin/devices`
- `POST /admin/devices/{id}/rotate-proxy`
- `DELETE /admin/devices/{id}`
- `GET /admin/shifts`
- `POST /devices/start-shift`
- `POST /devices/stop-shift`

Todos os endpoints administrativos exigem o header `X-Admin-Token`.

Ao criar uma licença, o backend provisiona registros de dispositivos no banco. A integração com emuladores Android reais, proxies reais e GPS ainda deve ser ligada ao provedor de infraestrutura escolhido.
