import os
import secrets
import time

os.environ.setdefault("DROIDPULSE_ADMIN_TOKEN", "test-token")
os.environ["DROIDPULSE_ALLOW_INTERNAL_ADMIN_TOKEN"] = "1"
os.environ.setdefault("DROIDPULSE_ADMIN_EMAIL", "admin@example.com")
os.environ.setdefault("DROIDPULSE_ADMIN_PASSWORD", "senha-teste")
os.environ.setdefault("DROIDPULSE_ENV", "test")
# Fernet key de teste (não é segredo real)
os.environ.setdefault("DROIDPULSE_SECRET_KEY", "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=")

from fastapi.testclient import TestClient  # noqa: E402

import app as api  # noqa: E402
from providers import ProviderError, validate_public_https_url  # noqa: E402

client = TestClient(api.app)
SUFFIX = secrets.token_hex(4)
ADMIN = {"X-Admin-Token": os.environ["DROIDPULSE_ADMIN_TOKEN"]}


def register(label: str):
    email = f"{label}-{SUFFIX}@exemplo.com"
    response = client.post(
        "/customer/register",
        json={
            "email": email,
            "password": "senha-cliente-1",
            "name": "Cliente Seguro",
            "phone": "+55 11 97777-6666",
            "accept_terms": True,
            "accept_privacy": True,
        },
    )
    assert response.status_code == 201, response.text
    return email, {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_security_headers_docs_and_payload_limit():
    response = client.get("/health")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
    assert client.get("/docs").status_code == 404
    big = client.post("/customer/login", content=b"x" * (api.MAX_BODY_BYTES + 1), headers={"Content-Type": "application/json"})
    assert big.status_code == 413


def test_register_enumeration_and_weak_password():
    email, _headers = register("enum")
    again = client.post(
        "/customer/register",
        json={"email": email, "password": "senha-cliente-1", "accept_terms": True, "accept_privacy": True},
    )
    assert again.status_code == 202
    assert "access_token" not in again.json()
    weak = client.post(
        "/customer/register",
        json={"email": f"fraco-{SUFFIX}@exemplo.com", "password": "abcdefghij", "accept_terms": True, "accept_privacy": True},
    )
    assert weak.status_code == 422


def test_rate_limit_and_lockout():
    email = f"lock-{SUFFIX}@exemplo.com"
    for _ in range(5):
        assert client.post("/customer/login", json={"email": email, "password": "errada-123"}).status_code == 401
    blocked = client.post("/customer/login", json={"email": email, "password": "errada-123"})
    assert blocked.status_code == 429
    assert blocked.headers.get("retry-after")


def test_customer_isolation_export_and_delete():
    _email, headers = register("dono")
    _other, other_headers = register("vizinho")
    order = client.post("/customer/orders", headers=headers, json={"plan_code": "starter"})
    assert order.status_code == 201, order.text
    order_id = order.json()["id"]
    assert client.get(f"/customer/orders/{order_id}", headers=other_headers).status_code == 404
    exported = client.get("/customer/data-export", headers=headers)
    assert exported.status_code == 200
    assert exported.json()["customer"]["email"].endswith("@exemplo.com")
    deleted = client.request(
        "DELETE", "/customer/account", headers=headers,
        json={"password": "senha-cliente-1", "confirm": "EXCLUIR"},
    )
    assert deleted.status_code == 200, deleted.text
    assert client.get("/customer/me", headers=headers).status_code == 401


def test_ssrf_url_validation():
    for url in [
        "http://example.com/app.apk",
        "https://localhost/app.apk",
        "https://127.0.0.1/app.apk",
        "https://user:pass@example.com/app.apk",
        "https://example.com:8443/app.apk",
    ]:
        try:
            validate_public_https_url(url)
        except ProviderError:
            pass
        else:
            raise AssertionError(f"URL insegura aceita: {url}")


def test_customer_2fa_flow_and_logout_revocation():
    email, headers = register("totp")
    setup = client.post("/customer/2fa/setup", headers=headers)
    assert setup.status_code == 200, setup.text
    secret = setup.json()["secret"]
    code = api.totp_code(secret, int(time.time()))
    confirm = client.post(
        "/customer/2fa/confirm", headers=headers,
        json={"code": code, "password": "senha-cliente-1"},
    )
    assert confirm.status_code == 200, confirm.text
    assert len(confirm.json()["recovery_codes"]) == 8
    # Sessão anterior foi revogada pela troca de token_version.
    assert client.get("/customer/me", headers=headers).status_code == 401
    no_code = client.post("/customer/login", json={"email": email, "password": "senha-cliente-1"})
    assert no_code.status_code == 401
    login = client.post(
        "/customer/login",
        json={"email": email, "password": "senha-cliente-1", "totp_code": api.totp_code(secret, int(time.time()))},
    )
    assert login.status_code == 200, login.text
    new_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    assert client.post("/customer/logout", headers=new_headers).status_code == 200
    assert client.get("/customer/me", headers=new_headers).status_code == 401


def test_admin_requires_session_not_raw_token_by_default(monkeypatch):
    monkeypatch.setattr(api, "ALLOW_INTERNAL_ADMIN_TOKEN", False)
    assert client.get("/admin/stats", headers=ADMIN).status_code == 401
