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

## Portal comercial (Pix manual, sem gateway)

Planos: Starter R$ 129/2 aparelhos, Pro R$ 299/5, Agency R$ 799/15 (30 dias).
Configure `PIX_KEY`, `PIX_RECIPIENT_NAME`, `PIX_CITY`, `PIX_INSTRUCTIONS` e
`SUPPORT_EMAIL`/`SUPPORT_WHATSAPP`/`SUPPORT_URL` no ambiente (ver
`.env.example`). Sem `PIX_KEY`, nada é inventado: a API retorna
`pix_configured=false` e orienta o suporte. A chave Pix só aparece no pedido
autenticado do próprio cliente, nunca em endpoints públicos.

- Público: `GET /public/plans`, `GET /public/config`, `GET /public/support`.
- Cliente: `POST|GET /customer/orders`, `GET /customer/orders/{id}`,
  `POST /customer/orders/{id}/report-payment` (`{proof_text}` opcional),
  `POST /customer/orders/{id}/cancel`, `GET|PATCH /customer/profile`,
  `POST /customer/change-password`, `POST /customer/forgot-password`
  (resposta genérica, sem token), `GET /customer/usage`.
- Admin: `GET /admin/orders?status=`, `GET /admin/orders/{id}`,
  `POST /admin/orders/{id}/approve|renew|suspend|reactivate|cancel|reject`,
  `POST /admin/licenses/{id}/suspend|reactivate|renew`, `GET /admin/audit-log`.

Cliente e admin usam o mesmo backend/banco: cadastro, pedido, Pix informado,
tarefa e ticket do cliente aparecem no admin; aprovação, renovação, suspensão,
aparelhos, proxy e status alterados pelo admin refletem na hora no cliente.

- Suporte/tickets: cliente `POST|GET /customer/support/tickets`,
  `GET /customer/support/tickets/{id}`,
  `POST /customer/support/tickets/{id}/messages|close` (status
  `open`/`answered`/`closed`); admin `GET /admin/support/tickets?status=`,
  `GET /admin/support/tickets/{id}`,
  `POST /admin/support/tickets/{id}/messages|close`,
  `PATCH /admin/support/tickets/{id}` (`{status, priority}`).
- Admin interligado: `GET /admin/customers?search=`,
  `GET|PATCH /admin/customers/{id}` (status `active`/`suspended`, nome, telefone),
  `GET /admin/tasks?status=&customer_id=&device_id=` (com e-mail do dono),
  `GET /admin/devices?customer_id=&license_id=&status=&provider=`,
  `PATCH /admin/devices/{id}/assign` (provedor/proxy),
  `PATCH /admin/devices/{id}` ou `POST /admin/devices/{id}/status`,
  `GET /admin/overview` (alias `/admin/status`) e contadores de
  pedidos/tickets pendentes em `GET /admin/stats`.
- Compatibilidade com o frontend: `POST /customer/orders` aceita
  `{plan_slug, max_devices}` além de `{plan_code}`; informar pagamento também
  em `POST /customer/orders/{id}/notify-payment` (ou `/mark-paid`, sem body);
  `PATCH /customer/me` equivale a `PATCH /customer/profile`; renovar aceita
  `{days}` além de `{days_valid}`.

Status do pedido: `pending_payment` → `pending_approval` (cliente informou o
pagamento) → `active` (admin aprovou; cria/renova a licença `drp_` e os
aparelhos do plano), além de `suspended`, `expired` e `cancelled`. Aprovar é
idempotente; renovar estende o vencimento; suspender bloqueia tarefas/start.
Pix automático (cobrança com txid no PSP, webhook de confirmação, conciliação
e reembolso) ainda não existe: exige conta/credenciais em um PSP ou gateway.

Detalhes operacionais, VMOS, redroid, proxy e limites estão em `../FARM.md`.
