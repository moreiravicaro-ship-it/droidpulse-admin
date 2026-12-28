import os
import sys
from pathlib import Path

os.environ["DROIDPULSE_ADMIN_TOKEN"] = "test-token"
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
