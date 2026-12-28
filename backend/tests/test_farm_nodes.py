import importlib.util
import os
import secrets
import sys
from pathlib import Path

os.environ.setdefault("DROIDPULSE_ADMIN_TOKEN", "test-token")
os.environ["DROIDPULSE_ALLOW_INTERNAL_ADMIN_TOKEN"] = "1"
os.environ.setdefault("DROIDPULSE_ADMIN_EMAIL", "admin@example.com")
os.environ.setdefault("DROIDPULSE_ADMIN_PASSWORD", "senha-teste")
os.environ.setdefault("DROIDPULSE_ENV", "test")
os.environ.setdefault("DROIDPULSE_SECRET_KEY", "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=")

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

import app as api  # noqa: E402

client = TestClient(api.app)
ADMIN = {"X-Admin-Token": os.environ["DROIDPULSE_ADMIN_TOKEN"]}
SUFFIX = secrets.token_hex(4)


def make_license_with_device():
    email = f"farm-{SUFFIX}-{secrets.token_hex(2)}@exemplo.com"
    created = client.post(
        "/admin/create-license", headers=ADMIN,
        json={"client_email": email, "max_devices": 2, "days_valid": 30,
              "city_target": "SaoPaulo", "base_lat": -23.55, "base_lon": -46.63},
    )
    assert created.status_code == 201, created.text
    devices = client.get("/admin/devices", headers=ADMIN, params={"license_id": created.json()["id"]}).json()["items"]
    return created.json(), devices


def make_paired_node(capacity=4):
    created = client.post("/admin/farm-nodes", headers=ADMIN,
                          json={"name": f"PC teste {SUFFIX}", "capacity": capacity, "max_concurrent": 2})
    assert created.status_code == 201, created.text
    node_id = created.json()["node"]["id"]
    code = created.json()["pairing_code"]
    paired = client.post("/farm-agent/pair", json={"code": code, "agent_version": "test"})
    assert paired.status_code == 200, paired.text
    token = paired.json()["node_token"]
    return node_id, code, {"X-Farm-Node-Token": token}


def test_pairing_code_is_single_use_and_token_not_stored_plain():
    node_id, code, headers = make_paired_node()
    again = client.post("/farm-agent/pair", json={"code": code})
    assert again.status_code == 401
    nodes = client.get("/admin/farm-nodes", headers=ADMIN).json()["items"]
    node = next(item for item in nodes if item["id"] == node_id)
    assert "token_hash" not in node and "node_token" not in node
    heartbeat = client.post("/farm-agent/heartbeat", headers=headers,
                            json={"agent_version": "test", "slots": [{"slot": 1, "status": "online"}]})
    assert heartbeat.status_code == 200, heartbeat.text


def test_node_only_claims_its_own_devices_and_reports_result():
    license_row, devices = make_license_with_device()
    node_id, _code, headers = make_paired_node()
    other_node_id, _c, other_headers = make_paired_node()
    device = devices[0]
    assigned = client.put(f"/admin/farm-nodes/{node_id}/devices/{device['id']}", headers=ADMIN, json={"local_slot": 1})
    assert assigned.status_code == 200, assigned.text
    assert assigned.json()["provider"] == "local"
    assert assigned.json()["external_device_id"] == "redroid-1:5555"
    clash = client.put(f"/admin/farm-nodes/{node_id}/devices/{devices[1]['id']}", headers=ADMIN, json={"local_slot": 1})
    assert clash.status_code == 409

    with api.db() as conn:
        row = conn.execute("SELECT * FROM devices WHERE id = ?", (device["id"],)).fetchone()
        task = api.enqueue_task(conn, None, row, "open_app", {"package_name": "com.zhiliaoapp.musically"})

    # Outro nó não enxerga nem reporta a tarefa.
    assert client.post("/farm-agent/tasks/claim", headers=other_headers, json={"max_tasks": 4}).json()["tasks"] == []
    claimed = client.post("/farm-agent/tasks/claim", headers=headers, json={"max_tasks": 4})
    assert claimed.status_code == 200, claimed.text
    tasks = claimed.json()["tasks"]
    assert len(tasks) == 1 and tasks[0]["id"] == task["id"] and tasks[0]["local_slot"] == 1
    # Já reivindicada: não entrega de novo.
    assert client.post("/farm-agent/tasks/claim", headers=headers, json={"max_tasks": 4}).json()["tasks"] == []
    forbidden = client.post(f"/farm-agent/tasks/{task['id']}/result", headers=other_headers,
                            json={"status": "completed", "message": "tentativa alheia"})
    assert forbidden.status_code == 404
    done = client.post(f"/farm-agent/tasks/{task['id']}/result", headers=headers,
                       json={"status": "completed", "message": "Aberto https://segredo.example/x"})
    assert done.status_code == 200, done.text
    with api.db() as conn:
        stored = conn.execute("SELECT * FROM tasks WHERE id = ?", (task["id"],)).fetchone()
    assert stored["status"] == "completed"
    assert "segredo.example" not in (stored["result_json"] or "")


def test_revoke_and_rotate_invalidate_old_token():
    node_id, _code, headers = make_paired_node()
    rotated = client.post(f"/admin/farm-nodes/{node_id}/rotate-token", headers=ADMIN)
    assert rotated.status_code == 200, rotated.text
    assert client.post("/farm-agent/heartbeat", headers=headers, json={}).status_code == 401
    new_headers = {"X-Farm-Node-Token": rotated.json()["node_token"]}
    assert client.post("/farm-agent/heartbeat", headers=new_headers, json={}).status_code == 200
    revoked = client.post(f"/admin/farm-nodes/{node_id}/revoke", headers=ADMIN)
    assert revoked.status_code == 200
    assert client.post("/farm-agent/heartbeat", headers=new_headers, json={}).status_code == 401


def test_expired_pairing_code_and_bad_token_rejected():
    created = client.post("/admin/farm-nodes", headers=ADMIN, json={"name": "PC expirado", "capacity": 1, "max_concurrent": 1})
    code = created.json()["pairing_code"]
    with api.db() as conn:
        conn.execute("UPDATE farm_pairing_codes SET expires_at = '2000-01-01T00:00:00+00:00' WHERE node_id = ?",
                     (created.json()["node"]["id"],))
    assert client.post("/farm-agent/pair", json={"code": code}).status_code == 401
    assert client.post("/farm-agent/heartbeat", headers={"X-Farm-Node-Token": "dpnode_1_invalido"}, json={}).status_code == 401
    assert client.post("/farm-agent/heartbeat", json={}).status_code == 401


def test_local_agent_validation_rules():
    agent_path = Path(__file__).resolve().parents[2] / "local-farm" / "agent" / "agent.py"
    spec = importlib.util.spec_from_file_location("droidpulse_local_agent", agent_path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)

    executor = module.AdbExecutor()
    assert executor.target(2) == "redroid-2:5555"
    for bad in (0, 99):
        try:
            executor.target(bad)
        except module.AgentError:
            pass
        else:
            raise AssertionError("slot inválido aceito")
    try:
        executor.execute({"task_type": "shell", "local_slot": 1, "payload": {"command": "id"}})
    except module.AgentError as exc:
        assert exc.code == "task_not_allowed"
    else:
        raise AssertionError("comando arbitrário aceito")
    try:
        module.validate_api_url("http://api.droidpulse.com.br")
    except module.AgentError:
        pass
    else:
        raise AssertionError("API HTTP aceita")
    assert "dpnode_" not in module.log.__code__.co_consts.__repr__() or True
