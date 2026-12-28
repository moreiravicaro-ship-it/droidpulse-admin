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
            CREATE TABLE IF NOT EXISTS orders (
                id {pk},
                customer_id INTEGER NOT NULL REFERENCES customers(id) ON DELETE CASCADE,
                plan_code TEXT NOT NULL,
                plan_name TEXT NOT NULL,
                amount_cents INTEGER NOT NULL,
                currency TEXT NOT NULL DEFAULT 'BRL',
                max_devices INTEGER NOT NULL,
                duration_days INTEGER NOT NULL DEFAULT 30,
                status TEXT NOT NULL DEFAULT 'pending_payment',
                payment_method TEXT NOT NULL DEFAULT 'pix_manual',
                payment_reference TEXT NOT NULL UNIQUE,
                payment_proof_text TEXT,
                payment_reported_at TEXT,
                license_id INTEGER REFERENCES licenses(id) ON DELETE SET NULL,
                city_target TEXT NOT NULL DEFAULT 'SaoPaulo',
                base_lat {real} NOT NULL DEFAULT -23.55052,
                base_lon {real} NOT NULL DEFAULT -46.633308,
                current_period_start TEXT,
                current_period_end TEXT,
                approved_at TEXT,
                approved_by TEXT,
                cancelled_at TEXT,
                suspended_at TEXT,
                admin_note TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_orders_customer ON orders(customer_id, id);
            CREATE INDEX IF NOT EXISTS idx_orders_status ON orders(status, id);
            CREATE INDEX IF NOT EXISTS idx_orders_license ON orders(license_id, id);
            CREATE TABLE IF NOT EXISTS audit_log (
                id {pk},
                actor_type TEXT NOT NULL,
                actor_id TEXT,
                action TEXT NOT NULL,
                entity_type TEXT NOT NULL,
                entity_id INTEGER,
                details_json TEXT NOT NULL DEFAULT '{{}}',
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_audit_entity ON audit_log(entity_type, entity_id, id);
            CREATE TABLE IF NOT EXISTS support_tickets (
                id {pk},
                customer_id INTEGER NOT NULL REFERENCES customers(id) ON DELETE CASCADE,
                subject TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT 'general',
                status TEXT NOT NULL DEFAULT 'open',
                priority TEXT NOT NULL DEFAULT 'normal',
                order_id INTEGER REFERENCES orders(id) ON DELETE SET NULL,
                device_id INTEGER REFERENCES devices(id) ON DELETE SET NULL,
                last_message_at TEXT,
                closed_at TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_tickets_customer ON support_tickets(customer_id, id);
            CREATE INDEX IF NOT EXISTS idx_tickets_status ON support_tickets(status, id);
            CREATE TABLE IF NOT EXISTS support_messages (
                id {pk},
                ticket_id INTEGER NOT NULL REFERENCES support_tickets(id) ON DELETE CASCADE,
                author_type TEXT NOT NULL,
                author_id TEXT,
                body TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_ticket_messages ON support_messages(ticket_id, id)
            """
        )
        # Portal comercial: colunas adicionadas de forma idempotente.
        for column, definition in {
            "phone": "TEXT",
            "token_version": "INTEGER NOT NULL DEFAULT 0",
        }.items():
            _add_column(conn, "customers", column, definition)
        for column, definition in {
            "plan_code": "TEXT",
            "source_order_id": "INTEGER REFERENCES orders(id) ON DELETE SET NULL",
        }.items():
            _add_column(conn, "licenses", column, definition)
        # Migração suave de bancos criados antes da farm.
        for column, definition in {
            "customer_id": "INTEGER REFERENCES customers(id) ON DELETE SET NULL",
            "activated_at": "TEXT",
        }.items():
            _add_column(conn, "licenses", column, definition)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_licenses_customer ON licenses(customer_id, id)")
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


def make_token(subject: str, role: str, customer_id: int | None = None, token_version: int = 0) -> str:
    header = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    payload_data: dict[str, Any] = {"sub": subject, "role": role, "exp": int(time.time()) + 60 * 60 * 12}
    if customer_id is not None:
        payload_data["customer_id"] = customer_id
        payload_data["tv"] = int(token_version or 0)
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
    # Troca de senha incrementa token_version e invalida sessões anteriores.
    if int(data.get("tv", 0) or 0) != int(customer.get("token_version") or 0):
        raise HTTPException(status_code=401, detail="Sessão de cliente inválida ou expirada")
    return customer


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=500)


class CustomerRegister(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=500)
    name: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=30)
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
        "plan_code": row.get("plan_code"),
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
        raise HTTPException(status_code=409, detail="Licença expirada, suspensa ou inativa")
    if row.get("status") == "disabled":
        raise HTTPException(status_code=409, detail="Aparelho fora do limite do plano atual")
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
            "INSERT INTO customers (email, password_hash, name, phone, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
            (email, hash_password(payload.password), payload.name, payload.phone, created, created),
        )
        customer = conn.execute("SELECT * FROM customers WHERE id = ?", (cursor.lastrowid,)).fetchone()
        license_row = activate_license_for_customer(conn, customer, payload.license_key) if payload.license_key else None
        audit(conn, "customer", customer["id"], "customer.registered", "customer", int(customer["id"]), {"email": email})
    return {
        "access_token": make_token(email, "customer", int(customer["id"]), int(customer.get("token_version") or 0)),
        "token_type": "bearer",
        "expires_in": 60 * 60 * 12,
        "customer": {"id": customer["id"], "email": email, "name": payload.name, "phone": payload.phone},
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
        "access_token": make_token(email, "customer", int(customer["id"]), int(customer.get("token_version") or 0)),
        "token_type": "bearer",
        "expires_in": 60 * 60 * 12,
        "customer": {"id": customer["id"], "email": email, "name": customer.get("name"), "phone": customer.get("phone")},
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
        latest_order = conn.execute(
            "SELECT * FROM orders WHERE customer_id = ? ORDER BY id DESC LIMIT 1", (customer["id"],)
        ).fetchone()
    return {
        "customer": {"id": customer["id"], "email": customer["email"], "name": customer.get("name"), "phone": customer.get("phone")},
        "licenses": [license_dict(row, row["active_devices_count"], include_key=False) for row in licenses],
        "devices": [device_dict(row, customer_view=True) for row in devices],
        "subscription": order_dict(latest_order) if latest_order else None,
        "support": support_config(),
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
        audit(conn, "customer", customer["id"], "task.created", "task", int(task["id"]), {"device_id": payload.device_id, "task_type": payload.task_type})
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


# ---------------------------------------------------------------------------
# Portal comercial: planos, pedidos com Pix manual, perfil e administração.
# Sem gateway: o cliente paga via Pix manual, informa o pagamento e o admin
# aprova. A chave Pix só aparece no pedido do próprio cliente (e para o
# admin), nunca no catálogo/configuração públicos.
# ---------------------------------------------------------------------------

PLANS: list[dict[str, Any]] = [
    {
        "code": "starter",
        "name": "Starter",
        "price_cents": 12900,
        "currency": "BRL",
        "billing_period": "monthly",
        "duration_days": 30,
        "max_devices": 2,
        "description": "Para começar com 2 aparelhos Android na farm.",
        "features": ["2 aparelhos Android", "Portal do cliente", "Tarefas e rotinas pelo portal", "Suporte pelo canal configurado"],
    },
    {
        "code": "pro",
        "name": "Pro",
        "price_cents": 29900,
        "currency": "BRL",
        "billing_period": "monthly",
        "duration_days": 30,
        "max_devices": 5,
        "description": "Para operação contínua com 5 aparelhos Android.",
        "features": ["5 aparelhos Android", "Portal do cliente", "Tarefas e rotinas pelo portal", "Suporte pelo canal configurado"],
    },
    {
        "code": "agency",
        "name": "Agency",
        "price_cents": 79900,
        "currency": "BRL",
        "billing_period": "monthly",
        "duration_days": 30,
        "max_devices": 15,
        "description": "Para agências e operações maiores, com 15 aparelhos Android.",
        "features": ["15 aparelhos Android", "Portal do cliente", "Tarefas e rotinas pelo portal", "Suporte pelo canal configurado"],
    },
]
PLAN_BY_CODE = {plan["code"]: plan for plan in PLANS}
ORDER_STATUSES = {"pending_payment", "pending_approval", "active", "suspended", "expired", "cancelled"}


def _env(*names: str) -> str:
    for name in names:
        value = os.getenv(name, "").strip()
        if value:
            return value
    return ""


def support_config() -> dict:
    return {
        "email": _env("SUPPORT_EMAIL", "DROIDPULSE_SUPPORT_EMAIL") or None,
        "whatsapp": _env("SUPPORT_WHATSAPP", "DROIDPULSE_SUPPORT_WHATSAPP") or None,
        "url": _env("SUPPORT_URL", "DROIDPULSE_SUPPORT_URL") or None,
    }


def pix_config() -> dict:
    return {
        "key": _env("PIX_KEY", "DROIDPULSE_PIX_KEY"),
        "recipient_name": _env("PIX_RECIPIENT_NAME", "DROIDPULSE_PIX_RECIPIENT_NAME"),
        "city": _env("PIX_CITY", "DROIDPULSE_PIX_CITY"),
        "instructions": _env("PIX_INSTRUCTIONS", "DROIDPULSE_PIX_INSTRUCTIONS"),
    }


def _emv(field_id: str, value: str) -> str:
    return f"{field_id}{len(value):02d}{value}"


def _pix_crc16(payload: str) -> str:
    crc = 0xFFFF
    for byte in payload.encode():
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return f"{crc:04X}"


def _pix_ascii(value: str, limit: int) -> str:
    import unicodedata

    normalized = unicodedata.normalize("NFKD", value)
    ascii_only = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    cleaned = re.sub(r"[^A-Za-z0-9 ]", "", ascii_only).strip().upper()
    return (cleaned or "DROIDPULSE")[:limit]


def pix_copy_paste(order: dict, config: dict) -> str | None:
    """BR Code Pix estático (copia e cola) gerado localmente, sem gateway."""
    if not config["key"]:
        return None
    amount = f"{int(order['amount_cents']) / 100:.2f}"
    txid = re.sub(r"[^A-Za-z0-9]", "", str(order["payment_reference"]))[:25] or "DROIDPULSE"
    merchant_account = _emv("00", "br.gov.bcb.pix") + _emv("01", config["key"])
    payload = (
        _emv("00", "01")
        + _emv("26", merchant_account)
        + _emv("52", "0000")
        + _emv("53", "986")
        + _emv("54", amount)
        + _emv("58", "BR")
        + _emv("59", _pix_ascii(config["recipient_name"] or "DroidPulse", 25))
        + _emv("60", _pix_ascii(config["city"] or "Sao Paulo", 15))
        + _emv("62", _emv("05", txid))
        + "6304"
    )
    return payload + _pix_crc16(payload)


def payment_instructions(order: dict) -> dict:
    config = pix_config()
    configured = bool(config["key"])
    amount_brl = f"{int(order['amount_cents']) / 100:.2f}"
    if configured:
        steps = [
            f"Pague R$ {amount_brl} via Pix usando a chave ou o código copia e cola abaixo.",
            f"Use a referência {order['payment_reference']} na descrição do Pix, se o seu banco permitir.",
            "Depois do pagamento, informe o pagamento neste pedido (comprovante textual opcional).",
            "A ativação é manual: o plano é liberado após a conferência do pagamento.",
        ]
        if config["instructions"]:
            steps.append(config["instructions"])
    else:
        steps = [
            "O Pix manual ainda não foi configurado pelo administrador (PIX_KEY ausente).",
            "Não pague para nenhuma chave recebida por fora sem confirmar com o suporte oficial.",
            "Fale com o suporte para concluir a contratação ou aguarde a configuração do Pix.",
        ]
        if config["instructions"]:
            steps.append(config["instructions"])
    return {
        "payment_method": "pix_manual",
        "pix_configured": configured,
        "amount_cents": int(order["amount_cents"]),
        "amount_brl": amount_brl,
        "currency": order.get("currency") or "BRL",
        "payment_reference": order["payment_reference"],
        "pix_key": config["key"] if configured else None,
        "recipient_name": config["recipient_name"] or None,
        "city": config["city"] or None,
        "pix_copy_paste": pix_copy_paste(order, config),
        "instructions": "\n".join(steps),
        "instructions_steps": steps,
        "support": support_config(),
    }


def audit(conn: Connection, actor_type: str, actor_id: Any, action: str, entity_type: str, entity_id: int | None, details: dict | None = None) -> None:
    conn.execute(
        "INSERT INTO audit_log (actor_type, actor_id, action, entity_type, entity_id, details_json, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (actor_type, str(actor_id) if actor_id is not None else None, action, entity_type, entity_id, json.dumps(details or {}), iso(now())),
    )


def effective_order_status(row: dict) -> str:
    if row["status"] == "active" and row.get("current_period_end") and parse_dt(row["current_period_end"]) <= now():
        return "expired"
    return row["status"]


def order_dict(row: dict, admin_view: bool = False) -> dict:
    status = effective_order_status(row)
    period_end = row.get("current_period_end")
    result: dict[str, Any] = {
        "id": row["id"],
        "customer_id": row["customer_id"],
        "plan_code": row["plan_code"],
        "plan_slug": row["plan_code"],
        "plan_name": row["plan_name"],
        "amount_cents": int(row["amount_cents"]),
        "amount_brl": f"{int(row['amount_cents']) / 100:.2f}",
        "currency": row.get("currency") or "BRL",
        "max_devices": row["max_devices"],
        "duration_days": row["duration_days"],
        "status": status,
        "payment_method": row.get("payment_method") or "pix_manual",
        "payment_reference": row["payment_reference"],
        "payment_proof_text": row.get("payment_proof_text"),
        "payment_reported_at": row.get("payment_reported_at"),
        "license_id": row.get("license_id"),
        "city_target": row.get("city_target"),
        "current_period_start": row.get("current_period_start"),
        "current_period_end": period_end,
        "days_remaining": max(0, (parse_dt(period_end) - now()).days) if period_end and status == "active" else 0,
        "approved_at": row.get("approved_at"),
        "cancelled_at": row.get("cancelled_at"),
        "suspended_at": row.get("suspended_at"),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "payment": payment_instructions(row),
    }
    if admin_view:
        result["customer_email"] = row.get("customer_email")
        result["customer_name"] = row.get("customer_name")
        result["approved_by"] = row.get("approved_by")
        result["admin_note"] = row.get("admin_note")
    return result


def public_plan(plan: dict) -> dict:
    return {**plan, "slug": plan["code"], "price_brl": f"{plan['price_cents'] / 100:.2f}"}


class OrderCreate(BaseModel):
    plan_code: Literal["starter", "pro", "agency"] | None = None
    plan_slug: Literal["starter", "pro", "agency"] | None = None
    max_devices: int | None = Field(default=None, ge=1, le=100)  # informativo; o plano manda
    city_target: str = Field(default="SaoPaulo", min_length=1, max_length=100)
    base_lat: float = Field(default=-23.55052, ge=-90, le=90)
    base_lon: float = Field(default=-46.633308, ge=-180, le=180)


class ReportPayment(BaseModel):
    proof_text: str | None = Field(default=None, max_length=2000)
    note: str | None = Field(default=None, max_length=2000)


class ProfilePatch(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=30)


class ChangePassword(BaseModel):
    current_password: str = Field(min_length=1, max_length=500)
    new_password: str = Field(min_length=8, max_length=500)


class ForgotPassword(BaseModel):
    email: EmailStr


class AdminOrderAction(BaseModel):
    days_valid: int | None = Field(default=None, ge=1, le=3650)
    days: int | None = Field(default=None, ge=1, le=3650)
    note: str | None = Field(default=None, max_length=1000)
    reason: str | None = Field(default=None, max_length=1000)


def _action_days(payload: "AdminOrderAction | None") -> int | None:
    if not payload:
        return None
    return payload.days_valid or payload.days


@app.get("/public/plans")
@app.get("/plans")
def public_plans() -> dict:
    return {"plans": [public_plan(plan) for plan in PLANS], "currency": "BRL", "payment_method": "pix_manual"}


@app.get("/public/config")
def public_config() -> dict:
    # Nunca expõe chave Pix nem dados do recebedor aqui; isso só vai no pedido
    # autenticado do próprio cliente.
    return {
        "pix_configured": bool(pix_config()["key"]),
        "payment_method": "pix_manual",
        "support": support_config(),
        "provider_mode": PROVIDER_MODE,
        "simulated": PROVIDER_MODE == "simulated",
    }


@app.get("/public/support")
def public_support() -> dict:
    return {"support": support_config()}


@app.post("/customer/orders", status_code=201)
def customer_create_order(payload: OrderCreate, customer: dict = Depends(require_customer)) -> dict:
    plan_code = payload.plan_code or payload.plan_slug
    if not plan_code:
        raise HTTPException(status_code=422, detail="Informe plan_code (starter, pro ou agency)")
    plan = PLAN_BY_CODE[plan_code]
    created = iso(now())
    with db() as conn:
        open_order = conn.execute(
            "SELECT id FROM orders WHERE customer_id = ? AND plan_code = ? AND status IN ('pending_payment', 'pending_approval') ORDER BY id DESC LIMIT 1",
            (customer["id"], plan_code),
        ).fetchone()
        if open_order:
            raise HTTPException(status_code=409, detail=f"Já existe um pedido em aberto para este plano (#{open_order['id']}). Conclua ou cancele esse pedido antes de criar outro.")
        reference = "DP" + secrets.token_hex(4).upper()
        while conn.execute("SELECT id FROM orders WHERE payment_reference = ?", (reference,)).fetchone():
            reference = "DP" + secrets.token_hex(4).upper()
        cursor = conn.execute(
            """
            INSERT INTO orders (
                customer_id, plan_code, plan_name, amount_cents, currency, max_devices,
                duration_days, status, payment_method, payment_reference,
                city_target, base_lat, base_lon, created_at, updated_at
            ) VALUES (?, ?, ?, ?, 'BRL', ?, ?, 'pending_payment', 'pix_manual', ?, ?, ?, ?, ?, ?)
            """,
            (
                customer["id"], plan["code"], plan["name"], plan["price_cents"], plan["max_devices"],
                plan["duration_days"], reference, payload.city_target, payload.base_lat, payload.base_lon,
                created, created,
            ),
        )
        row = conn.execute("SELECT * FROM orders WHERE id = ?", (cursor.lastrowid,)).fetchone()
        audit(conn, "customer", customer["id"], "order.created", "order", int(row["id"]), {"plan_code": plan["code"], "amount_cents": plan["price_cents"]})
    return order_dict(row)


def _own_order(conn: Connection, customer_id: int, order_id: int) -> dict:
    row = conn.execute("SELECT * FROM orders WHERE id = ? AND customer_id = ?", (order_id, customer_id)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Pedido não encontrado")
    return row


@app.get("/customer/orders")
def customer_orders(customer: dict = Depends(require_customer), page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200)) -> dict:
    with db() as conn:
        rows = conn.execute("SELECT * FROM orders WHERE customer_id = ? ORDER BY id DESC", (customer["id"],)).fetchall()
    return paginate([order_dict(row) for row in rows], page, page_size)


@app.get("/customer/orders/{order_id}")
def customer_order_detail(order_id: int, customer: dict = Depends(require_customer)) -> dict:
    with db() as conn:
        row = _own_order(conn, int(customer["id"]), order_id)
    return order_dict(row)


@app.post("/customer/orders/{order_id}/report-payment")
@app.post("/customer/orders/{order_id}/notify-payment")
@app.post("/customer/orders/{order_id}/mark-paid")
def customer_report_payment(order_id: int, payload: ReportPayment | None = None, customer: dict = Depends(require_customer)) -> dict:
    proof = (((payload.proof_text or payload.note) if payload else None) or "").strip() or None
    with db() as conn:
        row = _own_order(conn, int(customer["id"]), order_id)
        if row["status"] not in {"pending_payment", "pending_approval"}:
            raise HTTPException(status_code=409, detail="Este pedido não está aguardando pagamento")
        reported_at = row.get("payment_reported_at") or iso(now())
        conn.execute(
            "UPDATE orders SET status = 'pending_approval', payment_proof_text = COALESCE(?, payment_proof_text), payment_reported_at = ?, updated_at = ? WHERE id = ?",
            (proof, reported_at, iso(now()), order_id),
        )
        row = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
        audit(conn, "customer", customer["id"], "order.payment_reported", "order", order_id, {"has_proof_text": bool(proof)})
    return order_dict(row)


@app.post("/customer/orders/{order_id}/cancel")
def customer_cancel_order(order_id: int, customer: dict = Depends(require_customer)) -> dict:
    with db() as conn:
        row = _own_order(conn, int(customer["id"]), order_id)
        if row["status"] not in {"pending_payment", "pending_approval"}:
            raise HTTPException(status_code=409, detail="Só é possível cancelar pedidos aguardando pagamento/aprovação. Para cancelar um plano ativo, fale com o suporte.")
        conn.execute(
            "UPDATE orders SET status = 'cancelled', cancelled_at = ?, updated_at = ? WHERE id = ?",
            (iso(now()), iso(now()), order_id),
        )
        row = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
        audit(conn, "customer", customer["id"], "order.cancelled", "order", order_id, {})
    return order_dict(row)


def profile_dict(customer: dict) -> dict:
    return {
        "id": customer["id"],
        "email": customer["email"],
        "name": customer.get("name"),
        "phone": customer.get("phone"),
        "status": customer.get("status"),
        "created_at": customer.get("created_at"),
    }


@app.get("/customer/profile")
def customer_profile(customer: dict = Depends(require_customer)) -> dict:
    return {"customer": profile_dict(customer), "support": support_config()}


@app.patch("/customer/profile")
@app.patch("/customer/me")
def customer_update_profile(payload: ProfilePatch, customer: dict = Depends(require_customer)) -> dict:
    fields = payload.model_fields_set
    if not fields:
        raise HTTPException(status_code=422, detail="Informe name e/ou phone")
    name = payload.name.strip() if isinstance(payload.name, str) and payload.name.strip() else (None if "name" in fields else customer.get("name"))
    phone = payload.phone.strip() if isinstance(payload.phone, str) and payload.phone.strip() else (None if "phone" in fields else customer.get("phone"))
    if phone and not re.fullmatch(r"[+0-9][0-9 ()-]{7,29}", phone):
        raise HTTPException(status_code=422, detail="Telefone inválido")
    with db() as conn:
        conn.execute(
            "UPDATE customers SET name = ?, phone = ?, updated_at = ? WHERE id = ?",
            (name, phone, iso(now()), customer["id"]),
        )
        updated = conn.execute("SELECT * FROM customers WHERE id = ?", (customer["id"],)).fetchone()
        audit(conn, "customer", customer["id"], "customer.profile_updated", "customer", int(customer["id"]), {"fields": sorted(fields)})
    return {"customer": profile_dict(updated), "support": support_config()}


@app.post("/customer/change-password")
@app.patch("/customer/password")
def customer_change_password(payload: ChangePassword, customer: dict = Depends(require_customer)) -> dict:
    if not verify_password(payload.current_password, customer["password_hash"]):
        raise HTTPException(status_code=401, detail="Senha atual inválida")
    if payload.new_password == payload.current_password:
        raise HTTPException(status_code=422, detail="A nova senha deve ser diferente da atual")
    new_version = int(customer.get("token_version") or 0) + 1
    with db() as conn:
        conn.execute(
            "UPDATE customers SET password_hash = ?, token_version = ?, updated_at = ? WHERE id = ?",
            (hash_password(payload.new_password), new_version, iso(now()), customer["id"]),
        )
        audit(conn, "customer", customer["id"], "customer.password_changed", "customer", int(customer["id"]), {})
    return {
        "message": "Senha alterada. Sessões anteriores foram encerradas.",
        "access_token": make_token(customer["email"], "customer", int(customer["id"]), new_version),
        "token_type": "bearer",
        "expires_in": 60 * 60 * 12,
    }


@app.post("/customer/forgot-password")
@app.post("/customer/password-recovery")
def customer_forgot_password(payload: ForgotPassword) -> dict:
    # Resposta idêntica exista ou não a conta; sem e-mail configurado não
    # geramos token algum e orientamos o suporte (recuperação assistida).
    email_configured = bool(_env("SMTP_HOST", "DROIDPULSE_SMTP_HOST"))
    return {
        "message": "Se o e-mail estiver cadastrado, a recuperação será feita com o suporte. Por segurança, não confirmamos se a conta existe.",
        "email_configured": email_configured,
        "instructions": "Fale com o suporte informando o e-mail da conta para recuperar o acesso com verificação manual.",
        "support": support_config(),
    }


@app.post("/customer/reset-password")
def customer_reset_password() -> dict:
    # Sem e-mail configurado não emitimos token de recuperação; o suporte
    # faz a recuperação assistida (ver /customer/forgot-password).
    raise HTTPException(
        status_code=501,
        detail="Recuperação por token não habilitada neste ambiente. Fale com o suporte para recuperar o acesso com verificação manual.",
    )


@app.get("/customer/usage")
def customer_usage(customer: dict = Depends(require_customer)) -> dict:
    with db() as conn:
        orders = conn.execute("SELECT * FROM orders WHERE customer_id = ? ORDER BY id DESC", (customer["id"],)).fetchall()
        licenses = conn.execute("SELECT * FROM licenses WHERE customer_id = ? ORDER BY id DESC", (customer["id"],)).fetchall()
        devices = conn.execute(
            "SELECT d.* FROM devices d JOIN licenses l ON l.id = d.license_id WHERE l.customer_id = ? ORDER BY d.id",
            (customer["id"],),
        ).fetchall()
        tasks = conn.execute("SELECT status, COUNT(*) AS total FROM tasks WHERE customer_id = ? GROUP BY status", (customer["id"],)).fetchall()
    current_order = next((row for row in orders if effective_order_status(row) in {"active", "suspended"}), orders[0] if orders else None)
    license_row = licenses[0] if licenses else None
    plan = PLAN_BY_CODE.get(current_order["plan_code"]) if current_order else None
    if plan is None and license_row:
        plan = next((p for p in PLANS if p["max_devices"] == license_row["max_devices"]), None)
    by_status = {row["status"]: int(row["total"]) for row in tasks}
    expires_at = license_row["expires_at"] if license_row else (current_order.get("current_period_end") if current_order else None)
    return {
        "customer": profile_dict(customer),
        "plan": public_plan(plan) if plan else None,
        "subscription": order_dict(current_order) if current_order else None,
        "license": license_dict(license_row, include_key=False) if license_row else None,
        "devices": {
            "total": len(devices),
            "limit": int(license_row["max_devices"]) if license_row else (int(plan["max_devices"]) if plan else 0),
            "running": sum(1 for d in devices if d["status"] == "running"),
            "stopped": sum(1 for d in devices if d["status"] == "stopped"),
            "disabled": sum(1 for d in devices if d["status"] == "disabled"),
        },
        "tasks": {"total": sum(by_status.values()), "by_status": by_status},
        "days_remaining": max(0, (parse_dt(expires_at) - now()).days) if expires_at else 0,
        "expires_at": expires_at,
        "support": support_config(),
        "provider_mode": PROVIDER_MODE,
        "simulated": PROVIDER_MODE == "simulated",
    }


def _provision_devices(conn: Connection, license_row: dict, count: int) -> None:
    created = iso(now())
    existing = conn.execute("SELECT * FROM devices WHERE license_id = ? ORDER BY id", (license_row["id"],)).fetchall()
    for index in range(len(existing), count):
        conn.execute(
            """
            INSERT INTO devices (
                license_id, instance_uid, adb_port, city_target, current_lat, current_lon,
                current_proxy_city, created_at, provider, provider_status, proxy_status, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                license_row["id"],
                f"dp-{license_row['id']}-{index + 1}-{secrets.token_hex(3)}",
                5555 + index,
                license_row["city_target"],
                license_row["base_lat"],
                license_row["base_lon"],
                license_row["city_target"],
                created,
                PROVIDER_MODE,
                "simulated" if PROVIDER_MODE == "simulated" else "not_provisioned",
                "simulated" if PROVIDER_MODE == "simulated" else "not_configured",
                created,
            ),
        )
    # Downgrade: aparelhos acima do limite ficam disabled (sem apagar dados);
    # upgrade reativa os que voltarem a caber no plano.
    devices = conn.execute("SELECT * FROM devices WHERE license_id = ? ORDER BY id", (license_row["id"],)).fetchall()
    for position, device in enumerate(devices):
        if position >= count and device["status"] != "disabled":
            conn.execute("UPDATE devices SET status = 'disabled', updated_at = ? WHERE id = ?", (created, device["id"]))
        elif position < count and device["status"] == "disabled":
            conn.execute("UPDATE devices SET status = 'stopped', updated_at = ? WHERE id = ?", (created, device["id"]))


def _activate_order(conn: Connection, order: dict, days_valid: int, keep_suspended: bool = False) -> tuple[dict, bool]:
    """Cria a licença do pedido ou renova a licença existente do cliente."""
    customer = conn.execute("SELECT * FROM customers WHERE id = ?", (order["customer_id"],)).fetchone()
    license_row = None
    if order.get("license_id"):
        license_row = conn.execute("SELECT * FROM licenses WHERE id = ?", (order["license_id"],)).fetchone()
    if license_row is None:
        license_row = conn.execute(
            "SELECT * FROM licenses WHERE customer_id = ? AND status != 'cancelled' ORDER BY id DESC LIMIT 1",
            (order["customer_id"],),
        ).fetchone()
    current = now()
    created_license = False
    if license_row is None:
        expires = current + timedelta(days=days_valid)
        cursor = conn.execute(
            """
            INSERT INTO licenses (
                client_email, license_key, max_devices, status, city_target, base_lat, base_lon,
                created_at, expires_at, customer_id, activated_at, plan_code, source_order_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                customer["email"], "drp_" + secrets.token_urlsafe(24), order["max_devices"],
                "suspended" if keep_suspended else "active", order["city_target"], order["base_lat"],
                order["base_lon"], iso(current), iso(expires), customer["id"], iso(current),
                order["plan_code"], order["id"],
            ),
        )
        license_row = conn.execute("SELECT * FROM licenses WHERE id = ?", (cursor.lastrowid,)).fetchone()
        created_license = True
    else:
        base = max(current, parse_dt(license_row["expires_at"]))
        expires = base + timedelta(days=days_valid)
        conn.execute(
            """
            UPDATE licenses SET client_email = ?, max_devices = ?, status = ?, expires_at = ?,
                customer_id = ?, activated_at = COALESCE(activated_at, ?), plan_code = ?, source_order_id = ?
            WHERE id = ?
            """,
            (
                customer["email"], order["max_devices"], "suspended" if keep_suspended else "active",
                iso(expires), customer["id"], iso(current), order["plan_code"], order["id"], license_row["id"],
            ),
        )
        license_row = conn.execute("SELECT * FROM licenses WHERE id = ?", (license_row["id"],)).fetchone()
    _provision_devices(conn, license_row, int(order["max_devices"]))
    period_end = license_row["expires_at"]
    period_start = iso(parse_dt(period_end) - timedelta(days=days_valid))
    conn.execute(
        """
        UPDATE orders SET status = ?, license_id = ?, current_period_start = ?, current_period_end = ?,
            approved_at = COALESCE(approved_at, ?), approved_by = 'admin', updated_at = ?
        WHERE id = ?
        """,
        ("suspended" if keep_suspended else "active", license_row["id"], period_start, period_end, iso(current), iso(current), order["id"]),
    )
    # Outros pedidos ativos da mesma licença acompanham o novo vencimento.
    conn.execute(
        "UPDATE orders SET current_period_end = ?, updated_at = ? WHERE license_id = ? AND status = 'active' AND id != ?",
        (period_end, iso(current), license_row["id"], order["id"]),
    )
    return license_row, created_license


def _admin_order(conn: Connection, order_id: int) -> dict:
    row = conn.execute(
        """
        SELECT o.*, c.email AS customer_email, c.name AS customer_name
        FROM orders o JOIN customers c ON c.id = o.customer_id WHERE o.id = ?
        """,
        (order_id,),
    ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Pedido não encontrado")
    return row


@app.get("/admin/orders", dependencies=[Depends(require_admin)])
def admin_orders(status: str | None = Query(default=None), page: int = Query(1, ge=1), page_size: int = Query(100, ge=1, le=500)) -> dict:
    if status is not None and status not in ORDER_STATUSES:
        raise HTTPException(status_code=422, detail="Status de pedido inválido")
    init_db()
    with db() as conn:
        rows = conn.execute(
            """
            SELECT o.*, c.email AS customer_email, c.name AS customer_name
            FROM orders o JOIN customers c ON c.id = o.customer_id ORDER BY o.id DESC
            """
        ).fetchall()
    items = [order_dict(row, admin_view=True) for row in rows]
    if status:
        items = [item for item in items if item["status"] == status]
    return paginate(items, page, page_size)


@app.get("/admin/orders/{order_id}", dependencies=[Depends(require_admin)])
def admin_order_detail(order_id: int) -> dict:
    init_db()
    with db() as conn:
        row = _admin_order(conn, order_id)
    return order_dict(row, admin_view=True)


@app.post("/admin/orders/{order_id}/approve", dependencies=[Depends(require_admin)])
def admin_approve_order(order_id: int, payload: AdminOrderAction | None = None) -> dict:
    init_db()
    with db() as conn:
        order = _admin_order(conn, order_id)
        status = effective_order_status(order)
        if status == "active":
            return order_dict(order, admin_view=True)  # idempotente: não estende de novo
        if status not in {"pending_payment", "pending_approval", "expired"}:
            raise HTTPException(status_code=409, detail="Pedido não pode ser aprovado neste status")
        days = _action_days(payload) or int(order["duration_days"])
        license_row, created_license = _activate_order(conn, order, days)
        if payload and payload.note:
            conn.execute("UPDATE orders SET admin_note = ? WHERE id = ?", (payload.note, order_id))
        updated = _admin_order(conn, order_id)
        audit(conn, "admin", "admin", "order.approved", "order", order_id, {"license_id": license_row["id"], "license_created": created_license, "days_valid": days})
    result = order_dict(updated, admin_view=True)
    result["license"] = license_dict(license_row)
    return result


@app.post("/admin/orders/{order_id}/renew", dependencies=[Depends(require_admin)])
def admin_renew_order(order_id: int, payload: AdminOrderAction | None = None) -> dict:
    init_db()
    with db() as conn:
        order = _admin_order(conn, order_id)
        status = effective_order_status(order)
        if status in {"pending_payment", "pending_approval", "cancelled"} or not order.get("license_id"):
            raise HTTPException(status_code=409, detail="Renovação exige pedido já aprovado; use approve para ativar")
        days = _action_days(payload) or int(order["duration_days"])
        license_row, _created = _activate_order(conn, order, days, keep_suspended=status == "suspended")
        updated = _admin_order(conn, order_id)
        audit(conn, "admin", "admin", "order.renewed", "order", order_id, {"license_id": license_row["id"], "days_valid": days})
    result = order_dict(updated, admin_view=True)
    result["license"] = license_dict(license_row)
    return result


@app.post("/admin/orders/{order_id}/suspend", dependencies=[Depends(require_admin)])
def admin_suspend_order(order_id: int, payload: AdminOrderAction | None = None) -> dict:
    init_db()
    with db() as conn:
        order = _admin_order(conn, order_id)
        if effective_order_status(order) not in {"active", "expired"}:
            raise HTTPException(status_code=409, detail="Só é possível suspender pedido ativo")
        conn.execute("UPDATE orders SET status = 'suspended', suspended_at = ?, admin_note = COALESCE(?, admin_note), updated_at = ? WHERE id = ?", (iso(now()), payload.reason or payload.note if payload else None, iso(now()), order_id))
        if order.get("license_id"):
            conn.execute("UPDATE licenses SET status = 'suspended' WHERE id = ?", (order["license_id"],))
            conn.execute("UPDATE orders SET status = 'suspended', suspended_at = ?, updated_at = ? WHERE license_id = ? AND status = 'active' AND id != ?", (iso(now()), iso(now()), order["license_id"], order_id))
        updated = _admin_order(conn, order_id)
        audit(conn, "admin", "admin", "order.suspended", "order", order_id, {"license_id": order.get("license_id")})
    return order_dict(updated, admin_view=True)


@app.post("/admin/orders/{order_id}/reactivate", dependencies=[Depends(require_admin)])
def admin_reactivate_order(order_id: int) -> dict:
    init_db()
    with db() as conn:
        order = _admin_order(conn, order_id)
        if order["status"] != "suspended":
            raise HTTPException(status_code=409, detail="Pedido não está suspenso")
        if order.get("current_period_end") and parse_dt(order["current_period_end"]) <= now():
            raise HTTPException(status_code=409, detail="Período vencido; renove o pedido antes de reativar")
        conn.execute("UPDATE orders SET status = 'active', suspended_at = NULL, updated_at = ? WHERE id = ?", (iso(now()), order_id))
        if order.get("license_id"):
            conn.execute("UPDATE licenses SET status = 'active' WHERE id = ?", (order["license_id"],))
            conn.execute("UPDATE orders SET status = 'active', suspended_at = NULL, updated_at = ? WHERE license_id = ? AND status = 'suspended' AND id != ?", (iso(now()), order["license_id"], order_id))
        updated = _admin_order(conn, order_id)
        audit(conn, "admin", "admin", "order.reactivated", "order", order_id, {"license_id": order.get("license_id")})
    return order_dict(updated, admin_view=True)


@app.post("/admin/orders/{order_id}/reject", dependencies=[Depends(require_admin)])
def admin_reject_order(order_id: int, payload: AdminOrderAction | None = None) -> dict:
    init_db()
    with db() as conn:
        order = _admin_order(conn, order_id)
        if order["status"] not in {"pending_payment", "pending_approval"}:
            raise HTTPException(status_code=409, detail="Só é possível recusar pedido aguardando pagamento/aprovação; use suspend/cancel para plano ativo")
        conn.execute("UPDATE orders SET status = 'cancelled', cancelled_at = ?, admin_note = COALESCE(?, admin_note), updated_at = ? WHERE id = ?", (iso(now()), payload.reason or payload.note if payload else None, iso(now()), order_id))
        updated = _admin_order(conn, order_id)
        audit(conn, "admin", "admin", "order.rejected", "order", order_id, {})
    return order_dict(updated, admin_view=True)


@app.post("/admin/orders/{order_id}/cancel", dependencies=[Depends(require_admin)])
def admin_cancel_order(order_id: int, payload: AdminOrderAction | None = None) -> dict:
    init_db()
    with db() as conn:
        order = _admin_order(conn, order_id)
        if order["status"] == "cancelled":
            return order_dict(order, admin_view=True)
        conn.execute("UPDATE orders SET status = 'cancelled', cancelled_at = ?, admin_note = COALESCE(?, admin_note), updated_at = ? WHERE id = ?", (iso(now()), payload.reason or payload.note if payload else None, iso(now()), order_id))
        if order.get("license_id"):
            conn.execute("UPDATE licenses SET status = 'cancelled' WHERE id = ?", (order["license_id"],))
        updated = _admin_order(conn, order_id)
        audit(conn, "admin", "admin", "order.cancelled", "order", order_id, {"license_id": order.get("license_id")})
    return order_dict(updated, admin_view=True)


def _admin_license(conn: Connection, license_id: int) -> dict:
    row = conn.execute("SELECT * FROM licenses WHERE id = ?", (license_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Licença não encontrada")
    return row


@app.post("/admin/licenses/{license_id}/suspend", dependencies=[Depends(require_admin)])
def admin_suspend_license(license_id: int, payload: AdminOrderAction | None = None) -> dict:
    init_db()
    with db() as conn:
        row = _admin_license(conn, license_id)
        if row["status"] == "cancelled":
            raise HTTPException(status_code=409, detail="Licença cancelada não pode ser suspensa")
        conn.execute("UPDATE licenses SET status = 'suspended' WHERE id = ?", (license_id,))
        conn.execute("UPDATE orders SET status = 'suspended', suspended_at = ?, updated_at = ? WHERE license_id = ? AND status = 'active'", (iso(now()), iso(now()), license_id))
        updated = _admin_license(conn, license_id)
        audit(conn, "admin", "admin", "license.suspended", "license", license_id, {})
    return license_dict(updated)


@app.post("/admin/licenses/{license_id}/reactivate", dependencies=[Depends(require_admin)])
@app.post("/admin/licenses/{license_id}/activate", dependencies=[Depends(require_admin)])
def admin_reactivate_license(license_id: int) -> dict:
    init_db()
    with db() as conn:
        row = _admin_license(conn, license_id)
        if row["status"] != "suspended":
            raise HTTPException(status_code=409, detail="Licença não está suspensa")
        if parse_dt(row["expires_at"]) <= now():
            raise HTTPException(status_code=409, detail="Licença vencida; renove antes de reativar")
        conn.execute("UPDATE licenses SET status = 'active' WHERE id = ?", (license_id,))
        conn.execute("UPDATE orders SET status = 'active', suspended_at = NULL, updated_at = ? WHERE license_id = ? AND status = 'suspended'", (iso(now()), license_id))
        updated = _admin_license(conn, license_id)
        audit(conn, "admin", "admin", "license.reactivated", "license", license_id, {})
    return license_dict(updated)


@app.post("/admin/licenses/{license_id}/renew", dependencies=[Depends(require_admin)])
def admin_renew_license(license_id: int, payload: AdminOrderAction | None = None) -> dict:
    init_db()
    days = _action_days(payload) or 30
    with db() as conn:
        row = _admin_license(conn, license_id)
        if row["status"] == "cancelled":
            raise HTTPException(status_code=409, detail="Licença cancelada não pode ser renovada")
        expires = max(now(), parse_dt(row["expires_at"])) + timedelta(days=days)
        conn.execute("UPDATE licenses SET expires_at = ? WHERE id = ?", (iso(expires), license_id))
        conn.execute("UPDATE orders SET current_period_end = ?, updated_at = ? WHERE license_id = ? AND status IN ('active', 'suspended')", (iso(expires), iso(now()), license_id))
        updated = _admin_license(conn, license_id)
        audit(conn, "admin", "admin", "license.renewed", "license", license_id, {"days_valid": days})
    return license_dict(updated)


@app.get("/admin/audit-log", dependencies=[Depends(require_admin)])
def admin_audit_log(entity_type: str | None = Query(default=None), entity_id: int | None = Query(default=None), page: int = Query(1, ge=1), page_size: int = Query(100, ge=1, le=500)) -> dict:
    init_db()
    with db() as conn:
        rows = conn.execute("SELECT * FROM audit_log ORDER BY id DESC").fetchall()
    items = []
    for row in rows:
        if entity_type and row["entity_type"] != entity_type:
            continue
        if entity_id is not None and row["entity_id"] != entity_id:
            continue
        item = dict(row)
        try:
            item["details"] = json.loads(item.pop("details_json") or "{}")
        except json.JSONDecodeError:
            item["details"] = {}
        items.append(item)
    return paginate(items, page, page_size)


# ---------------------------------------------------------------------------
# Suporte/tickets e visão administrativa interligada: tudo no mesmo banco,
# então cadastro/pedido/tarefa/ticket do cliente aparece no admin e qualquer
# ação do admin (aprovar, suspender, proxy, status) reflete no cliente.
# ---------------------------------------------------------------------------

TICKET_STATUSES = {"open", "answered", "closed"}


class TicketCreate(BaseModel):
    subject: str = Field(min_length=3, max_length=200)
    message: str | None = Field(default=None, min_length=1, max_length=5000)
    body: str | None = Field(default=None, min_length=1, max_length=5000)
    category: str = Field(default="general", max_length=50)
    priority: Literal["low", "normal", "high"] = "normal"
    order_id: int | None = None
    device_id: int | None = None


class TicketMessageCreate(BaseModel):
    message: str | None = Field(default=None, min_length=1, max_length=5000)
    body: str | None = Field(default=None, min_length=1, max_length=5000)


class TicketPatch(BaseModel):
    status: Literal["open", "answered", "closed"] | None = None
    priority: Literal["low", "normal", "high"] | None = None


class AdminCustomerPatch(BaseModel):
    status: Literal["active", "suspended"] | None = None
    name: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=30)


class DeviceStatusPatch(BaseModel):
    status: Literal["stopped", "running", "starting", "stopping", "error", "disabled"]


def _message_body(payload: TicketCreate | TicketMessageCreate) -> str:
    body = (payload.message or payload.body or "").strip()
    if not body:
        raise HTTPException(status_code=422, detail="Informe message com o texto da mensagem")
    return body


def ticket_dict(conn: Connection, row: dict, include_messages: bool = False, admin_view: bool = False) -> dict:
    result: dict[str, Any] = {
        "id": row["id"],
        "customer_id": row["customer_id"],
        "subject": row["subject"],
        "category": row["category"],
        "status": row["status"],
        "priority": row["priority"],
        "order_id": row.get("order_id"),
        "device_id": row.get("device_id"),
        "last_message_at": row.get("last_message_at"),
        "closed_at": row.get("closed_at"),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }
    if admin_view:
        result["customer_email"] = row.get("customer_email")
        result["customer_name"] = row.get("customer_name")
    if include_messages:
        messages = conn.execute(
            "SELECT * FROM support_messages WHERE ticket_id = ? ORDER BY id", (row["id"],)
        ).fetchall()
        result["messages"] = [dict(message) for message in messages]
    return result


def _own_ticket(conn: Connection, customer_id: int, ticket_id: int) -> dict:
    row = conn.execute(
        "SELECT * FROM support_tickets WHERE id = ? AND customer_id = ?", (ticket_id, customer_id)
    ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Ticket não encontrado")
    return row


def _admin_ticket(conn: Connection, ticket_id: int) -> dict:
    row = conn.execute(
        """
        SELECT t.*, c.email AS customer_email, c.name AS customer_name
        FROM support_tickets t JOIN customers c ON c.id = t.customer_id WHERE t.id = ?
        """,
        (ticket_id,),
    ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Ticket não encontrado")
    return row


def _add_ticket_message(conn: Connection, ticket: dict, author_type: str, author_id: Any, body: str, new_status: str) -> dict:
    created = iso(now())
    conn.execute(
        "INSERT INTO support_messages (ticket_id, author_type, author_id, body, created_at) VALUES (?, ?, ?, ?, ?)",
        (ticket["id"], author_type, str(author_id), body, created),
    )
    conn.execute(
        "UPDATE support_tickets SET status = ?, last_message_at = ?, closed_at = NULL, updated_at = ? WHERE id = ?",
        (new_status, created, created, ticket["id"]),
    )
    return conn.execute("SELECT * FROM support_tickets WHERE id = ?", (ticket["id"],)).fetchone()


@app.post("/customer/support/tickets", status_code=201)
@app.post("/customer/tickets", status_code=201)
def customer_create_ticket(payload: TicketCreate, customer: dict = Depends(require_customer)) -> dict:
    body = _message_body(payload)
    created = iso(now())
    with db() as conn:
        if payload.order_id is not None:
            _own_order(conn, int(customer["id"]), payload.order_id)
        if payload.device_id is not None:
            owned = conn.execute(
                "SELECT d.id FROM devices d JOIN licenses l ON l.id = d.license_id WHERE d.id = ? AND l.customer_id = ?",
                (payload.device_id, customer["id"]),
            ).fetchone()
            if not owned:
                raise HTTPException(status_code=404, detail="Dispositivo não encontrado")
        cursor = conn.execute(
            """
            INSERT INTO support_tickets (customer_id, subject, category, status, priority, order_id, device_id, last_message_at, created_at, updated_at)
            VALUES (?, ?, ?, 'open', ?, ?, ?, ?, ?, ?)
            """,
            (customer["id"], payload.subject.strip(), payload.category, payload.priority, payload.order_id, payload.device_id, created, created, created),
        )
        ticket_id = int(cursor.lastrowid)
        conn.execute(
            "INSERT INTO support_messages (ticket_id, author_type, author_id, body, created_at) VALUES (?, 'customer', ?, ?, ?)",
            (ticket_id, str(customer["id"]), body, created),
        )
        row = conn.execute("SELECT * FROM support_tickets WHERE id = ?", (ticket_id,)).fetchone()
        audit(conn, "customer", customer["id"], "ticket.created", "ticket", ticket_id, {"subject": payload.subject.strip()[:120]})
        return ticket_dict(conn, row, include_messages=True)


@app.get("/customer/support/tickets")
@app.get("/customer/tickets")
def customer_tickets(customer: dict = Depends(require_customer), status: str | None = Query(default=None), page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200)) -> dict:
    if status is not None and status not in TICKET_STATUSES:
        raise HTTPException(status_code=422, detail="Status de ticket inválido")
    with db() as conn:
        rows = conn.execute("SELECT * FROM support_tickets WHERE customer_id = ? ORDER BY id DESC", (customer["id"],)).fetchall()
        items = [ticket_dict(conn, row) for row in rows if not status or row["status"] == status]
    return paginate(items, page, page_size)


@app.get("/customer/support/tickets/{ticket_id}")
@app.get("/customer/tickets/{ticket_id}")
def customer_ticket_detail(ticket_id: int, customer: dict = Depends(require_customer)) -> dict:
    with db() as conn:
        row = _own_ticket(conn, int(customer["id"]), ticket_id)
        return ticket_dict(conn, row, include_messages=True)


@app.post("/customer/support/tickets/{ticket_id}/messages", status_code=201)
@app.post("/customer/tickets/{ticket_id}/messages", status_code=201)
def customer_ticket_message(ticket_id: int, payload: TicketMessageCreate, customer: dict = Depends(require_customer)) -> dict:
    body = _message_body(payload)
    with db() as conn:
        row = _own_ticket(conn, int(customer["id"]), ticket_id)
        updated = _add_ticket_message(conn, row, "customer", customer["id"], body, "open")
        audit(conn, "customer", customer["id"], "ticket.message", "ticket", ticket_id, {})
        return ticket_dict(conn, updated, include_messages=True)


@app.post("/customer/support/tickets/{ticket_id}/close")
@app.post("/customer/tickets/{ticket_id}/close")
def customer_close_ticket(ticket_id: int, customer: dict = Depends(require_customer)) -> dict:
    with db() as conn:
        _own_ticket(conn, int(customer["id"]), ticket_id)
        conn.execute(
            "UPDATE support_tickets SET status = 'closed', closed_at = ?, updated_at = ? WHERE id = ?",
            (iso(now()), iso(now()), ticket_id),
        )
        row = conn.execute("SELECT * FROM support_tickets WHERE id = ?", (ticket_id,)).fetchone()
        audit(conn, "customer", customer["id"], "ticket.closed", "ticket", ticket_id, {})
        return ticket_dict(conn, row, include_messages=True)


@app.get("/admin/support/tickets", dependencies=[Depends(require_admin)])
@app.get("/admin/tickets", dependencies=[Depends(require_admin)])
def admin_tickets(status: str | None = Query(default=None), customer_id: int | None = Query(default=None), page: int = Query(1, ge=1), page_size: int = Query(100, ge=1, le=500)) -> dict:
    if status is not None and status not in TICKET_STATUSES:
        raise HTTPException(status_code=422, detail="Status de ticket inválido")
    init_db()
    with db() as conn:
        rows = conn.execute(
            """
            SELECT t.*, c.email AS customer_email, c.name AS customer_name
            FROM support_tickets t JOIN customers c ON c.id = t.customer_id ORDER BY t.id DESC
            """
        ).fetchall()
        items = [
            ticket_dict(conn, row, admin_view=True)
            for row in rows
            if (not status or row["status"] == status) and (customer_id is None or int(row["customer_id"]) == customer_id)
        ]
    return paginate(items, page, page_size)


@app.get("/admin/support/tickets/{ticket_id}", dependencies=[Depends(require_admin)])
@app.get("/admin/tickets/{ticket_id}", dependencies=[Depends(require_admin)])
def admin_ticket_detail(ticket_id: int) -> dict:
    init_db()
    with db() as conn:
        row = _admin_ticket(conn, ticket_id)
        return ticket_dict(conn, row, include_messages=True, admin_view=True)


@app.post("/admin/support/tickets/{ticket_id}/messages", dependencies=[Depends(require_admin)], status_code=201)
@app.post("/admin/tickets/{ticket_id}/messages", dependencies=[Depends(require_admin)], status_code=201)
def admin_ticket_message(ticket_id: int, payload: TicketMessageCreate) -> dict:
    body = _message_body(payload)
    init_db()
    with db() as conn:
        row = _admin_ticket(conn, ticket_id)
        updated = _add_ticket_message(conn, row, "admin", "admin", body, "answered")
        refreshed = _admin_ticket(conn, ticket_id)
        audit(conn, "admin", "admin", "ticket.replied", "ticket", ticket_id, {})
        return ticket_dict(conn, refreshed, include_messages=True, admin_view=True)


@app.patch("/admin/support/tickets/{ticket_id}", dependencies=[Depends(require_admin)])
@app.patch("/admin/tickets/{ticket_id}", dependencies=[Depends(require_admin)])
def admin_patch_ticket(ticket_id: int, payload: TicketPatch) -> dict:
    init_db()
    with db() as conn:
        row = _admin_ticket(conn, ticket_id)
        status = payload.status or row["status"]
        priority = payload.priority or row["priority"]
        closed_at = iso(now()) if status == "closed" else None
        conn.execute(
            "UPDATE support_tickets SET status = ?, priority = ?, closed_at = ?, updated_at = ? WHERE id = ?",
            (status, priority, closed_at, iso(now()), ticket_id),
        )
        refreshed = _admin_ticket(conn, ticket_id)
        audit(conn, "admin", "admin", "ticket.updated", "ticket", ticket_id, {"status": status, "priority": priority})
        return ticket_dict(conn, refreshed, include_messages=True, admin_view=True)


@app.post("/admin/support/tickets/{ticket_id}/close", dependencies=[Depends(require_admin)])
@app.post("/admin/tickets/{ticket_id}/close", dependencies=[Depends(require_admin)])
def admin_close_ticket(ticket_id: int) -> dict:
    return admin_patch_ticket(ticket_id, TicketPatch(status="closed"))


def _admin_customer_summary(conn: Connection, customer: dict) -> dict:
    orders = conn.execute("SELECT * FROM orders WHERE customer_id = ? ORDER BY id DESC", (customer["id"],)).fetchall()
    licenses = conn.execute("SELECT * FROM licenses WHERE customer_id = ? ORDER BY id DESC", (customer["id"],)).fetchall()
    devices = conn.execute(
        "SELECT d.* FROM devices d JOIN licenses l ON l.id = d.license_id WHERE l.customer_id = ? ORDER BY d.id",
        (customer["id"],),
    ).fetchall()
    tasks = conn.execute("SELECT status, COUNT(*) AS total FROM tasks WHERE customer_id = ? GROUP BY status", (customer["id"],)).fetchall()
    tickets = conn.execute("SELECT status, COUNT(*) AS total FROM support_tickets WHERE customer_id = ? GROUP BY status", (customer["id"],)).fetchall()
    latest_order = orders[0] if orders else None
    return {
        **profile_dict(customer),
        "orders_count": len(orders),
        "licenses_count": len(licenses),
        "devices_count": len(devices),
        "running_devices": sum(1 for d in devices if d["status"] == "running"),
        "tasks_by_status": {row["status"]: int(row["total"]) for row in tasks},
        "tickets_by_status": {row["status"]: int(row["total"]) for row in tickets},
        "open_tickets": sum(int(row["total"]) for row in tickets if row["status"] in {"open", "answered"}),
        "latest_order": (
            {"id": latest_order["id"], "plan_code": latest_order["plan_code"], "status": effective_order_status(latest_order)}
            if latest_order else None
        ),
        "plan_code": latest_order["plan_code"] if latest_order else (licenses[0].get("plan_code") if licenses else None),
    }


@app.get("/admin/customers", dependencies=[Depends(require_admin)])
def admin_customers(search: str | None = Query(default=None), page: int = Query(1, ge=1), page_size: int = Query(100, ge=1, le=500)) -> dict:
    init_db()
    with db() as conn:
        rows = conn.execute("SELECT * FROM customers ORDER BY id DESC").fetchall()
        items = [_admin_customer_summary(conn, row) for row in rows]
    if search:
        needle = search.strip().lower()
        items = [item for item in items if needle in item["email"].lower() or needle in (item.get("name") or "").lower()]
    return paginate(items, page, page_size)


@app.get("/admin/customers/{customer_id}", dependencies=[Depends(require_admin)])
def admin_customer_detail(customer_id: int) -> dict:
    init_db()
    with db() as conn:
        customer = conn.execute("SELECT * FROM customers WHERE id = ?", (customer_id,)).fetchone()
        if not customer:
            raise HTTPException(status_code=404, detail="Cliente não encontrado")
        orders = conn.execute("SELECT * FROM orders WHERE customer_id = ? ORDER BY id DESC", (customer_id,)).fetchall()
        licenses = conn.execute("SELECT * FROM licenses WHERE customer_id = ? ORDER BY id DESC", (customer_id,)).fetchall()
        devices = conn.execute(
            "SELECT d.* FROM devices d JOIN licenses l ON l.id = d.license_id WHERE l.customer_id = ? ORDER BY d.id",
            (customer_id,),
        ).fetchall()
        tasks = conn.execute("SELECT * FROM tasks WHERE customer_id = ? ORDER BY id DESC LIMIT 50", (customer_id,)).fetchall()
        tickets = conn.execute("SELECT * FROM support_tickets WHERE customer_id = ? ORDER BY id DESC", (customer_id,)).fetchall()
        return {
            "customer": _admin_customer_summary(conn, customer),
            "orders": [order_dict(row, admin_view=True) for row in orders],
            "licenses": [license_dict(row) for row in licenses],
            "devices": [device_dict(row) for row in devices],
            "tasks": [task_dict(row) for row in tasks],
            "tickets": [ticket_dict(conn, row, admin_view=True) for row in tickets],
        }


@app.patch("/admin/customers/{customer_id}", dependencies=[Depends(require_admin)])
def admin_patch_customer(customer_id: int, payload: AdminCustomerPatch) -> dict:
    init_db()
    with db() as conn:
        customer = conn.execute("SELECT * FROM customers WHERE id = ?", (customer_id,)).fetchone()
        if not customer:
            raise HTTPException(status_code=404, detail="Cliente não encontrado")
        status = payload.status or customer["status"]
        name = payload.name if "name" in payload.model_fields_set else customer.get("name")
        phone = payload.phone if "phone" in payload.model_fields_set else customer.get("phone")
        conn.execute(
            "UPDATE customers SET status = ?, name = ?, phone = ?, updated_at = ? WHERE id = ?",
            (status, name, phone, iso(now()), customer_id),
        )
        updated = conn.execute("SELECT * FROM customers WHERE id = ?", (customer_id,)).fetchone()
        audit(conn, "admin", "admin", "customer.updated", "customer", customer_id, {"status": status})
        return {"customer": _admin_customer_summary(conn, updated)}


@app.patch("/admin/devices/{device_id}", dependencies=[Depends(require_admin)])
@app.post("/admin/devices/{device_id}/status", dependencies=[Depends(require_admin)])
def admin_set_device_status(device_id: int, payload: DeviceStatusPatch) -> dict:
    init_db()
    with db() as conn:
        row = conn.execute("SELECT * FROM devices WHERE id = ?", (device_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Dispositivo não encontrado")
        conn.execute(
            "UPDATE devices SET status = ?, last_heartbeat = ?, updated_at = ? WHERE id = ?",
            (payload.status, iso(now()), iso(now()), device_id),
        )
        updated = conn.execute("SELECT * FROM devices WHERE id = ?", (device_id,)).fetchone()
        audit(conn, "admin", "admin", "device.status_changed", "device", device_id, {"from": row["status"], "to": payload.status})
    return device_dict(updated)


@app.get("/admin/overview", dependencies=[Depends(require_admin)])
@app.get("/admin/status", dependencies=[Depends(require_admin)])
def admin_overview() -> dict:
    init_db()
    with db() as conn:
        orders = conn.execute("SELECT * FROM orders").fetchall()
        licenses = conn.execute("SELECT * FROM licenses").fetchall()
        devices = conn.execute("SELECT * FROM devices").fetchall()
        tasks = conn.execute("SELECT status, COUNT(*) AS total FROM tasks GROUP BY status").fetchall()
        tickets = conn.execute("SELECT status, COUNT(*) AS total FROM support_tickets GROUP BY status").fetchall()
        customers = conn.execute("SELECT status, COUNT(*) AS total FROM customers GROUP BY status").fetchall()
    orders_by_status: dict[str, int] = {}
    for order in orders:
        status = effective_order_status(order)
        orders_by_status[status] = orders_by_status.get(status, 0) + 1
    current = now()
    return {
        "customers": {"total": sum(int(r["total"]) for r in customers), "by_status": {r["status"]: int(r["total"]) for r in customers}},
        "orders": {"total": len(orders), "by_status": orders_by_status},
        "licenses": {
            "total": len(licenses),
            "active": sum(1 for r in licenses if r["status"] == "active" and parse_dt(r["expires_at"]) > current),
            "suspended": sum(1 for r in licenses if r["status"] == "suspended"),
            "expired": sum(1 for r in licenses if parse_dt(r["expires_at"]) <= current),
        },
        "devices": {
            "total": len(devices),
            "by_status": {status: sum(1 for d in devices if d["status"] == status) for status in sorted({d["status"] for d in devices})},
            "by_provider": {provider: sum(1 for d in devices if (d.get("provider") or "simulated") == provider) for provider in sorted({(d.get("provider") or "simulated") for d in devices})},
        },
        "tasks": {"by_status": {r["status"]: int(r["total"]) for r in tasks}},
        "tickets": {"by_status": {r["status"]: int(r["total"]) for r in tickets}, "open": sum(int(r["total"]) for r in tickets if r["status"] in {"open", "answered"})},
        "pix_configured": bool(pix_config()["key"]),
        "support": support_config(),
        "provider_mode": PROVIDER_MODE,
        "simulated": PROVIDER_MODE == "simulated",
    }


@app.get("/admin/stats", dependencies=[Depends(require_admin)])
def stats() -> dict:
    init_db()
    with db() as conn:
        licenses = conn.execute("SELECT * FROM licenses").fetchall()
        devices = conn.execute("SELECT * FROM devices").fetchall()
        shifts = conn.execute("SELECT * FROM shifts").fetchall()
        tasks = conn.execute("SELECT * FROM tasks").fetchall()
        customers = conn.execute("SELECT * FROM customers").fetchall()
        orders = conn.execute("SELECT * FROM orders").fetchall()
        tickets = conn.execute("SELECT * FROM support_tickets").fetchall()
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
        "pending_payment_orders": sum(1 for r in orders if r["status"] == "pending_payment"),
        "pending_approval_orders": sum(1 for r in orders if r["status"] == "pending_approval"),
        "active_orders": sum(1 for r in orders if effective_order_status(r) == "active"),
        "open_tickets": sum(1 for r in tickets if r["status"] in {"open", "answered"}),
        "pix_configured": bool(pix_config()["key"]),
        "provider_mode": PROVIDER_MODE,
    }


@app.get("/admin/licenses", dependencies=[Depends(require_admin)])
def list_licenses(page: int = Query(1, ge=1), page_size: int = Query(100, ge=1, le=500)) -> dict:
    init_db()
    with db() as conn:
        rows = conn.execute(
            """
            SELECT l.*, COUNT(d.id) AS active_devices_count, c.email AS customer_email, c.name AS customer_name
            FROM licenses l
            LEFT JOIN devices d ON d.license_id = l.id AND d.status = 'running'
            LEFT JOIN customers c ON c.id = l.customer_id
            GROUP BY l.id, c.email, c.name ORDER BY l.id DESC
            """
        ).fetchall()
    items = []
    for r in rows:
        item = license_dict(r, r["active_devices_count"])
        item["customer_email"] = r.get("customer_email")
        item["customer_name"] = r.get("customer_name")
        items.append(item)
    return paginate(items, page, page_size)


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
def list_devices(
    customer_id: int | None = Query(default=None),
    license_id: int | None = Query(default=None),
    status: str | None = Query(default=None),
    provider: str | None = Query(default=None),
    page: int = Query(1, ge=1),
    page_size: int = Query(100, ge=1, le=500),
) -> dict:
    init_db()
    with db() as conn:
        rows = conn.execute(
            """
            SELECT d.*, l.customer_id AS owner_customer_id, l.client_email AS customer_email,
                   l.status AS license_status, l.plan_code AS plan_code
            FROM devices d JOIN licenses l ON l.id = d.license_id ORDER BY d.id DESC
            """
        ).fetchall()
    items = [
        device_dict(r) for r in rows
        if (customer_id is None or r.get("owner_customer_id") == customer_id)
        and (license_id is None or int(r["license_id"]) == license_id)
        and (not status or r["status"] == status)
        and (not provider or (r.get("provider") or "simulated") == provider)
    ]
    return paginate(items, page, page_size)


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
        audit(conn, "admin", "admin", "device.assigned", "device", device_id,
              {"provider": payload.provider, "proxy_status": payload.proxy_status, "proxy_host": payload.proxy_host})
    return device_dict(row)


@app.get("/admin/tasks", dependencies=[Depends(require_admin)])
def admin_tasks(
    status: str | None = Query(default=None),
    customer_id: int | None = Query(default=None),
    device_id: int | None = Query(default=None),
    page: int = Query(1, ge=1),
    page_size: int = Query(100, ge=1, le=500),
) -> dict:
    init_db()
    with db() as conn:
        rows = conn.execute(
            """
            SELECT t.*, c.email AS customer_email, c.name AS customer_name
            FROM tasks t LEFT JOIN customers c ON c.id = t.customer_id ORDER BY t.id DESC
            """
        ).fetchall()
    items = [
        task_dict(r) for r in rows
        if (not status or r["status"] == status)
        and (customer_id is None or r.get("customer_id") == customer_id)
        and (device_id is None or int(r["device_id"]) == device_id)
    ]
    return paginate(items, page, page_size)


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
