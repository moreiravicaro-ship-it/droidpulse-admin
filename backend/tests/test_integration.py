"""Integração ponta a ponta: portal do cliente e admin no mesmo backend/banco.

Cliente cadastra/pede/informa Pix/tarefa/ticket -> admin vê e age ->
cliente vê licença/aparelhos/proxy/status refletidos imediatamente.
"""
import os
import sys
import uuid
from pathlib import Path

os.environ.setdefault("DROIDPULSE_ADMIN_TOKEN", "test-token")
os.environ["DROIDPULSE_ALLOW_INTERNAL_ADMIN_TOKEN"] = "1"
os.environ.setdefault("DROIDPULSE_ADMIN_EMAIL", "admin@example.com")
os.environ.setdefault("DROIDPULSE_ADMIN_PASSWORD", "senha-teste")
os.environ.setdefault("DROIDPULSE_DB_PATH", str(Path(__file__).with_name("test-droidpulse.db")))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402
import app as api  # noqa: E402

client = TestClient(api.app)
admin = {"X-Admin-Token": os.environ["DROIDPULSE_ADMIN_TOKEN"]}
os.environ["DROIDPULSE_ALLOW_INTERNAL_ADMIN_TOKEN"] = "1"
SUFFIX = uuid.uuid4().hex[:8]


def setup_module():
    api.init_db()


def test_customer_admin_end_to_end(monkeypatch):
    monkeypatch.setenv("PIX_KEY", "chave-pix-de-teste@exemplo.com")
    monkeypatch.setenv("PIX_RECIPIENT_NAME", "Recebedor Teste")
    monkeypatch.setenv("PIX_CITY", "Sao Paulo")
    email = f"e2e-{SUFFIX}@exemplo.com"

    # 1) Cliente cadastra -> admin vê o cadastro.
    registered = client.post(
        "/customer/register",
        json={"email": email, "password": "senha-cliente-1", "accept_terms": True, "accept_privacy": True, "name": "Cliente E2E", "phone": "+55 11 97777-6666"},
    )
    assert registered.status_code == 201, registered.text
    customer_id = registered.json()["customer"]["id"]
    headers = {"Authorization": f"Bearer {registered.json()['access_token']}"}

    admin_customers = client.get("/admin/customers", headers=admin, params={"search": email}).json()["items"]
    assert len(admin_customers) == 1
    assert admin_customers[0]["id"] == customer_id
    assert admin_customers[0]["orders_count"] == 0

    # 2) Cliente pede (contrato do frontend: plan_slug) -> admin vê pendente.
    created = client.post("/customer/orders", headers=headers, json={"plan_slug": "pro", "max_devices": 5})
    assert created.status_code == 201, created.text
    order = created.json()
    assert order["plan_code"] == order["plan_slug"] == "pro"
    assert order["status"] == "pending_payment"
    assert order["payment"]["pix_key"] == "chave-pix-de-teste@exemplo.com"

    seen = client.get(f"/admin/orders/{order['id']}", headers=admin).json()
    assert seen["status"] == "pending_payment"
    assert "***@" in seen["customer_email"]
    overview = client.get("/admin/overview", headers=admin).json()
    assert overview["orders"]["by_status"].get("pending_payment", 0) >= 1
    assert overview["pix_configured"] is True

    # 3) Cliente informa o Pix -> admin vê aguardando aprovação + comprovante.
    reported = client.post(
        f"/customer/orders/{order['id']}/report-payment",
        headers=headers,
        json={"proof_text": "Comprovante Pix E2E 123"},
    )
    assert reported.json()["status"] == "pending_approval"
    pending = client.get("/admin/orders", headers=admin, params={"status": "pending_approval"}).json()["items"]
    mine = next(item for item in pending if item["id"] == order["id"])
    assert mine["payment_proof_text"] == "Comprovante Pix E2E 123"
    assert client.get("/admin/stats", headers=admin).json()["pending_approval_orders"] >= 1

    # 4) Admin aprova -> cliente vê licença/aparelhos/uso na hora.
    approved = client.post(f"/admin/orders/{order['id']}/approve", headers=admin)
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "active"
    license_id = approved.json()["license"]["id"]

    me = client.get("/customer/me", headers=headers).json()
    assert me["subscription"]["status"] == "active"
    assert len(me["licenses"]) == 1 and me["licenses"][0]["status"] == "active"
    assert len(me["devices"]) == 5
    device_id = me["devices"][0]["id"]
    usage = client.get("/customer/usage", headers=headers).json()
    assert usage["plan"]["code"] == "pro" and usage["devices"]["limit"] == 5

    detail = client.get(f"/admin/customers/{customer_id}", headers=admin).json()
    assert detail["customer"]["plan_code"] == "pro"
    assert len(detail["devices"]) == 5 and len(detail["orders"]) == 1

    # 5) Cliente cria tarefa -> admin vê com o dono.
    task = client.post(
        "/customer/tasks", headers=headers,
        json={"device_id": device_id, "task_type": "tiktok_routine", "repetitions": 2},
    )
    assert task.status_code == 201, task.text
    admin_tasks = client.get("/admin/tasks", headers=admin, params={"customer_id": customer_id}).json()["items"]
    assert admin_tasks[0]["id"] == task.json()["id"]
    assert "***@" in admin_tasks[0]["customer_email"]
    assert admin_tasks[0]["status"] == "queued"

    # 6) Cliente abre ticket -> admin vê, responde -> cliente vê e responde.
    ticket = client.post(
        "/customer/support/tickets", headers=headers,
        json={"subject": "Aparelho lento", "message": "O aparelho 1 está lento.", "order_id": order["id"], "device_id": device_id},
    )
    assert ticket.status_code == 201, ticket.text
    ticket_id = ticket.json()["id"]
    assert ticket.json()["status"] == "open"
    assert ticket.json()["messages"][0]["author_type"] == "customer"

    admin_tickets = client.get("/admin/support/tickets", headers=admin, params={"status": "open"}).json()["items"]
    assert any(item["id"] == ticket_id and "***@" in item["customer_email"] for item in admin_tickets)
    assert client.get("/admin/overview", headers=admin).json()["tickets"]["open"] >= 1

    replied = client.post(
        f"/admin/support/tickets/{ticket_id}/messages", headers=admin,
        json={"message": "Estamos verificando o aparelho."},
    )
    assert replied.status_code == 201
    assert replied.json()["status"] == "answered"

    customer_view = client.get(f"/customer/support/tickets/{ticket_id}", headers=headers).json()
    assert customer_view["status"] == "answered"
    assert [m["author_type"] for m in customer_view["messages"]] == ["customer", "admin"]

    follow_up = client.post(
        f"/customer/support/tickets/{ticket_id}/messages", headers=headers,
        json={"message": "Obrigado, aguardando."},
    )
    assert follow_up.json()["status"] == "open"
    closed = client.post(f"/admin/support/tickets/{ticket_id}/close", headers=admin)
    assert closed.json()["status"] == "closed"
    assert client.get(f"/customer/support/tickets/{ticket_id}", headers=headers).json()["status"] == "closed"

    # Isolamento de ticket: outro cliente não enxerga.
    other = client.post(
        "/customer/register",
        json={"email": f"outro-{SUFFIX}@exemplo.com", "password": "senha-outro-1", "accept_terms": True, "accept_privacy": True},
    ).json()
    other_headers = {"Authorization": f"Bearer {other['access_token']}"}
    assert client.get(f"/customer/support/tickets/{ticket_id}", headers=other_headers).status_code == 404
    assert client.get("/customer/support/tickets", headers=other_headers).json()["items"] == []

    # 7) Admin altera proxy/provedor e status do aparelho -> cliente reflete.
    assigned = client.patch(
        f"/admin/devices/{device_id}/assign", headers=admin,
        json={
            "provider": "simulated", "provider_status": "simulated",
            "proxy_protocol": "http", "proxy_host": "proxy.exemplo.com", "proxy_port": 8080,
            "proxy_username": "usuario-proxy", "proxy_status": "configured",
        },
    )
    assert assigned.status_code == 200, assigned.text
    device_view = next(d for d in client.get("/customer/me", headers=headers).json()["devices"] if d["id"] == device_id)
    assert "proxy_host" not in device_view
    assert device_view["proxy_status"] == "configured"
    assert "proxy_username" not in device_view  # credencial não vaza p/ cliente
    assert "proxy_password_encrypted" not in device_view

    admin_devices = client.get("/admin/devices", headers=admin, params={"customer_id": customer_id}).json()["items"]
    assert len(admin_devices) == 5
    assert "***@" in admin_devices[0]["customer_email"]

    disabled = client.patch(f"/admin/devices/{device_id}", headers=admin, json={"status": "disabled"})
    assert disabled.json()["status"] == "disabled"
    device_view = next(d for d in client.get("/customer/me", headers=headers).json()["devices"] if d["id"] == device_id)
    assert device_view["status"] == "disabled"
    blocked = client.post(
        "/customer/tasks", headers=headers,
        json={"device_id": device_id, "task_type": "wait", "seconds": 1},
    )
    assert blocked.status_code == 409
    restored = client.post(f"/admin/devices/{device_id}/status", headers=admin, json={"status": "stopped"})
    assert restored.json()["status"] == "stopped"

    # 8) Admin suspende -> cliente vê suspenso e é bloqueado; reativa/renova -> cliente vê.
    suspended = client.post(f"/admin/orders/{order['id']}/suspend", headers=admin, json={"reason": "teste e2e"})
    assert suspended.json()["status"] == "suspended"
    assert client.get("/customer/usage", headers=headers).json()["subscription"]["status"] == "suspended"
    assert client.get("/customer/me", headers=headers).json()["licenses"][0]["status"] == "suspended"
    blocked = client.post(
        "/customer/tasks", headers=headers,
        json={"device_id": device_id, "task_type": "wait", "seconds": 1},
    )
    assert blocked.status_code == 409
    assert client.post(f"/customer/devices/{device_id}/start", headers=headers).status_code == 409

    before_end = client.get(f"/customer/orders/{order['id']}", headers=headers).json()["current_period_end"]
    renewed = client.post(f"/admin/orders/{order['id']}/renew", headers=admin, json={"days": 30})
    assert renewed.status_code == 200, renewed.text
    assert renewed.json()["status"] == "suspended"  # renovar não dessuspende sozinho
    assert renewed.json()["current_period_end"] > before_end

    reactivated = client.post(f"/admin/orders/{order['id']}/reactivate", headers=admin)
    assert reactivated.json()["status"] == "active"
    usage = client.get("/customer/usage", headers=headers).json()
    assert usage["subscription"]["status"] == "active"
    assert usage["days_remaining"] >= 59
    allowed = client.post(
        "/customer/tasks", headers=headers,
        json={"device_id": device_id, "task_type": "wait", "seconds": 1},
    )
    assert allowed.status_code == 201

    # Licença direto: suspender/reativar pelo admin reflete no pedido do cliente.
    assert client.post(f"/admin/licenses/{license_id}/suspend", headers=admin).json()["status"] == "suspended"
    assert client.get(f"/customer/orders/{order['id']}", headers=headers).json()["status"] == "suspended"
    assert client.post(f"/admin/licenses/{license_id}/activate", headers=admin).json()["status"] == "active"
    assert client.get(f"/customer/orders/{order['id']}", headers=headers).json()["status"] == "active"

    # Auditoria cobre o fluxo inteiro.
    audit = client.get("/admin/audit-log", headers=admin, params={"page_size": 500}).json()["items"]
    actions = {item["action"] for item in audit}
    assert {
        "customer.registered", "order.created", "order.payment_reported", "order.approved",
        "task.created", "ticket.created", "ticket.replied", "device.assigned",
        "device.status_changed", "order.suspended", "order.renewed", "order.reactivated",
    } <= actions


def test_frontend_compat_aliases(monkeypatch):
    monkeypatch.setenv("PIX_KEY", "chave-pix-de-teste@exemplo.com")
    email = f"compat-{SUFFIX}@exemplo.com"
    registered = client.post(
        "/customer/register", json={"email": email, "password": "senha-cliente-1", "accept_terms": True, "accept_privacy": True}
    ).json()
    headers = {"Authorization": f"Bearer {registered['access_token']}"}

    order = client.post("/customer/orders", headers=headers, json={"plan_slug": "starter", "max_devices": 2}).json()
    # notify-payment sem body (como o frontend chama)
    notified = client.post(f"/customer/orders/{order['id']}/notify-payment", headers=headers)
    assert notified.status_code == 200, notified.text
    assert notified.json()["status"] == "pending_approval"

    # Admin recusa -> cliente vê cancelado.
    rejected = client.post(f"/admin/orders/{order['id']}/reject", headers=admin)
    assert rejected.json()["status"] == "cancelled"
    assert client.get(f"/customer/orders/{order['id']}", headers=headers).json()["status"] == "cancelled"

    # PATCH /customer/me atualiza o perfil que o admin enxerga.
    patched = client.patch("/customer/me", headers=headers, json={"name": "Nome Compat"})
    assert patched.status_code == 200
    summary = client.get("/admin/customers", headers=admin, params={"search": email}).json()["items"][0]
    assert summary["name"] == "Nome Compat"

    # Sem token de recuperação inseguro.
    assert client.post(
        "/customer/reset-password", json={"token": "qualquer", "new_password": "nova-senha-1"}
    ).status_code == 501

    # Admin suspende a conta -> cliente perde acesso; reativa -> volta.
    customer_id = registered["customer"]["id"]
    assert client.patch(f"/admin/customers/{customer_id}", headers=admin, json={"status": "suspended"}).status_code == 200
    assert client.get("/customer/me", headers=headers).status_code == 401
    assert client.patch(f"/admin/customers/{customer_id}", headers=admin, json={"status": "active"}).status_code == 200
    # Sessão antiga não ressuscita após suspensão; cliente entra de novo.
    assert client.get("/customer/me", headers=headers).status_code == 401
