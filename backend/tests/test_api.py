import os
import sys
from pathlib import Path

os.environ["DROIDPULSE_ADMIN_TOKEN"] = "test-token"
os.environ["DROIDPULSE_ALLOW_INTERNAL_ADMIN_TOKEN"] = "1"
os.environ["DROIDPULSE_ADMIN_EMAIL"] = "admin@example.com"
os.environ["DROIDPULSE_ADMIN_PASSWORD"] = "senha-teste"
os.environ["DROIDPULSE_DB_PATH"] = str(Path(__file__).with_name("test-droidpulse.db"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402
import app as api  # noqa: E402

client = TestClient(api.app)
headers = {"X-Admin-Token": "test-token"}


def setup_module():
    db_path = Path(os.environ["DROIDPULSE_DB_PATH"])
    if db_path.exists():
        db_path.unlink()
    api.init_db()


def test_health_and_auth():
    assert client.get("/health").status_code == 200
    assert client.get("/admin/stats").status_code == 401
    assert client.get("/admin/stats", headers=headers).status_code == 200


def test_license_devices_and_shifts_flow():
    response = client.post(
        "/admin/create-license",
        headers=headers,
        json={
            "client_email": "cliente@exemplo.com",
            "max_devices": 2,
            "days_valid": 30,
            "city_target": "SaoPaulo",
            "base_lat": -23.55052,
            "base_lon": -46.633308,
        },
    )
    assert response.status_code == 201
    assert response.json()["license_key"].startswith("drp_")

    licenses = client.get("/admin/licenses", headers=headers).json()["items"]
    devices = client.get("/admin/devices", headers=headers).json()["items"]
    assert len(licenses) == 1
    assert len(devices) == 2

    started = client.post("/devices/start-shift", headers=headers, json={"hours": 8})
    assert started.status_code == 201
    assert started.json()["devices_started"] == 2

    rotated = client.post(f"/admin/devices/{devices[0]['id']}/rotate-proxy", headers=headers)
    assert rotated.status_code == 200
    assert rotated.json()["current_proxy_ip"]

    stopped = client.post("/devices/stop-shift", headers=headers, json={"reason": "manual"})
    assert stopped.status_code == 200
    assert stopped.json()["stopped_shifts"] == 2

    shifts = client.get("/admin/shifts", headers=headers).json()["items"]
    assert len(shifts) == 2
    assert all(shift["status"] == "completed" for shift in shifts)

    stats = client.get("/admin/stats", headers=headers).json()
    assert stats["active_licenses"] == 1
    assert stats["total_devices"] == 2
    assert stats["revenue_estimate_monthly"] == 129


def test_email_password_login():
    bad = client.post("/auth/login", json={"email": "admin@example.com", "password": "errada"})
    assert bad.status_code == 401
    ok = client.post("/auth/login", json={"email": "ADMIN@example.com", "password": "senha-teste"})
    assert ok.status_code == 200
    token = ok.json()["access_token"]
    stats = client.get("/admin/stats", headers={"X-Admin-Token": token})
    assert stats.status_code == 200


def _create_license(email="cliente1@exemplo.com", devices=2):
    response = client.post(
        "/admin/create-license",
        headers=headers,
        json={
            "client_email": email,
            "max_devices": devices,
            "days_valid": 30,
            "city_target": "SaoPaulo",
            "base_lat": -23.55052,
            "base_lon": -46.633308,
        },
    )
    assert response.status_code == 201
    return response.json()


def test_customer_activation_isolation_and_simulated_tasks():
    license_one = _create_license("cliente1@exemplo.com", 2)
    license_two = _create_license("cliente2@exemplo.com", 2)

    registered = client.post(
        "/customer/register",
        json={"email": "cliente1@exemplo.com", "password": "senha-cliente-1", "accept_terms": True, "accept_privacy": True, "license_key": license_one["license_key"]},
    )
    assert registered.status_code == 201
    token_one = registered.json()["access_token"]
    customer_headers = {"Authorization": f"Bearer {token_one}"}

    me = client.get("/customer/me", headers=customer_headers)
    assert me.status_code == 200
    assert len(me.json()["licenses"]) == 1
    assert len(me.json()["devices"]) == 2
    assert me.json()["simulated"] is True
    own_device_id = me.json()["devices"][0]["id"]

    # Outro cliente não ativa licença emitida para e-mail diferente.
    other = client.post(
        "/customer/register",
        json={"email": "intruso@exemplo.com", "password": "senha-intruso-1", "accept_terms": True, "accept_privacy": True},
    )
    assert other.status_code == 201
    other_headers = {"Authorization": f"Bearer {other.json()['access_token']}"}
    assert client.post("/customer/activate-license", headers=other_headers, json={"license_key": license_two["license_key"]}).status_code == 422
    assert client.get("/customer/me", headers=other_headers).json()["devices"] == []

    # Isolamento: cliente sem licença não cria tarefa no aparelho alheio.
    forbidden = client.post(
        "/customer/tasks",
        headers=other_headers,
        json={"device_id": own_device_id, "task_type": "tiktok_routine", "repetitions": 2},
    )
    assert forbidden.status_code == 404

    created = client.post(
        "/customer/tasks",
        headers=customer_headers,
        json={"device_id": own_device_id, "task_type": "tiktok_routine", "repetitions": 3},
    )
    assert created.status_code == 201
    assert created.json()["status"] == "queued"
    assert created.json()["simulated"] is True

    assert api.process_next_task() is True
    tasks = client.get("/customer/tasks", headers=customer_headers).json()["items"]
    assert tasks[0]["status"] == "completed"
    assert tasks[0]["result"]["simulated"] is True
    assert "SIMULAÇÃO" in tasks[0]["result"]["message"]

    started = client.post(f"/customer/devices/{own_device_id}/start", headers=customer_headers)
    assert started.status_code == 201
    assert api.process_next_task() is True
    refreshed = client.get("/customer/me", headers=customer_headers).json()
    assert next(d for d in refreshed["devices"] if d["id"] == own_device_id)["status"] == "running"


def test_customer_login_and_install_validation():
    login = client.post("/customer/login", json={"email": "cliente1@exemplo.com", "password": "senha-cliente-1"})
    assert login.status_code == 200
    customer_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    device_id = client.get("/customer/me", headers=customer_headers).json()["devices"][0]["id"]
    bad_package = client.post(
        "/customer/tasks",
        headers=customer_headers,
        json={"device_id": device_id, "task_type": "install_app", "package_name": "pacote invalido"},
    )
    assert bad_package.status_code == 422
