import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import threading
import time
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, EmailStr, Field

try:
    from providers import ProviderError, TIKTOK_PACKAGE, get_provider, validate_package
except ImportError:  # pragma: no cover - execução como pacote
    from backend.providers import ProviderError, TIKTOK_PACKAGE, get_provider, validate_package

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = Path(os.getenv("DROIDPULSE_DB_PATH", BASE_DIR / "droidpulse.db"))
DATABASE_URL = (os.getenv("DATABASE_URL") or os.getenv("DROIDPULSE_DATABASE_URL") or "").strip()
IS_POSTGRES = DATABASE_URL.startswith(("postgres://", "postgresql://"))
ADMIN_TOKEN = os.getenv("DROIDPULSE_ADMIN_TOKEN", "").strip()
if not ADMIN_TOKEN:
    raise RuntimeError("Defina DROIDPULSE_ADMIN_TOKEN antes de iniciar a API")
ADMIN_EMAIL = os.getenv("DROIDPULSE_ADMIN_EMAIL", "").strip().lower()
ADMIN_PASSWORD = os.getenv("DROIDPULSE_ADMIN_PASSWORD", "")
CORS_ORIGINS = [o.strip() for o in os.getenv("DROIDPULSE_CORS_ORIGINS", "http://localhost:3000").split(",") if o.strip()]
PROVIDER_MODE = os.getenv("DROIDPULSE_PROVIDER", "simulated").strip().lower()
INLINE_WORKER = os.getenv("DROIDPULSE_INLINE_WORKER", "1").strip().lower() in {"1", "true", "yes"}
TASK_TYPES = {"install_app", "open_app", "swipe", "tap", "wait", "tiktok_routine", "device_start", "device_stop"}


def now() -> datetime:
    return datetime.now(timezone.utc)


def iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def parse_dt(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


class Cursor:
    """Adaptador mínimo para o mesmo SQL rodar em SQLite e PostgreSQL."""

    def __init__(self, raw: Any, postgres: bool):
        self.raw = raw
        self.postgres = postgres
        self.lastrowid: int | None = None
        self._rows: list[dict] | None = None

    def execute(self, sql: str, params: tuple = ()) -> "Cursor":
        statement = sql.strip()
        if self.postgres:
            statement = statement.replace("?", "%s")
            if statement.upper().startswith("INSERT INTO") and "RETURNING" not in statement.upper():
                statement += " RETURNING id"
        self.raw.execute(statement, params)
        self._rows = None
        if self.postgres and statement.upper().startswith("INSERT INTO"):
            row = self.raw.fetchone()
            self.lastrowid = int(row["id"]) if row else None
            self._rows = []
        else:
            self.lastrowid = getattr(self.raw, "lastrowid", None)
        return self

    def executescript(self, script: str) -> None:
        for statement in [s.strip() for s in script.split(";") if s.strip()]:
            self.execute(statement)

    def fetchone(self) -> dict | None:
        if self._rows is not None:
            return self._rows[0] if self._rows else None
        row = self.raw.fetchone()
        return dict(row) if row is not None else None

    def fetchall(self) -> list[dict]:
        if self._rows is not None:
            return self._rows
        return [dict(row) for row in self.raw.fetchall()]

    @property
    def rowcount(self) -> int:
        return int(self.raw.rowcount or 0)


class Connection:
    def __init__(self, raw: Any, postgres: bool):
        self.raw = raw
        self.postgres = postgres

    def execute(self, sql: str, params: tuple = ()) -> Cursor:
        cursor = self.raw.cursor()
        if not self.postgres:
            cursor.row_factory = sqlite3.Row
        return Cursor(cursor, self.postgres).execute(sql, params)

    def executescript(self, script: str) -> None:
        cursor = self.raw.cursor()
        if not self.postgres:
            cursor.row_factory = sqlite3.Row
        Cursor(cursor, self.postgres).executescript(script)


@contextmanager
def db():
    if IS_POSTGRES:
        try:
            import psycopg
            from psycopg.rows import dict_row
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError("Instale psycopg[binary] para usar DATABASE_URL PostgreSQL") from exc
        raw = psycopg.connect(DATABASE_URL, row_factory=dict_row)
        try:
            yield Connection(raw, True)
            raw.commit()
        except Exception:
            raw.rollback()
            raise
        finally:
            raw.close()
    else:
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        raw = sqlite3.connect(DB_PATH, timeout=30)
        raw.row_factory = sqlite3.Row
        raw.execute("PRAGMA foreign_keys = ON")
        raw.execute("PRAGMA journal_mode = WAL")
        try:
            yield Connection(raw, False)
            raw.commit()
        except Exception:
            raw.rollback()
            raise
        finally:
            raw.close()


def _columns(conn: Connection, table: str) -> set[str]:
    if IS_POSTGRES:
        rows = conn.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_name = ?", (table,)
        ).fetchall()
        return {row["column_name"] for row in rows}
    return {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def _add_column(conn: Connection, table: str, column: str, definition: str) -> None:
    if column not in _columns(conn, table):
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def init_db() -> None:
    pk = "BIGSERIAL PRIMARY KEY" if IS_POSTGRES else "INTEGER PRIMARY KEY AUTOINCREMENT"
    real = "DOUBLE PRECISION" if IS_POSTGRES else "REAL"
    with db() as conn:
        conn.executescript(
            f"""
            CREATE TABLE IF NOT EXISTS customers (
                id {pk},
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                name TEXT,
                status TEXT NOT NULL DEFAULT 'active',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS licenses (
                id {pk},
                client_email TEXT NOT NULL,
                license_key TEXT NOT NULL UNIQUE,
                max_devices INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'active',
                city_target TEXT NOT NULL,
                base_lat {real} NOT NULL,
                base_lon {real} NOT NULL,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                customer_id INTEGER REFERENCES customers(id) ON DELETE SET NULL,
                activated_at TEXT
            );
            CREATE TABLE IF NOT EXISTS devices (
                id {pk},
                license_id INTEGER NOT NULL REFERENCES licenses(id) ON DELETE CASCADE,
                instance_uid TEXT NOT NULL UNIQUE,
                adb_port INTEGER NOT NULL,
                city_target TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'stopped',
                current_lat {real},
                current_lon {real},
                current_proxy_ip TEXT,
                current_proxy_city TEXT,
                total_shift_hours {real} NOT NULL DEFAULT 0,
                total_data_mb {real} NOT NULL DEFAULT 0,
                total_gps_updates INTEGER NOT NULL DEFAULT 0,
                last_heartbeat TEXT,
                created_at TEXT NOT NULL,
                provider TEXT NOT NULL DEFAULT 'simulated',
                external_device_id TEXT,
                provider_status TEXT NOT NULL DEFAULT 'not_provisioned',
                proxy_protocol TEXT,
                proxy_host TEXT,
                proxy_port INTEGER,
                proxy_username TEXT,
                proxy_password_encrypted TEXT,
                proxy_status TEXT NOT NULL DEFAULT 'not_configured',
                updated_at TEXT
            );
            CREATE TABLE IF NOT EXISTS shifts (
                id {pk},
                device_id INTEGER NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
                duration_hours {real} NOT NULL,
                status TEXT NOT NULL DEFAULT 'active',
                started_at TEXT,
                ended_at TEXT,
                gps_updates_count INTEGER NOT NULL DEFAULT 0,
                proxy_rotations_count INTEGER NOT NULL DEFAULT 0,
                data_mb_used {real} NOT NULL DEFAULT 0,
                stop_reason TEXT,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS tasks (
                id {pk},
                customer_id INTEGER REFERENCES customers(id) ON DELETE SET NULL,
                license_id INTEGER NOT NULL REFERENCES licenses(id) ON DELETE CASCADE,
                device_id INTEGER NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
                task_type TEXT NOT NULL,
                payload_json TEXT NOT NULL DEFAULT '{{}}',
                status TEXT NOT NULL DEFAULT 'queued',
                provider TEXT NOT NULL DEFAULT 'simulated',
                external_task_id TEXT,
                result_json TEXT,
                error TEXT,
                attempts INTEGER NOT NULL DEFAULT 0,
                scheduled_at TEXT,
                started_at TEXT,
                completed_at TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_tasks_queue ON tasks(status, scheduled_at, id);
            CREATE INDEX IF NOT EXISTS idx_tasks_customer ON tasks(customer_id, id);
            CREATE INDEX IF NOT EXISTS idx_devices_license ON devices(license_id, id);
            CREATE INDEX IF NOT EXISTS idx_licenses_customer ON licenses(customer_id, id)
            """
        )
        # Migração suave de bancos criados antes da farm.
        for column, definition in {
            "customer_id": "INTEGER REFERENCES customers(id) ON DELETE SET NULL",
            "activated_at": "TEXT",
        }.items():
            _add_column(conn, "licenses", column, definition)
        for column, definition in {
            "provider": "TEXT NOT NULL DEFAULT 'simulated'",
            "external_device_id": "TEXT",
            "provider_status": "TEXT NOT NULL DEFAULT 'not_provisioned'",
            "proxy_protocol": "TEXT",
            "proxy_host": "TEXT",
            "proxy_port": "INTEGER",
            "proxy_username": "TEXT",
            "proxy_password_encrypted": "TEXT",
            "proxy_status": "TEXT NOT NULL DEFAULT 'not_configured'",
            "updated_at": "TEXT",
        }.items():
            _add_column(conn, "devices", column, definition)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    if INLINE_WORKER:
        threading.Thread(target=worker_loop, name="droidpulse-inline-worker", daemon=True).start()
    yield


app = FastAPI(title="DroidPulse API", version="8.1.0-farm", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def make_token(subject: str, role: str, customer_id: int | None = None) -> str:
    header = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    payload_data: dict[str, Any] = {"sub": subject, "role": role, "exp": int(time.time()) + 60 * 60 * 12}
    if customer_id is not None:
        payload_data["customer_id"] = customer_id
    payload = _b64(json.dumps(payload_data, separators=(",", ":")).encode())
    signature = _b64(hmac.new(ADMIN_TOKEN.encode(), f"{header}.{payload}".encode(), hashlib.sha256).digest())
    return f"{header}.{payload}.{signature}"


def decode_token(token: str) -> dict | None:
    try:
        header, payload, signature = token.split(".")
        expected = _b64(hmac.new(ADMIN_TOKEN.encode(), f"{header}.{payload}".encode(), hashlib.sha256).digest())
        if not secrets.compare_digest(signature, expected):
            return None
        data = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        if int(data.get("exp", 0)) <= int(time.time()):
            return None
        return data
    except Exception:
        return None


def valid_session_token(token: str) -> bool:
    data = decode_token(token)
    return bool(data and data.get("sub") == ADMIN_EMAIL and data.get("role", "admin") == "admin")


def require_admin(x_admin_token: str | None = Header(default=None)) -> None:
    if not x_admin_token or not (secrets.compare_digest(x_admin_token, ADMIN_TOKEN) or valid_session_token(x_admin_token)):
        raise HTTPException(status_code=401, detail="Sessão inválida ou expirada")


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 240_000)
    return f"pbkdf2_sha256$240000${base64.b64encode(salt).decode()}${base64.b64encode(digest).decode()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _scheme, iterations, salt_b64, digest_b64 = stored.split("$", 3)
        digest = hashlib.pbkdf2_hmac("sha256", password.encode(), base64.b64decode(salt_b64), int(iterations))
        return secrets.compare_digest(base64.b64encode(digest).decode(), digest_b64)
    except Exception:
        return False


def require_customer(authorization: str | None = Header(default=None)) -> dict:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Faça login como cliente")
    data = decode_token(authorization.split(" ", 1)[1].strip())
    if not data or data.get("role") != "customer" or not data.get("customer_id"):
        raise HTTPException(status_code=401, detail="Sessão de cliente inválida ou expirada")
    init_db()
    with db() as conn:
        customer = conn.execute("SELECT * FROM customers WHERE id = ? AND status = 'active'", (int(data["customer_id"]),)).fetchone()
    if not customer:
        raise HTTPException(status_code=401, detail="Cliente não encontrado ou desativado")
    return customer


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=500)


class CustomerRegister(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=500)
    name: str | None = Field(default=None, max_length=120)
    license_key: str | None = Field(default=None, max_length=200)


class ActivateLicense(BaseModel):
    license_key: str = Field(min_length=8, max_length=200)


class CreateLicense(BaseModel):
    client_email: EmailStr
    max_devices: int = Field(ge=1, le=100)
    days_valid: int = Field(ge=1, le=3650)
    city_target: str = Field(min_length=1, max_length=100)
    base_lat: float = Field(ge=-90, le=90)
    base_lon: float = Field(ge=-180, le=180)


class StartShift(BaseModel):
    hours: float = Field(gt=0, le=24)


class StopShift(BaseModel):
    reason: str = Field(default="manual", max_length=100)


class TaskCreate(BaseModel):
    device_id: int
    task_type: Literal["install_app", "open_app", "swipe", "tap", "wait", "tiktok_routine"]
    package_name: str | None = Field(default=None, max_length=200)
    apk_url: str | None = Field(default=None, max_length=2000)
    x: float | None = Field(default=None, ge=0, le=10000)
    y: float | None = Field(default=None, ge=0, le=10000)
    width: int = Field(default=1080, ge=100, le=10000)
    height: int = Field(default=1920, ge=100, le=10000)
    direction: str = Field(default="BOTTOM_TO_TOP", max_length=30)
    seconds: float = Field(default=5, ge=0, le=3600)
    repetitions: int = Field(default=5, ge=1, le=100)
    interval_seconds: float = Field(default=8, ge=1, le=600)


class DeviceAssign(BaseModel):
    provider: Literal["simulated", "vmos", "redroid"] = "simulated"
    external_device_id: str | None = Field(default=None, max_length=200)
    provider_status: str = Field(default="provisioned", max_length=50)
    proxy_protocol: str | None = Field(default=None, max_length=20)
    proxy_host: str | None = Field(default=None, max_length=255)
    proxy_port: int | None = Field(default=None, ge=1, le=65535)
    proxy_username: str | None = Field(default=None, max_length=200)
    proxy_password: str | None = Field(default=None, max_length=500)
    proxy_status: str = Field(default="configured", max_length=50)


def license_dict(row: dict, active_devices_count: int = 0, include_key: bool = True) -> dict:
    expires = parse_dt(row["expires_at"])
    result = {
        "id": row["id"],
        "client_email": row["client_email"],
        "max_devices": row["max_devices"],
        "status": row["status"] if expires > now() else "expired",
        "expires_at": row["expires_at"],
        "days_remaining": max(0, (expires - now()).days),
        "active_devices_count": active_devices_count,
        "city_target": row["city_target"],
        "created_at": row["created_at"],
        "customer_id": row.get("customer_id"),
        "activated_at": row.get("activated_at"),
    }
    if include_key:
        result["license_key"] = row["license_key"]
    return result


def device_dict(row: dict, customer_view: bool = False) -> dict:
    result = dict(row)
    result.pop("proxy_password_encrypted", None)
    if customer_view:
        result.pop("proxy_username", None)
    result["simulated"] = (result.get("provider") or "simulated") == "simulated"
    return result


def task_dict(row: dict) -> dict:
    result = dict(row)
    for source, target in (("payload_json", "payload"), ("result_json", "result")):
        raw = result.pop(source, None)
        try:
            result[target] = json.loads(raw) if raw else None
        except json.JSONDecodeError:
            result[target] = {"raw": raw}
    result["simulated"] = (result.get("provider") or "simulated") == "simulated"
    return result


def paginate(items: list[dict], page: int, page_size: int) -> dict:
    start = (page - 1) * page_size
    return {"items": items[start : start + page_size], "total": len(items), "page": page, "page_size": page_size}


def encrypt_proxy_password(password: str | None) -> str | None:
    if not password:
        return None
    key = os.getenv("DROIDPULSE_SECRET_KEY", "").strip()
    if not key:
        raise HTTPException(status_code=503, detail="Defina DROIDPULSE_SECRET_KEY antes de salvar senha de proxy")
    try:
        from cryptography.fernet import Fernet
    except ImportError as exc:  # pragma: no cover
        raise HTTPException(status_code=503, detail="Dependência cryptography não instalada") from exc
    return Fernet(key.encode()).encrypt(password.encode()).decode()


def activate_license_for_customer(conn: Connection, customer: dict, license_key: str) -> dict:
    row = conn.execute("SELECT * FROM licenses WHERE license_key = ?", (license_key.strip(),)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Licença não encontrada")
    if row["client_email"].strip().lower() != customer["email"].strip().lower():
        raise HTTPException(status_code=403, detail="Esta licença foi emitida para outro e-mail")
    if parse_dt(row["expires_at"]) <= now() or row["status"] != "active":
        raise HTTPException(status_code=409, detail="Licença expirada ou inativa")
    if row.get("customer_id") and int(row["customer_id"]) != int(customer["id"]):
        raise HTTPException(status_code=409, detail="Licença já ativada por outro cliente")
    if not row.get("customer_id"):
        conn.execute(
            "UPDATE licenses SET customer_id = ?, activated_at = ? WHERE id = ?",
            (customer["id"], iso(now()), row["id"]),
        )
        row = conn.execute("SELECT * FROM licenses WHERE id = ?", (row["id"],)).fetchone()
    return row


def customer_license_ids(conn: Connection, customer_id: int) -> list[int]:
    return [int(r["id"]) for r in conn.execute("SELECT id FROM licenses WHERE customer_id = ?", (customer_id,)).fetchall()]


def owned_device(conn: Connection, customer_id: int, device_id: int) -> dict:
    row = conn.execute(
        """
        SELECT d.*, l.customer_id AS owner_customer_id, l.expires_at AS license_expires_at, l.status AS license_status
        FROM devices d JOIN licenses l ON l.id = d.license_id
        WHERE d.id = ? AND l.customer_id = ?
        """,
        (device_id, customer_id),
    ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Dispositivo não encontrado")
    if parse_dt(row["license_expires_at"]) <= now() or row["license_status"] != "active":
        raise HTTPException(status_code=409, detail="Licença expirada ou inativa")
    return row


def enqueue_task(conn: Connection, customer_id: int | None, device: dict, task_type: str, payload: dict) -> dict:
    if task_type not in TASK_TYPES:
        raise HTTPException(status_code=422, detail="Tipo de tarefa inválido")
    provider = (device.get("provider") or PROVIDER_MODE or "simulated").lower()
    created = iso(now())
    cursor = conn.execute(
        """
        INSERT INTO tasks (customer_id, license_id, device_id, task_type, payload_json, status, provider, scheduled_at, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, 'queued', ?, ?, ?, ?)
        """,
        (customer_id, device["license_id"], device["id"], task_type, json.dumps(payload), provider, created, created, created),
    )
    return conn.execute("SELECT * FROM tasks WHERE id = ?", (cursor.lastrowid,)).fetchone()


@app.get("/health")
def health() -> dict:
    init_db()
    return {
        "status": "ok",
        "service": "droidpulse-api",
        "version": "8.1.0-farm",
        "database": "postgresql" if IS_POSTGRES else "sqlite",
        "provider": PROVIDER_MODE,
        "simulated": PROVIDER_MODE == "simulated",
    }


@app.post("/auth/login")
def login(payload: LoginRequest) -> dict:
    if not ADMIN_EMAIL or not ADMIN_PASSWORD:
        raise HTTPException(status_code=503, detail="Login por e-mail e senha ainda não configurado")
    if not (secrets.compare_digest(payload.email.strip().lower(), ADMIN_EMAIL) and secrets.compare_digest(payload.password, ADMIN_PASSWORD)):
        raise HTTPException(status_code=401, detail="E-mail ou senha inválidos")
    return {"access_token": make_token(ADMIN_EMAIL, "admin"), "token_type": "bearer", "expires_in": 60 * 60 * 12}


@app.post("/customer/register", status_code=201)
def customer_register(payload: CustomerRegister) -> dict:
    init_db()
    email = payload.email.strip().lower()
    created = iso(now())
    with db() as conn:
        if conn.execute("SELECT id FROM customers WHERE email = ?", (email,)).fetchone():
            raise HTTPException(status_code=409, detail="E-mail já cadastrado")
        cursor = conn.execute(
            "INSERT INTO customers (email, password_hash, name, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
            (email, hash_password(payload.password), payload.name, created, created),
        )
        customer = conn.execute("SELECT * FROM customers WHERE id = ?", (cursor.lastrowid,)).fetchone()
        license_row = activate_license_for_customer(conn, customer, payload.license_key) if payload.license_key else None
    return {
        "access_token": make_token(email, "customer", int(customer["id"])),
        "token_type": "bearer",
        "expires_in": 60 * 60 * 12,
        "customer": {"id": customer["id"], "email": email, "name": payload.name},
        "license": license_dict(license_row, include_key=False) if license_row else None,
    }


@app.post("/customer/login")
def customer_login(payload: LoginRequest) -> dict:
    init_db()
    email = payload.email.strip().lower()
    with db() as conn:
        customer = conn.execute("SELECT * FROM customers WHERE email = ? AND status = 'active'", (email,)).fetchone()
    if not customer or not verify_password(payload.password, customer["password_hash"]):
        raise HTTPException(status_code=401, detail="E-mail ou senha inválidos")
    return {
        "access_token": make_token(email, "customer", int(customer["id"])),
        "token_type": "bearer",
        "expires_in": 60 * 60 * 12,
        "customer": {"id": customer["id"], "email": email, "name": customer.get("name")},
    }


@app.post("/customer/activate-license")
def customer_activate(payload: ActivateLicense, customer: dict = Depends(require_customer)) -> dict:
    with db() as conn:
        row = activate_license_for_customer(conn, customer, payload.license_key)
    return {"license": license_dict(row, include_key=False)}


@app.get("/customer/me")
def customer_me(customer: dict = Depends(require_customer)) -> dict:
    with db() as conn:
        licenses = conn.execute(
            """
            SELECT l.*, COUNT(d.id) AS active_devices_count
            FROM licenses l LEFT JOIN devices d ON d.license_id = l.id AND d.status = 'running'
            WHERE l.customer_id = ? GROUP BY l.id ORDER BY l.id DESC
            """,
            (customer["id"],),
        ).fetchall()
        devices = conn.execute(
            """
            SELECT d.* FROM devices d JOIN licenses l ON l.id = d.license_id
            WHERE l.customer_id = ? ORDER BY d.id
            """,
            (customer["id"],),
        ).fetchall()
    return {
        "customer": {"id": customer["id"], "email": customer["email"], "name": customer.get("name")},
        "licenses": [license_dict(row, row["active_devices_count"], include_key=False) for row in licenses],
        "devices": [device_dict(row, customer_view=True) for row in devices],
        "provider_mode": PROVIDER_MODE,
        "simulated": PROVIDER_MODE == "simulated",
    }


@app.get("/customer/tasks")
def customer_tasks(customer: dict = Depends(require_customer), page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200)) -> dict:
    with db() as conn:
        rows = conn.execute("SELECT * FROM tasks WHERE customer_id = ? ORDER BY id DESC", (customer["id"],)).fetchall()
    return paginate([task_dict(row) for row in rows], page, page_size)


@app.post("/customer/tasks", status_code=201)
def customer_create_task(payload: TaskCreate, customer: dict = Depends(require_customer)) -> dict:
    task_payload = payload.model_dump(exclude={"device_id", "task_type"}, exclude_none=True)
    if payload.task_type in {"install_app", "open_app"}:
        package = payload.package_name or (TIKTOK_PACKAGE if payload.task_type == "open_app" else None)
        if not package:
            raise HTTPException(status_code=422, detail="Informe package_name")
        try:
            task_payload["package_name"] = validate_package(package)
        except ProviderError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    if payload.apk_url and not payload.apk_url.startswith("https://"):
        raise HTTPException(status_code=422, detail="apk_url deve ser HTTPS")
    with db() as conn:
        device = owned_device(conn, int(customer["id"]), payload.device_id)
        task = enqueue_task(conn, int(customer["id"]), device, payload.task_type, task_payload)
    return task_dict(task)


@app.post("/customer/devices/{device_id}/start", status_code=201)
def customer_start_device(device_id: int, customer: dict = Depends(require_customer)) -> dict:
    with db() as conn:
        device = owned_device(conn, int(customer["id"]), device_id)
        conn.execute("UPDATE devices SET status = 'starting', updated_at = ? WHERE id = ?", (iso(now()), device_id))
        task = enqueue_task(conn, int(customer["id"]), device, "device_start", {})
    return task_dict(task)


@app.post("/customer/devices/{device_id}/stop", status_code=201)
def customer_stop_device(device_id: int, customer: dict = Depends(require_customer)) -> dict:
    with db() as conn:
        device = owned_device(conn, int(customer["id"]), device_id)
        conn.execute("UPDATE devices SET status = 'stopping', updated_at = ? WHERE id = ?", (iso(now()), device_id))
        task = enqueue_task(conn, int(customer["id"]), device, "device_stop", {})
    return task_dict(task)


@app.get("/admin/stats", dependencies=[Depends(require_admin)])
def stats() -> dict:
    init_db()
    with db() as conn:
        licenses = conn.execute("SELECT * FROM licenses").fetchall()
        devices = conn.execute("SELECT * FROM devices").fetchall()
        shifts = conn.execute("SELECT * FROM shifts").fetchall()
        tasks = conn.execute("SELECT * FROM tasks").fetchall()
        customers = conn.execute("SELECT * FROM customers").fetchall()
    current = now()
    active = [r for r in licenses if parse_dt(r["expires_at"]) > current and r["status"] == "active"]
    prices = {2: 129, 5: 299, 15: 799}
    return {
        "total_licenses": len(licenses),
        "active_licenses": len(active),
        "expired_licenses": len(licenses) - len(active),
        "total_devices": len(devices),
        "running_devices": sum(1 for r in devices if r["status"] == "running"),
        "total_shifts_today": sum(1 for r in shifts if (r["started_at"] or r["created_at"]).startswith(current.date().isoformat())),
        "active_shifts": sum(1 for r in shifts if r["status"] == "active"),
        "revenue_estimate_monthly": sum(prices.get(r["max_devices"], r["max_devices"] * 35) for r in active),
        "proxy_usage_gb": round(sum(r["total_data_mb"] or 0 for r in devices) / 1024, 2),
        "total_customers": len(customers),
        "queued_tasks": sum(1 for r in tasks if r["status"] in {"queued", "running", "submitted"}),
        "provider_mode": PROVIDER_MODE,
    }


@app.get("/admin/licenses", dependencies=[Depends(require_admin)])
def list_licenses(page: int = Query(1, ge=1), page_size: int = Query(100, ge=1, le=500)) -> dict:
    init_db()
    with db() as conn:
        rows = conn.execute(
            """
            SELECT l.*, COUNT(d.id) AS active_devices_count
            FROM licenses l LEFT JOIN devices d ON d.license_id = l.id AND d.status = 'running'
            GROUP BY l.id ORDER BY l.id DESC
            """
        ).fetchall()
    return paginate([license_dict(r, r["active_devices_count"]) for r in rows], page, page_size)


@app.post("/admin/create-license", dependencies=[Depends(require_admin)], status_code=201)
def create_license(payload: CreateLicense) -> dict:
    init_db()
    created = now()
    expires = created + timedelta(days=payload.days_valid)
    license_key = "drp_" + secrets.token_urlsafe(24)
    with db() as conn:
        cursor = conn.execute(
            """
            INSERT INTO licenses (client_email, license_key, max_devices, city_target, base_lat, base_lon, created_at, expires_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (payload.client_email.strip().lower(), license_key, payload.max_devices, payload.city_target, payload.base_lat, payload.base_lon, iso(created), iso(expires)),
        )
        license_id = int(cursor.lastrowid)
        for index in range(payload.max_devices):
            conn.execute(
                """
                INSERT INTO devices (
                    license_id, instance_uid, adb_port, city_target, current_lat, current_lon,
                    current_proxy_city, created_at, provider, provider_status, proxy_status, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    license_id,
                    f"dp-{license_id}-{index + 1}-{secrets.token_hex(3)}",
                    5555 + index,
                    payload.city_target,
                    payload.base_lat,
                    payload.base_lon,
                    payload.city_target,
                    iso(created),
                    PROVIDER_MODE,
                    "simulated" if PROVIDER_MODE == "simulated" else "not_provisioned",
                    "simulated" if PROVIDER_MODE == "simulated" else "not_configured",
                    iso(created),
                ),
            )
        row = conn.execute("SELECT * FROM licenses WHERE id = ?", (license_id,)).fetchone()
    result = license_dict(row)
    result["days_valid"] = payload.days_valid
    return result


@app.get("/admin/devices", dependencies=[Depends(require_admin)])
def list_devices(page: int = Query(1, ge=1), page_size: int = Query(100, ge=1, le=500)) -> dict:
    init_db()
    with db() as conn:
        rows = conn.execute("SELECT * FROM devices ORDER BY id DESC").fetchall()
    return paginate([device_dict(r) for r in rows], page, page_size)


@app.patch("/admin/devices/{device_id}/assign", dependencies=[Depends(require_admin)])
def assign_device(device_id: int, payload: DeviceAssign) -> dict:
    init_db()
    encrypted = encrypt_proxy_password(payload.proxy_password)
    with db() as conn:
        if not conn.execute("SELECT id FROM devices WHERE id = ?", (device_id,)).fetchone():
            raise HTTPException(status_code=404, detail="Dispositivo não encontrado")
        conn.execute(
            """
            UPDATE devices SET provider = ?, external_device_id = ?, provider_status = ?,
                proxy_protocol = ?, proxy_host = ?, proxy_port = ?, proxy_username = ?,
                proxy_password_encrypted = COALESCE(?, proxy_password_encrypted),
                proxy_status = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                payload.provider,
                payload.external_device_id,
                payload.provider_status,
                payload.proxy_protocol,
                payload.proxy_host,
                payload.proxy_port,
                payload.proxy_username,
                encrypted,
                payload.proxy_status,
                iso(now()),
                device_id,
            ),
        )
        row = conn.execute("SELECT * FROM devices WHERE id = ?", (device_id,)).fetchone()
    return device_dict(row)


@app.get("/admin/tasks", dependencies=[Depends(require_admin)])
def admin_tasks(page: int = Query(1, ge=1), page_size: int = Query(100, ge=1, le=500)) -> dict:
    init_db()
    with db() as conn:
        rows = conn.execute("SELECT * FROM tasks ORDER BY id DESC").fetchall()
    return paginate([task_dict(r) for r in rows], page, page_size)


@app.post("/admin/devices/{device_id}/rotate-proxy", dependencies=[Depends(require_admin)])
def rotate_proxy(device_id: int) -> dict:
    init_db()
    with db() as conn:
        row = conn.execute("SELECT * FROM devices WHERE id = ?", (device_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Dispositivo não encontrado")
        if (row.get("provider") or "simulated") != "simulated":
            raise HTTPException(
                status_code=409,
                detail="Rotação real depende do fornecedor de proxy; atualize o proxy atribuído ao aparelho em vez de gerar IP fictício.",
            )
        proxy_ip = f"10.{secrets.randbelow(256)}.{secrets.randbelow(256)}.{secrets.randbelow(254) + 1}"
        conn.execute("UPDATE devices SET current_proxy_ip = ?, last_heartbeat = ?, updated_at = ? WHERE id = ?", (proxy_ip, iso(now()), iso(now()), device_id))
        conn.execute("UPDATE shifts SET proxy_rotations_count = proxy_rotations_count + 1 WHERE device_id = ? AND status = 'active'", (device_id,))
        updated = conn.execute("SELECT * FROM devices WHERE id = ?", (device_id,)).fetchone()
    return device_dict(updated)


@app.delete("/admin/devices/{device_id}", dependencies=[Depends(require_admin)], status_code=204)
def delete_device(device_id: int) -> None:
    init_db()
    with db() as conn:
        cursor = conn.execute("DELETE FROM devices WHERE id = ?", (device_id,))
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Dispositivo não encontrado")


@app.get("/admin/shifts", dependencies=[Depends(require_admin)])
def list_shifts(page: int = Query(1, ge=1), page_size: int = Query(100, ge=1, le=500)) -> dict:
    init_db()
    with db() as conn:
        rows = conn.execute("SELECT * FROM shifts ORDER BY id DESC").fetchall()
    return paginate([dict(r) for r in rows], page, page_size)


@app.post("/devices/start-shift", dependencies=[Depends(require_admin)], status_code=201)
def start_shift(payload: StartShift) -> dict:
    init_db()
    started = now()
    with db() as conn:
        devices = conn.execute("SELECT * FROM devices WHERE status != 'running' ORDER BY id").fetchall()
        if not devices:
            raise HTTPException(status_code=409, detail="Nenhum dispositivo parado disponível para iniciar turno")
        created = []
        for device in devices:
            cursor = conn.execute(
                "INSERT INTO shifts (device_id, duration_hours, status, started_at, created_at) VALUES (?, ?, 'active', ?, ?)",
                (device["id"], payload.hours, iso(started), iso(started)),
            )
            conn.execute("UPDATE devices SET status = 'running', last_heartbeat = ?, updated_at = ? WHERE id = ?", (iso(started), iso(started), device["id"]))
            created.append(cursor.lastrowid)
    return {"started_shift_ids": created, "devices_started": len(created), "hours": payload.hours}


@app.post("/devices/stop-shift", dependencies=[Depends(require_admin)])
def stop_shift(payload: StopShift) -> dict:
    init_db()
    ended = now()
    with db() as conn:
        active = conn.execute("SELECT * FROM shifts WHERE status = 'active'").fetchall()
        for shift in active:
            started = parse_dt(shift["started_at"]) if shift["started_at"] else ended
            elapsed = max(0, (ended - started).total_seconds() / 3600)
            conn.execute("UPDATE shifts SET status = 'completed', ended_at = ?, stop_reason = ? WHERE id = ?", (iso(ended), payload.reason, shift["id"]))
            conn.execute(
                "UPDATE devices SET status = 'stopped', total_shift_hours = total_shift_hours + ?, last_heartbeat = ?, updated_at = ? WHERE id = ?",
                (elapsed, iso(ended), iso(ended), shift["device_id"]),
            )
    return {"stopped_shifts": len(active), "reason": payload.reason}


def _finish_task(task_id: int, status: str, result: dict | None = None, error: str | None = None, external_id: str | None = None) -> None:
    completed = iso(now()) if status in {"completed", "failed"} else None
    with db() as conn:
        conn.execute(
            """
            UPDATE tasks SET status = ?, result_json = ?, error = ?,
                external_task_id = COALESCE(?, external_task_id),
                completed_at = ?, updated_at = ?
            WHERE id = ?
            """,
            (status, json.dumps(result) if result is not None else None, error, external_id, completed, iso(now()), task_id),
        )


def _set_device_status(device_id: int, status: str) -> None:
    with db() as conn:
        conn.execute(
            "UPDATE devices SET status = ?, last_heartbeat = ?, updated_at = ? WHERE id = ?",
            (status, iso(now()), iso(now()), device_id),
        )


def execute_task(task: dict) -> None:
    with db() as conn:
        device = conn.execute("SELECT * FROM devices WHERE id = ?", (task["device_id"],)).fetchone()
    if not device:
        _finish_task(task["id"], "failed", error="Dispositivo removido")
        return
    payload = json.loads(task["payload_json"] or "{}")
    provider_name = (task.get("provider") or device.get("provider") or "simulated").lower()
    try:
        provider = get_provider(provider_name)
        if task["task_type"] == "wait":
            seconds = min(float(payload.get("seconds", 5)), 3600)
            if provider_name != "simulated" or os.getenv("DROIDPULSE_SIMULATION_FAST", "1") != "1":
                time.sleep(seconds)
            result = provider.execute(device, "wait", payload)
        elif task["task_type"] == "tiktok_routine":
            steps = []
            opened = provider.execute(device, "open_app", {"package_name": TIKTOK_PACKAGE})
            steps.append({"step": "open_tiktok", "status": opened.status, "external_task_id": opened.external_task_id})
            repetitions = int(payload.get("repetitions", 5))
            interval = float(payload.get("interval_seconds", 8))
            for index in range(repetitions):
                if provider_name != "simulated":
                    time.sleep(max(2.1, interval))
                swiped = provider.execute(
                    device,
                    "swipe",
                    {"direction": "BOTTOM_TO_TOP", "width": payload.get("width", 1080), "height": payload.get("height", 1920)},
                )
                steps.append({"step": f"swipe_{index + 1}", "status": swiped.status, "external_task_id": swiped.external_task_id})
            _finish_task(
                task["id"],
                "completed",
                result={
                    "simulated": provider_name == "simulated",
                    "message": "SIMULAÇÃO de rotina TikTok; nenhum Android real foi acionado." if provider_name == "simulated" else "Rotina TikTok enviada ao provedor.",
                    "steps": steps,
                },
                external_id=opened.external_task_id,
            )
            _set_device_status(device["id"], "running")
            return
        else:
            result = provider.execute(device, task["task_type"], payload)
        _finish_task(
            task["id"],
            result.status,
            result={"simulated": result.simulated, "message": result.message, "provider_response": result.raw},
            external_id=result.external_task_id,
        )
        if task["task_type"] == "device_start" and result.status in {"completed", "submitted"}:
            _set_device_status(device["id"], "running")
        elif task["task_type"] == "device_stop" and result.status in {"completed", "submitted"}:
            _set_device_status(device["id"], "stopped")
        elif result.status == "completed":
            _set_device_status(device["id"], "running")
    except Exception as exc:
        _finish_task(task["id"], "failed", error=str(exc))
        if task["task_type"] in {"device_start", "device_stop"}:
            _set_device_status(device["id"], "error")


def process_next_task() -> bool:
    init_db()
    # Primeiro consulta tarefas reais já submetidas.
    with db() as conn:
        submitted = conn.execute(
            "SELECT * FROM tasks WHERE status = 'submitted' AND external_task_id IS NOT NULL ORDER BY updated_at, id LIMIT 1"
        ).fetchone()
    if submitted:
        try:
            result = get_provider(submitted["provider"]).poll(str(submitted["external_task_id"]))
            if result.status == "completed":
                _finish_task(submitted["id"], "completed", {"simulated": result.simulated, "message": result.message, "provider_response": result.raw}, external_id=result.external_task_id)
            else:
                with db() as conn:
                    conn.execute("UPDATE tasks SET updated_at = ? WHERE id = ?", (iso(now()), submitted["id"]))
        except Exception as exc:
            _finish_task(submitted["id"], "failed", error=str(exc))
        return True

    with db() as conn:
        if IS_POSTGRES:
            task = conn.execute(
                """
                SELECT * FROM tasks
                WHERE status = 'queued' AND (scheduled_at IS NULL OR scheduled_at <= ?)
                ORDER BY id FOR UPDATE SKIP LOCKED LIMIT 1
                """,
                (iso(now()),),
            ).fetchone()
        else:
            task = conn.execute(
                "SELECT * FROM tasks WHERE status = 'queued' AND (scheduled_at IS NULL OR scheduled_at <= ?) ORDER BY id LIMIT 1",
                (iso(now()),),
            ).fetchone()
        if not task:
            return False
        cursor = conn.execute(
            "UPDATE tasks SET status = 'running', attempts = attempts + 1, started_at = ?, updated_at = ? WHERE id = ? AND status = 'queued'",
            (iso(now()), iso(now()), task["id"]),
        )
        if cursor.rowcount == 0:
            return True
        task = conn.execute("SELECT * FROM tasks WHERE id = ?", (task["id"],)).fetchone()
    execute_task(task)
    return True


def worker_loop() -> None:
    interval = float(os.getenv("DROIDPULSE_WORKER_POLL_SECONDS", "2"))
    while True:
        try:
            if not process_next_task():
                time.sleep(interval)
        except Exception:
            # O worker não deve derrubar a API; a tarefa/erro fica no banco/log do processo.
            time.sleep(interval)
