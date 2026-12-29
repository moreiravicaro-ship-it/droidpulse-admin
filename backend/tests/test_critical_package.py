"""Pacote crítico da auditoria: cancelamento ativo, verificação de e-mail
assistida/código, status 2FA e contato público do fornecedor."""
import hashlib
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
SUFFIX = uuid.uuid4().hex[:8]


def setup_module():
    api.init_db()


def _register(label):
    email = f"{label}-{SUFFIX}@exemplo.com"
    response = client.post(
        "/customer/register",
        json={"email": email, "password": "senha-cliente-1", "accept_terms": True, "accept_privacy": True},
    )
    assert response.status_code == 201, response.text
    return email, {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_cancel_active_subscription_at_period_end(monkeypatch):
    monkeypatch.setenv("PIX_KEY", "chave-pix-de-teste@exemplo.com")
    monkeypatch.setenv("PIX_RECIPIENT_NAME", "Recebedor Teste")
    _email, headers = _register("cancelante")
    order = client.post("/customer/orders", headers=headers, json={"plan_code": "starter"}).json()
    client.post(f"/customer/orders/{order['id']}/report-payment", headers=headers, json={"proof_text": "pago"})
    approved = client.post(f"/admin/orders/{order['id']}/approve", headers=admin_headers, json={})
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "active"

    cancelled = client.post(f"/customer/orders/{order['id']}/cancel", headers=headers)
    assert cancelled.status_code == 200, cancelled.text
    body = cancelled.json()
    assert body["status"] == "active"  # acesso até o fim do período pago
    assert body["cancel_at_period_end"] is True
    assert body["cancellation_requested_at"]
    assert "fim do período" in body["message"]

    # Idempotente e visível na listagem do portal.
    again = client.post(f"/customer/orders/{order['id']}/cancel", headers=headers)
    assert again.status_code == 200 and again.json()["cancel_at_period_end"] is True
    listed = client.get("/customer/orders", headers=headers).json()["items"]
    assert listed[0]["cancel_at_period_end"] is True


def test_email_verification_assisted_and_admin_marks_verified(monkeypatch):
    for name in ("SMTP_HOST", "DROIDPULSE_SMTP_HOST"):
        monkeypatch.delenv(name, raising=False)
    _email, headers = _register("verificando")
    profile = client.get("/customer/profile", headers=headers).json()["customer"]
    assert profile["email_verified"] is False

    request = client.post("/customer/email-verification/request", headers=headers)
    assert request.status_code == 200, request.text
    assert request.json()["delivery"] == "assisted"
    assert request.json()["support"]["email"] == "ivcinformatica2026@gmail.com"
    assert request.json()["support"]["whatsapp"] == "5511950299838"

    verified = client.post(f"/admin/customers/{profile['id']}/verify-email", headers=admin_headers)
    assert verified.status_code == 200 and verified.json()["email_verified"] is True
    profile = client.get("/customer/profile", headers=headers).json()["customer"]
    assert profile["email_verified"] is True


def test_email_verification_code_confirm():
    _email, headers = _register("codigo")
    profile = client.get("/customer/profile", headers=headers).json()["customer"]
    client.post("/customer/email-verification/request", headers=headers)
    # Simula o código que teria ido por e-mail (hash gravado no banco).
    code = "123456"
    code_hash = hashlib.sha256(f"{profile['id']}:{code}".encode()).hexdigest()
    with api.db() as conn:
        conn.execute(
            "UPDATE customers SET email_verification_code_hash = ? WHERE id = ?",
            (code_hash, profile["id"]),
        )
    wrong = client.post("/customer/email-verification/confirm", headers=headers, json={"code": "000000"})
    assert wrong.status_code == 401
    ok = client.post("/customer/email-verification/confirm", headers=headers, json={"code": code})
    assert ok.status_code == 200 and ok.json()["email_verified"] is True


def test_2fa_status_endpoints():
    _email, headers = _register("doisfatores")
    status = client.get("/customer/2fa/status", headers=headers)
    assert status.status_code == 200
    assert status.json() == {"totp_enabled": False, "email_verified": False}
    admin_status = client.get("/admin/2fa/status", headers=admin_headers)
    assert admin_status.status_code == 200
    assert "totp_enabled" in admin_status.json()
    assert client.get("/admin/2fa/status").status_code in (401, 403)
