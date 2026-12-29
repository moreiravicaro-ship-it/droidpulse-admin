"""Pacote primordial pós-teste: cookie httpOnly+CSRF, rate limit no banco,
retenção, monitoramento, recibo/vencimento, MultiFernet."""
import os, sys, uuid
from datetime import timedelta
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
portal = {"X-DroidPulse-Client": "portal"}
SUFFIX = uuid.uuid4().hex[:8]

def setup_module():
    api.init_db()

def _register_cookie(label):
    email = f"{label}-{SUFFIX}@exemplo.com"
    c = TestClient(api.app)
    r = c.post("/customer/register", headers=portal, json={
        "email": email, "password": "senha-cliente-1",
        "accept_terms": True, "accept_privacy": True})
    assert r.status_code == 201, r.text
    assert "access_token" not in r.json()  # portal: só cookie httpOnly
    assert "dp_customer_session=" in r.headers.get("set-cookie", "")
    assert "httponly" in r.headers["set-cookie"].lower()
    return email, c

def test_cookie_session_and_csrf():
    _email, c = _register_cookie("cookie")
    assert c.get("/customer/me").status_code == 200
    # Mutação só com cookie, sem header do portal: CSRF bloqueia.
    blocked = c.post("/customer/orders", json={"plan_code": "starter"})
    assert blocked.status_code == 403, blocked.text
    ok = c.post("/customer/orders", headers=portal, json={"plan_code": "starter"})
    assert ok.status_code == 201, ok.text
    out = c.post("/customer/logout", headers=portal)
    assert out.status_code == 200
    assert c.get("/customer/me").status_code == 401

def test_admin_cookie_login_sem_mudar_senha():
    c = TestClient(api.app)
    r = c.post("/auth/login", headers=portal, json={
        "email": os.environ["DROIDPULSE_ADMIN_EMAIL"],
        "password": os.environ["DROIDPULSE_ADMIN_PASSWORD"]})
    assert r.status_code == 200, r.text
    assert "access_token" not in r.json()
    assert "dp_admin_session=" in r.headers.get("set-cookie", "")
    assert c.get("/admin/monitoring").status_code == 200

def test_rate_limit_no_banco():
    c = TestClient(api.app)
    email = f"rl-{SUFFIX}@exemplo.com"
    codes = [c.post("/customer/forgot-password", json={"email": email}).status_code for _ in range(7)]
    assert 429 in codes, codes
    with api.db() as conn:
        row = conn.execute("SELECT COUNT(*) AS c FROM rate_limit_hits WHERE bucket = 'forgot-password'").fetchone()
    assert int(row["c"]) >= 5

def test_recibo_e_aviso_vencimento(monkeypatch):
    monkeypatch.setenv("PIX_KEY", "chave-pix-de-teste@exemplo.com")
    _email, c = _register_cookie("recibo")
    order = c.post("/customer/orders", headers=portal, json={"plan_code": "starter"}).json()
    assert order["receipt"] is None
    c.post(f"/customer/orders/{order['id']}/report-payment", headers=portal, json={"proof_text": "pago"})
    approved = client.post(f"/admin/orders/{order['id']}/approve", headers=admin_headers, json={}).json()
    assert approved["receipt"]["receipt_number"] == f"DP-{order['id']:06d}"
    assert approved["receipt"]["supplier"]["name"] == "IVC Informática"
    assert approved["renewal_notice"]["level"] == "ok"
    # Força vencimento em 3 dias: aviso aparece no pedido e no /customer/me.
    with api.db() as conn:
        conn.execute("UPDATE orders SET current_period_end = ? WHERE id = ?",
                     (api.iso(api.now() + timedelta(days=3)), order["id"]))
    detail = c.get(f"/customer/orders/{order['id']}").json()
    assert detail["renewal_notice"]["level"] == "warning"
    assert c.get("/customer/me").json()["notices"]

def test_retencao_e_monitoramento():
    with api.db() as conn:
        conn.execute("INSERT INTO revoked_sessions (jti_hash, expires_at, created_at) VALUES (?, ?, ?)",
                     (f"old-{SUFFIX}", api.iso(api.now() - timedelta(days=1)), api.iso(api.now())))
    result = client.post("/admin/maintenance/retention", headers=admin_headers).json()
    assert result["counts"]["revoked_sessions_expired"] >= 1
    snap = client.get("/admin/monitoring", headers=admin_headers).json()
    assert snap["status"] in {"ok", "attention"} and "queued_tasks" in snap
    check = client.post("/admin/maintenance/check", headers=admin_headers).json()
    assert "monitoring" in check and "due_notices" in check

def test_multifernet_rotacao(monkeypatch):
    from cryptography.fernet import Fernet
    old, new = Fernet.generate_key().decode(), Fernet.generate_key().decode()
    monkeypatch.setenv("DROIDPULSE_SECRET_KEY", old)
    monkeypatch.delenv("DROIDPULSE_SECRET_KEYS", raising=False)
    encrypted = api.encrypt_text("segredo-de-teste")
    assert api.decrypt_text(encrypted) == "segredo-de-teste"
    # Nova chave na frente: decifra o antigo e cifra com a nova.
    monkeypatch.setenv("DROIDPULSE_SECRET_KEYS", f"{new},{old}")
    assert api.decrypt_text(encrypted) == "segredo-de-teste"
    rotated = client.post("/admin/maintenance/rotate-encryption", headers=admin_headers)
    assert rotated.status_code == 200, rotated.text
    assert rotated.json()["keys_configured"] == 2
    # Só com a nova chave, o recifrado continua legível via encrypt/decrypt.
    fresh = api.encrypt_text("outro-segredo")
    monkeypatch.setenv("DROIDPULSE_SECRET_KEYS", new)
    monkeypatch.delenv("DROIDPULSE_SECRET_KEY", raising=False)
    assert api.decrypt_text(fresh) == "outro-segredo"
