import importlib.util
import os
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

os.environ.setdefault("DROIDPULSE_ADMIN_TOKEN", "test-token")
os.environ["DROIDPULSE_ALLOW_INTERNAL_ADMIN_TOKEN"] = "1"
os.environ.setdefault("DROIDPULSE_ADMIN_EMAIL", "admin@example.com")
os.environ.setdefault("DROIDPULSE_ADMIN_PASSWORD", "senha-teste")
os.environ.setdefault("DROIDPULSE_ENV", "test")
os.environ.setdefault("DROIDPULSE_DB_PATH", str(Path(__file__).with_name("test-droidpulse.db")))

from fastapi.testclient import TestClient  # noqa: E402

import app as api  # noqa: E402
from portability import inventory_report, validate_environment  # noqa: E402

client = TestClient(api.app)
ROOT = Path(__file__).resolve().parents[2]


def load_transfer():
    spec = importlib.util.spec_from_file_location("data_transfer", ROOT / "ops" / "data_transfer.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def production_env():
    return {
        "DROIDPULSE_ENV": "production",
        "DROIDPULSE_STRICT_CONFIG": "1",
        "DATABASE_URL": "postgresql://user:secret@db.example.net:5432/droidpulse?sslmode=require",
        "DROIDPULSE_ADMIN_EMAIL": "admin@droidpulse.com.br",
        "DROIDPULSE_ADMIN_PASSWORD": "senha-longa-de-teste",
        "DROIDPULSE_ADMIN_TOKEN": "internal-token-for-tests-123456",
        "DROIDPULSE_SESSION_SIGNING_KEY": "session-signing-key-for-tests-123456789",
        "DROIDPULSE_SECRET_KEY": "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=",
        "DROIDPULSE_REQUIRE_FIELD_ENCRYPTION": "1",
        "DROIDPULSE_CORS_ORIGINS": "https://app.droidpulse.com.br,https://admin.droidpulse.com.br",
        "DROIDPULSE_PUBLIC_SITE_URL": "https://droidpulse.com.br",
        "DROIDPULSE_PUBLIC_APP_URL": "https://app.droidpulse.com.br",
        "DROIDPULSE_PUBLIC_ADMIN_URL": "https://admin.droidpulse.com.br",
        "DROIDPULSE_PUBLIC_API_URL": "https://api.droidpulse.com.br",
        "DROIDPULSE_PROVIDER": "local",
    }


def test_production_config_contract_is_provider_neutral():
    report = validate_environment(production_env())
    assert report["valid"], report
    assert report["database"] == "postgresql"
    assert report["public_urls"]["DROIDPULSE_PUBLIC_API_URL"] == "https://api.droidpulse.com.br"


def test_config_validation_rejects_unsafe_production_without_leaking_values():
    env = production_env()
    env["DATABASE_URL"] = ""
    env["DROIDPULSE_CORS_ORIGINS"] = "*"
    env["DROIDPULSE_PUBLIC_API_URL"] = "http://api.droidpulse.com.br"
    report = validate_environment(env)
    assert not report["valid"]
    rendered = str(report)
    assert "senha-longa-de-teste" not in rendered
    assert "internal-token-for-tests" not in rendered


def test_public_app_path_uses_its_origin_for_cors():
    env = production_env()
    env["DROIDPULSE_PUBLIC_APP_URL"] = "https://admin.droidpulse.com.br/cliente"
    report = validate_environment(env)
    assert report["valid"], report
    assert not any("URL pública do portal" in warning for warning in report["warnings"])


def test_postgres_cursor_does_not_return_id_for_schema_migrations():
    class FakeRaw:
        def __init__(self):
            self.statement = ""
            self.lastrowid = None

        def execute(self, statement, params):
            self.statement = statement

        def fetchone(self):
            return {"id": 9}

    raw = FakeRaw()
    cursor = api.Cursor(raw, postgres=True)
    cursor.execute("INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)", (1, "base", "now"))
    assert "RETURNING" not in raw.statement
    assert cursor.lastrowid is None

    cursor.execute("INSERT INTO customers (email) VALUES (?)", ("cliente@example.com",))
    assert raw.statement.endswith("RETURNING id")
    assert cursor.lastrowid == 9


def test_inventory_never_contains_values():
    env = production_env()
    rendered = str(inventory_report(env))
    assert "DATABASE_URL" in rendered
    assert "secret@db" not in rendered
    assert env["DROIDPULSE_SECRET_KEY"] not in rendered


def test_health_and_readiness_are_separate():
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["schema_version"] == 1
    ready = client.get("/ready")
    assert ready.status_code in {200, 503}
    body = ready.json()
    assert body["checks"]["database"] is True
    assert body["checks"]["schema"] is True
    assert body["expected_schema_version"] == 1


def test_sqlite_export_import_restore_in_temp_database(tmp_path, monkeypatch):
    transfer = load_transfer()
    source = tmp_path / "source.db"
    target = tmp_path / "target.db"

    # Cria schema/dados mínimos no SQLite de origem.
    monkeypatch.setenv("SOURCE_SQLITE_PATH", str(source))
    monkeypatch.setenv("TARGET_SQLITE_PATH", str(source))
    transfer.ensure_schema("sqlite")
    conn = sqlite3.connect(source)
    conn.execute(
        "INSERT INTO customers (id,email,password_hash,name,status,created_at,updated_at) VALUES (?,?,?,?,?,?,?)",
        (42, "cliente@example.com", "hash", "Cliente", "active", "2026-12-28T00:00:00+00:00", "2026-12-28T00:00:00+00:00"),
    )
    conn.execute(
        "INSERT INTO licenses (id,client_email,license_key,max_devices,status,city_target,base_lat,base_lon,created_at,expires_at,customer_id) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (7, "cliente@example.com", "drp_test", 2, "active", "SaoPaulo", -23.5, -46.6,
         "2026-12-28T00:00:00+00:00", "2027-01-28T00:00:00+00:00", 42),
    )
    conn.execute(
        "INSERT INTO farm_nodes (id,name,status,capacity,max_concurrent,token_hash,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?)",
        (3, "pc-casa", "active", 4, 4, "hmac", "2026-12-28T00:00:00+00:00", "2026-12-28T00:00:00+00:00"),
    )
    conn.commit()
    conn.close()

    bundle = transfer.export_bundle("sqlite")
    transfer.verify_bundle(bundle)
    assert bundle["tables"]["customers"]["count"] == 1
    assert bundle["tables"]["licenses"]["rows"][0]["id"] == 7

    monkeypatch.setenv("TARGET_SQLITE_PATH", str(target))
    counts = transfer.import_bundle("sqlite", bundle, replace=False)
    assert counts["customers"] == 1
    assert counts["licenses"] == 1
    assert counts["farm_nodes"] == 1

    restored = sqlite3.connect(target)
    assert restored.execute("SELECT email FROM customers WHERE id=42").fetchone()[0] == "cliente@example.com"
    assert restored.execute("SELECT license_key FROM licenses WHERE id=7").fetchone()[0] == "drp_test"
    assert restored.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    restored.close()

    # Segunda importação sem --replace deve recusar destino ocupado.
    try:
        transfer.import_bundle("sqlite", bundle, replace=False)
    except SystemExit as exc:
        assert "não está vazio" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("importação em destino ocupado deveria falhar")
