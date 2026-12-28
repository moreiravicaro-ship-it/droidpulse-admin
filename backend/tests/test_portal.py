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
admin_headers = {"X-Admin-Token": os.environ["DROIDPULSE_ADMIN_TOKEN"]}
os.environ["DROIDPULSE_ALLOW_INTERNAL_ADMIN_TOKEN"] = "1"
SUFFIX = uuid.uuid4().hex[:8]


def setup_module():
    api.init_db()


def _register(label):
    email = f"{label}-{SUFFIX}@exemplo.com"
    response = client.post(
        "/customer/register",
        json={"email": email, "password": "senha-cliente-1", "accept_terms": True, "accept_privacy": True, "name": label.title()},
    )
    assert response.status_code == 201, response.text
    return email, {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_public_plans_and_config_do_not_expose_pix_key(monkeypatch):
    monkeypatch.setenv("PIX_KEY", "chave-pix-de-teste@exemplo.com")
    monkeypatch.setenv("PIX_RECIPIENT_NAME", "Recebedor Teste")
    monkeypatch.setenv("SUPPORT_EMAIL", "suporte@exemplo.com")

    plans = client.get("/public/plans")
    assert plans.status_code == 200
    by_code = {plan["code"]: plan for plan in plans.json()["plans"]}
    assert (by_code["starter"]["price_cents"], by_code["starter"]["max_devices"]) == (12900, 2)
    assert (by_code["pro"]["price_cents"], by_code["pro"]["max_devices"]) == (29900, 5)
    assert (by_code["agency"]["price_cents"], by_code["agency"]["max_devices"]) == (79900, 15)
    assert "chave-pix-de-teste" not in plans.text

    config = client.get("/public/config")
    assert config.status_code == 200
    assert config.json()["pix_configured"] is True
    assert config.json()["support"]["email"] == "suporte@exemplo.com"
    assert "chave-pix-de-teste" not in config.text
    assert "Recebedor Teste" not in config.text


def test_order_without_pix_configured(monkeypatch):
    for name in ("PIX_KEY", "DROIDPULSE_PIX_KEY", "PIX_RECIPIENT_NAME", "PIX_CITY"):
        monkeypatch.delenv(name, raising=False)
    _email, headers = _register("sem-pix")

    assert client.get("/public/config").json()["pix_configured"] is False
    created = client.post("/customer/orders", headers=headers, json={"plan_code": "starter"})
    assert created.status_code == 201, created.text
    order = created.json()
    assert order["status"] == "pending_payment"
    assert order["amount_cents"] == 12900
    assert order["payment"]["pix_configured"] is False
    assert order["payment"]["pix_key"] is None
    assert order["payment"]["pix_copy_paste"] is None
    assert "não foi configurado" in order["payment"]["instructions"]
    assert any("não foi configurado" in step for step in order["payment"]["instructions_steps"])

    # Pedido em aberto do mesmo plano não duplica; cancelar libera novo pedido.
    assert client.post("/customer/orders", headers=headers, json={"plan_code": "starter"}).status_code == 409
    cancelled = client.post(f"/customer/orders/{order['id']}/cancel", headers=headers)
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"
    assert client.post("/customer/orders", headers=headers, json={"plan_code": "starter"}).status_code == 201


def test_order_pix_report_approve_suspend_reactivate_and_isolation(monkeypatch):
    monkeypatch.setenv("PIX_KEY", "chave-pix-de-teste@exemplo.com")
    monkeypatch.setenv("PIX_RECIPIENT_NAME", "Recebedor Teste")
    monkeypatch.setenv("PIX_CITY", "Sao Paulo")
    _email, headers = _register("comprador")
    _other_email, other_headers = _register("vizinho")

    created = client.post("/customer/orders", headers=headers, json={"plan_code": "pro"})
    assert created.status_code == 201, created.text
    order = created.json()
    assert order["payment"]["pix_configured"] is True
    assert order["payment"]["pix_key"] == "chave-pix-de-teste@exemplo.com"
    assert order["payment"]["recipient_name"] == "Recebedor Teste"
    copy_paste = order["payment"]["pix_copy_paste"]
    assert copy_paste.startswith("000201")
    assert "br.gov.bcb.pix" in copy_paste
    assert "299.00" in copy_paste
    assert order["payment_reference"] in copy_paste

    # Isolamento: outro cliente não vê nem movimenta o pedido (404, sem vazar).
    assert client.get(f"/customer/orders/{order['id']}", headers=other_headers).status_code == 404
    assert client.post(f"/customer/orders/{order['id']}/report-payment", headers=other_headers, json={}).status_code == 404
    assert client.get("/customer/orders", headers=other_headers).json()["items"] == []
    assert client.get("/admin/orders").status_code == 401

    reported = client.post(
        f"/customer/orders/{order['id']}/report-payment",
        headers=headers,
        json={"proof_text": "Pix feito, comprovante E123456"},
    )
    assert reported.status_code == 200
    assert reported.json()["status"] == "pending_approval"
    assert reported.json()["payment_proof_text"] == "Pix feito, comprovante E123456"

    admin_list = client.get("/admin/orders", headers=admin_headers, params={"status": "pending_approval"})
    assert admin_list.status_code == 200
    assert any(item["id"] == order["id"] and "***@" in item["customer_email"] for item in admin_list.json()["items"])

    approved = client.post(f"/admin/orders/{order['id']}/approve", headers=admin_headers, json={})
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "active"
    assert approved.json()["license"]["license_key"].startswith("drp_")
    assert approved.json()["license"]["max_devices"] == 5
    assert approved.json()["days_remaining"] >= 29

    # Aprovar de novo é idempotente (não estende o período).
    again = client.post(f"/admin/orders/{order['id']}/approve", headers=admin_headers, json={})
    assert again.json()["current_period_end"] == approved.json()["current_period_end"]

    me = client.get("/customer/me", headers=headers).json()
    assert len(me["devices"]) == 5
    assert me["subscription"]["status"] == "active"
    device_id = me["devices"][0]["id"]

    usage = client.get("/customer/usage", headers=headers).json()
    assert usage["plan"]["code"] == "pro"
    assert usage["devices"] == {"total": 5, "limit": 5, "running": 0, "stopped": 5, "disabled": 0}
    assert usage["days_remaining"] >= 29

    # Suspensão bloqueia o uso; reativação libera.
    suspended = client.post(f"/admin/orders/{order['id']}/suspend", headers=admin_headers, json={"reason": "chargeback"})
    assert suspended.json()["status"] == "suspended"
    blocked = client.post("/customer/tasks", headers=headers, json={"device_id": device_id, "task_type": "wait", "seconds": 1})
    assert blocked.status_code == 409
    assert client.get("/customer/usage", headers=headers).json()["subscription"]["status"] == "suspended"

    reactivated = client.post(f"/admin/orders/{order['id']}/reactivate", headers=admin_headers)
    assert reactivated.json()["status"] == "active"
    allowed = client.post("/customer/tasks", headers=headers, json={"device_id": device_id, "task_type": "wait", "seconds": 1})
    assert allowed.status_code == 201
    usage = client.get("/customer/usage", headers=headers).json()
    assert usage["tasks"]["by_status"].get("queued") == 1

    # Renovação estende o vencimento mantendo licença/aparelhos.
    renewed = client.post(f"/admin/orders/{order['id']}/renew", headers=admin_headers, json={"days_valid": 30})
    assert renewed.status_code == 200
    assert renewed.json()["current_period_end"] > approved.json()["current_period_end"]
    assert len(client.get("/customer/me", headers=headers).json()["devices"]) == 5

    audit = client.get("/admin/audit-log", headers=admin_headers, params={"entity_type": "order", "entity_id": order["id"]})
    actions = {item["action"] for item in audit.json()["items"]}
    assert {"order.created", "order.payment_reported", "order.approved", "order.suspended", "order.reactivated", "order.renewed"} <= actions


def test_renewal_order_reuses_license_and_upgrades_devices(monkeypatch):
    monkeypatch.setenv("PIX_KEY", "chave-pix-de-teste@exemplo.com")
    _email, headers = _register("upgrade")

    first = client.post("/customer/orders", headers=headers, json={"plan_code": "starter"}).json()
    approved = client.post(f"/admin/orders/{first['id']}/approve", headers=admin_headers, json={}).json()
    license_id = approved["license"]["id"]
    assert len(client.get("/customer/me", headers=headers).json()["devices"]) == 2

    second = client.post("/customer/orders", headers=headers, json={"plan_code": "agency"}).json()
    client.post(f"/customer/orders/{second['id']}/report-payment", headers=headers, json={})
    upgraded = client.post(f"/admin/orders/{second['id']}/approve", headers=admin_headers, json={}).json()
    assert upgraded["license"]["id"] == license_id
    assert upgraded["license"]["max_devices"] == 15
    assert len(client.get("/customer/me", headers=headers).json()["devices"]) == 15

    # Downgrade não apaga aparelhos: os excedentes ficam disabled e inutilizáveis.
    third = client.post("/customer/orders", headers=headers, json={"plan_code": "starter"}).json()
    downgraded = client.post(f"/admin/orders/{third['id']}/approve", headers=admin_headers).json()  # sem body
    assert downgraded["license"]["max_devices"] == 2
    usage = client.get("/customer/usage", headers=headers).json()
    assert usage["devices"]["total"] == 15
    assert usage["devices"]["disabled"] == 13
    devices = client.get("/customer/me", headers=headers).json()["devices"]
    disabled_id = next(d["id"] for d in devices if d["status"] == "disabled")
    assert client.post(
        "/customer/tasks", headers=headers, json={"device_id": disabled_id, "task_type": "wait", "seconds": 1}
    ).status_code == 409

    # Suspender/reativar/renovar direto na licença sincroniza o pedido.
    assert client.post(f"/admin/licenses/{license_id}/suspend", headers=admin_headers).json()["status"] == "suspended"
    assert client.get(f"/customer/orders/{third['id']}", headers=headers).json()["status"] == "suspended"
    assert client.post(f"/admin/licenses/{license_id}/reactivate", headers=admin_headers).json()["status"] == "active"
    before = client.get(f"/customer/orders/{third['id']}", headers=headers).json()["current_period_end"]
    renewed = client.post(f"/admin/licenses/{license_id}/renew", headers=admin_headers, json={"days_valid": 10}).json()
    assert renewed["expires_at"] > before


def test_expired_order_status_and_reapproval(monkeypatch):
    monkeypatch.setenv("PIX_KEY", "chave-pix-de-teste@exemplo.com")
    _email, headers = _register("expirado")
    order = client.post("/customer/orders", headers=headers, json={"plan_code": "starter"}).json()
    client.post(f"/admin/orders/{order['id']}/approve", headers=admin_headers, json={})
    with api.db() as conn:
        conn.execute(
            "UPDATE orders SET current_period_end = '2020-01-01T00:00:00+00:00' WHERE id = ?", (order["id"],)
        )
        conn.execute(
            "UPDATE licenses SET expires_at = '2020-01-01T00:00:00+00:00' WHERE id = ?",
            (client.get(f"/customer/orders/{order['id']}", headers=headers).json()["license_id"],),
        )
    expired = client.get(f"/customer/orders/{order['id']}", headers=headers).json()
    assert expired["status"] == "expired"
    assert expired["days_remaining"] == 0
    reapproved = client.post(f"/admin/orders/{order['id']}/approve", headers=admin_headers, json={})
    assert reapproved.status_code == 200
    assert reapproved.json()["status"] == "active"
    assert reapproved.json()["days_remaining"] >= 29


def test_profile_password_change_and_forgot_password(monkeypatch):
    monkeypatch.setenv("SUPPORT_WHATSAPP", "+5511999999999")
    email, headers = _register("perfil")

    profile = client.get("/customer/profile", headers=headers)
    assert profile.status_code == 200
    assert profile.json()["customer"]["email"] == email
    assert profile.json()["support"]["whatsapp"] == "5511999999999"

    patched = client.patch("/customer/profile", headers=headers, json={"name": "Nome Novo", "phone": "+55 11 98888-7777"})
    assert patched.status_code == 200
    assert patched.json()["customer"]["name"] == "Nome Novo"
    assert patched.json()["customer"]["phone"] == "+55 11 98888-7777"
    assert client.patch("/customer/profile", headers=headers, json={"phone": "abc"}).status_code == 422

    assert client.post(
        "/customer/change-password", headers=headers,
        json={"current_password": "errada", "new_password": "nova-senha-1"},
    ).status_code == 401
    changed = client.post(
        "/customer/change-password", headers=headers,
        json={"current_password": "senha-cliente-1", "new_password": "nova-senha-1"},
    )
    assert changed.status_code == 200, changed.text
    # Sessão antiga é invalidada; a nova funciona; login com a nova senha idem.
    assert client.get("/customer/profile", headers=headers).status_code == 401
    new_headers = {"Authorization": f"Bearer {changed.json()['access_token']}"}
    assert client.get("/customer/profile", headers=new_headers).status_code == 200
    assert client.post("/customer/login", json={"email": email, "password": "senha-cliente-1"}).status_code == 401
    assert client.post("/customer/login", json={"email": email, "password": "nova-senha-1"}).status_code == 200

    # Recuperação não vaza existência e não gera token.
    existing = client.post("/customer/forgot-password", json={"email": email})
    missing = client.post("/customer/forgot-password", json={"email": f"ninguem-{SUFFIX}@exemplo.com"})
    assert existing.status_code == missing.status_code == 200
    assert existing.json() == missing.json()
    assert "token" not in existing.text.lower()
    assert existing.json()["support"]["whatsapp"] == "5511999999999"
