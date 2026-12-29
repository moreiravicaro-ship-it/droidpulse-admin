import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import smtplib
import urllib.request
from email.message import EmailMessage
import sqlite3
import threading
import time
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import ConfigDict, field_validator
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, EmailStr, Field

try:
    from providers import ProviderError, TIKTOK_PACKAGE, get_provider, validate_package, validate_public_https_url
    from portability import APP_VERSION, SCHEMA_VERSION, validate_environment
except ImportError:  # pragma: no cover - execução como pacote
    from backend.providers import ProviderError, TIKTOK_PACKAGE, get_provider, validate_package, validate_public_https_url
    from backend.portability import APP_VERSION, SCHEMA_VERSION, validate_environment

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = Path(os.getenv("DROIDPULSE_DB_PATH", BASE_DIR / "droidpulse.db"))
DATABASE_URL = (os.getenv("DATABASE_URL") or os.getenv("DROIDPULSE_DATABASE_URL") or "").strip()
IS_POSTGRES = DATABASE_URL.startswith(("postgres://", "postgresql://"))
ADMIN_TOKEN = os.getenv("DROIDPULSE_ADMIN_TOKEN", "").strip()
SESSION_SIGNING_KEY = os.getenv("DROIDPULSE_SESSION_SIGNING_KEY", "").strip() or ADMIN_TOKEN
if not ADMIN_TOKEN:
    raise RuntimeError("Defina DROIDPULSE_ADMIN_TOKEN antes de iniciar a API")
_PLACEHOLDER = ("troque", "placeholder", "example.com", "admin@example")
if os.getenv("DROIDPULSE_ENV", "production").strip().lower() == "production" and any(x in (ADMIN_TOKEN + SESSION_SIGNING_KEY + os.getenv("DROIDPULSE_ADMIN_PASSWORD", "")).lower() for x in _PLACEHOLDER):
    raise RuntimeError("Troque os placeholders de segredo antes de subir em produção")
if os.getenv("DROIDPULSE_ENV", "production").strip().lower() == "production" and len(SESSION_SIGNING_KEY) < 32 and os.getenv("DROIDPULSE_ALLOW_WEAK_SIGNING_KEY") != "1":
    raise RuntimeError("DROIDPULSE_SESSION_SIGNING_KEY/DROIDPULSE_ADMIN_TOKEN deve ter pelo menos 32 caracteres em produção")
ADMIN_EMAIL = os.getenv("DROIDPULSE_ADMIN_EMAIL", "").strip().lower()
ADMIN_PASSWORD = os.getenv("DROIDPULSE_ADMIN_PASSWORD", "")
CORS_ORIGINS = [o.strip() for o in os.getenv("DROIDPULSE_CORS_ORIGINS", "http://localhost:3000").split(",") if o.strip()]
PROVIDER_MODE = os.getenv("DROIDPULSE_PROVIDER", "simulated").strip().lower()
ENVIRONMENT = os.getenv("DROIDPULSE_ENV", "production").strip().lower()
TRUST_PROXY = os.getenv("DROIDPULSE_TRUST_PROXY", "0").strip().lower() in {"1", "true", "yes"}
ALLOW_INTERNAL_ADMIN_TOKEN = os.getenv("DROIDPULSE_ALLOW_INTERNAL_ADMIN_TOKEN", "0").strip().lower() in {"1", "true", "yes"}
ADMIN_SESSION_SECONDS = int(os.getenv("DROIDPULSE_ADMIN_SESSION_SECONDS", str(60 * 60 * 2)))
CUSTOMER_SESSION_SECONDS = int(os.getenv("DROIDPULSE_CUSTOMER_SESSION_SECONDS", str(60 * 60 * 8)))
MAX_BODY_BYTES = int(os.getenv("DROIDPULSE_MAX_BODY_BYTES", str(64 * 1024)))
TERMS_VERSION = os.getenv("DROIDPULSE_TERMS_VERSION", "2026-12-28")
INLINE_WORKER = os.getenv("DROIDPULSE_INLINE_WORKER", "1").strip().lower() in {"1", "true", "yes"}
CORS_ORIGINS = [o for o in CORS_ORIGINS if o != "*" and re.match(r"^https?://[A-Za-z0-9.-]+(?::[0-9]{1,5})?$", o)]
TASK_TYPES = {"install_app", "open_app", "swipe", "tap", "wait", "tiktok_routine", "device_start", "device_stop"}
FARM_NODE_TOKEN_TTL_DAYS = int(os.getenv("DROIDPULSE_FARM_NODE_TOKEN_TTL_DAYS", "90"))
FARM_PAIRING_TTL_MINUTES = int(os.getenv("DROIDPULSE_FARM_PAIRING_TTL_MINUTES", "15"))
FARM_TASK_LEASE_SECONDS = int(os.getenv("DROIDPULSE_FARM_TASK_LEASE_SECONDS", "180"))
CONFIG_REPORT = validate_environment()
PUBLIC_URLS = CONFIG_REPORT["public_urls"]
if CONFIG_REPORT["strict"] and CONFIG_REPORT["errors"]:
    raise RuntimeError("Configuração inválida: " + "; ".join(CONFIG_REPORT["errors"]))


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

    _TABLES_WITHOUT_ID = {"schema_migrations"}

    def execute(self, sql: str, params: tuple = ()) -> "Cursor":
        statement = sql.strip()
        insert_match = re.match(r"INSERT\s+INTO\s+([A-Za-z_][A-Za-z0-9_]*)", statement, re.IGNORECASE)
        returns_id = bool(insert_match and insert_match.group(1).lower() not in self._TABLES_WITHOUT_ID)
        if self.postgres:
            statement = statement.replace("?", "%s")
            if returns_id and "RETURNING" not in statement.upper():
                statement += " RETURNING id"
        self.raw.execute(statement, params)
        self._rows = None
        if self.postgres and returns_id:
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


_INIT_DONE = False
_INIT_LOCK = threading.Lock()

def init_db() -> None:
    global _INIT_DONE
    if _INIT_DONE:
        return
    with _INIT_LOCK:
        if _INIT_DONE:
            return
        _init_db_once()
        _INIT_DONE = True

def _init_db_once() -> None:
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
        conn.executescript(f"""
            CREATE TABLE IF NOT EXISTS revoked_sessions (
                id {pk}, jti_hash TEXT NOT NULL UNIQUE, expires_at TEXT NOT NULL, created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS admin_security (
                id INTEGER PRIMARY KEY, totp_secret_encrypted TEXT, totp_pending_encrypted TEXT,
                totp_enabled INTEGER NOT NULL DEFAULT 0, recovery_codes_hash TEXT, token_version INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT
            );
        """)
        conn.executescript(f"""
            CREATE TABLE IF NOT EXISTS farm_nodes (
                id {pk}, name TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
                capacity INTEGER NOT NULL DEFAULT 4, max_concurrent INTEGER NOT NULL DEFAULT 4,
                token_hash TEXT, token_expires_at TEXT, token_revoked_at TEXT,
                agent_version TEXT, last_seen_at TEXT, paired_at TEXT,
                created_at TEXT NOT NULL, updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS farm_pairing_codes (
                id {pk}, node_id INTEGER NOT NULL REFERENCES farm_nodes(id) ON DELETE CASCADE,
                code_hash TEXT NOT NULL UNIQUE, expires_at TEXT NOT NULL, used_at TEXT,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_farm_pairing_node ON farm_pairing_codes(node_id, id);
        """)
        # Portal comercial: colunas adicionadas de forma idempotente.
        for column, definition in {
            "phone": "TEXT",
            "token_version": "INTEGER NOT NULL DEFAULT 0",
            "totp_secret_encrypted": "TEXT",
            "totp_pending_encrypted": "TEXT",
            "totp_enabled": "INTEGER NOT NULL DEFAULT 0",
            "recovery_codes_hash": "TEXT",
            "terms_accepted_at": "TEXT",
            "terms_version": "TEXT",
            "privacy_accepted_at": "TEXT",
            "deleted_at": "TEXT",
            "email_verified_at": "TEXT",
            "email_verification_requested_at": "TEXT",
            "email_verification_code_hash": "TEXT",
            "email_verification_expires_at": "TEXT",
        }.items():
            _add_column(conn, "customers", column, definition)
        for column, definition in {
            "cancel_at_period_end": "INTEGER NOT NULL DEFAULT 0",
            "cancellation_requested_at": "TEXT",
        }.items():
            _add_column(conn, "orders", column, definition)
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

        for column, definition in {
            "farm_node_id": "INTEGER REFERENCES farm_nodes(id) ON DELETE SET NULL",
            "local_slot": "INTEGER",
        }.items():
            _add_column(conn, "devices", column, definition)
        for column, definition in {
            "farm_node_id": "INTEGER REFERENCES farm_nodes(id) ON DELETE SET NULL",
            "claimed_at": "TEXT",
            "lease_expires_at": "TEXT",
        }.items():
            _add_column(conn, "tasks", column, definition)
        conn.executescript(f"""
            CREATE TABLE IF NOT EXISTS rate_limit_hits (
                id {pk}, key_hash TEXT NOT NULL, bucket TEXT NOT NULL, hit_at {real} NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_rate_hits_key ON rate_limit_hits(key_hash, hit_at);
            CREATE TABLE IF NOT EXISTS auth_lockouts (
                key_hash TEXT PRIMARY KEY, failures INTEGER NOT NULL DEFAULT 0,
                locked_until {real} NOT NULL DEFAULT 0, updated_at TEXT NOT NULL
            );
        """)
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_devices_farm_slot ON devices(farm_node_id, local_slot) WHERE farm_node_id IS NOT NULL AND local_slot IS NOT NULL")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_tasks_farm_queue ON tasks(provider, farm_node_id, status, id)")
        # Registro versionado e idempotente. Novas migrações devem ser
        # aditivas/compatíveis durante a janela de cutover e só remover
        # colunas depois que o rollback não for mais necessário.
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations "
            "(version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL)"
        )
        existing = conn.execute("SELECT version FROM schema_migrations WHERE version = ?", (SCHEMA_VERSION,)).fetchone()
        if not existing:
            conn.execute(
                "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)",
                (SCHEMA_VERSION, "portable-baseline", iso(now())),
            )


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    if INLINE_WORKER:
        threading.Thread(target=worker_loop, name="droidpulse-inline-worker", daemon=True).start()
        threading.Thread(target=maintenance_loop, name="droidpulse-maintenance", daemon=True).start()
    yield


app = FastAPI(
    title="DroidMalha API", version=APP_VERSION, lifespan=lifespan,
    docs_url="/docs" if os.getenv("DROIDPULSE_ENABLE_DOCS") == "1" else None,
    redoc_url=None, openapi_url="/openapi.json" if os.getenv("DROIDPULSE_ENABLE_DOCS") == "1" else None,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Admin-Token", "X-Farm-Node-Token", "X-Request-ID", "X-DroidPulse-Client"],
    max_age=600,
)

# Rate limit/lockout compartilhados no banco (Neon): sobrevivem a restart/
# sono do Render e valem para várias instâncias, sem Redis pago. Fallback
# em memória só se o banco estiver indisponível (login já falharia).
_RATE_BUCKETS: dict[str, list[float]] = {}
_RATE_LOCK = threading.Lock()
_AUTH_FAILURES: dict[str, tuple[int, float]] = {}

def _client_ip(request: Request) -> str:
    if TRUST_PROXY:
        forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
        if forwarded:
            return forwarded[:64]
    return request.client.host if request.client else "unknown"

def _rate_key(request: Request, bucket: str, identity: str = "") -> str:
    raw = f"{bucket}|{_client_ip(request)}|{identity.strip().lower()}"
    return hashlib.sha256(raw.encode()).hexdigest()

def enforce_rate_limit(request: Request, bucket: str, limit: int, window: int, identity: str = "") -> None:
    key = _rate_key(request, bucket, identity)
    cutoff = time.time() - window
    try:
        init_db()
        with db() as conn:
            rows = conn.execute(
                "SELECT hit_at FROM rate_limit_hits WHERE key_hash = ? AND hit_at > ? ORDER BY hit_at",
                (key, cutoff),
            ).fetchall()
            if len(rows) >= limit:
                retry = max(1, int(float(rows[0]["hit_at"]) + window - time.time()))
                raise HTTPException(status_code=429, detail="Muitas tentativas. Aguarde e tente novamente.", headers={"Retry-After": str(retry)})
            conn.execute("INSERT INTO rate_limit_hits (key_hash, bucket, hit_at) VALUES (?, ?, ?)", (key, bucket[:64], time.time()))
        return
    except HTTPException:
        raise
    except Exception:
        pass  # fallback em memória abaixo
    with _RATE_LOCK:
        hits = [t for t in _RATE_BUCKETS.get(key, []) if t > cutoff]
        if len(hits) >= limit:
            retry = max(1, int(hits[0] + window - time.time()))
            raise HTTPException(status_code=429, detail="Muitas tentativas. Aguarde e tente novamente.", headers={"Retry-After": str(retry)})
        hits.append(time.time())
        _RATE_BUCKETS[key] = hits

def check_auth_lockout(request: Request, identity: str) -> None:
    key = _rate_key(request, "auth-fail", identity)
    locked_until = 0.0
    try:
        init_db()
        with db() as conn:
            row = conn.execute("SELECT locked_until FROM auth_lockouts WHERE key_hash = ?", (key,)).fetchone()
        locked_until = float(row["locked_until"]) if row else 0.0
    except Exception:
        with _RATE_LOCK:
            _count, locked_until = _AUTH_FAILURES.get(key, (0, 0))
    if locked_until > time.time():
        raise HTTPException(status_code=429, detail="Acesso temporariamente bloqueado por tentativas inválidas.", headers={"Retry-After": str(int(locked_until-time.time())+1)})

def record_auth_failure(request: Request, identity: str) -> None:
    key = _rate_key(request, "auth-fail", identity)
    try:
        init_db()
        with db() as conn:
            row = conn.execute("SELECT failures FROM auth_lockouts WHERE key_hash = ?", (key,)).fetchone()
            count = (int(row["failures"]) if row else 0) + 1
            delay = 0 if count < 5 else min(900, 30 * (2 ** min(count - 5, 5)))
            locked_until = time.time() + delay if delay else 0
            conn.execute(
                "INSERT INTO auth_lockouts (key_hash, failures, locked_until, updated_at) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(key_hash) DO UPDATE SET failures = excluded.failures, locked_until = excluded.locked_until, updated_at = excluded.updated_at",
                (key, count, locked_until, iso(now())),
            )
        return
    except Exception:
        pass
    with _RATE_LOCK:
        count, _ = _AUTH_FAILURES.get(key, (0, 0))
        count += 1
        delay = 0 if count < 5 else min(900, 30 * (2 ** min(count - 5, 5)))
        _AUTH_FAILURES[key] = (count, time.time() + delay if delay else 0)

def clear_auth_failures(request: Request, identity: str) -> None:
    key = _rate_key(request, "auth-fail", identity)
    try:
        init_db()
        with db() as conn:
            conn.execute("DELETE FROM auth_lockouts WHERE key_hash = ?", (key,))
    except Exception:
        pass
    with _RATE_LOCK:
        _AUTH_FAILURES.pop(key, None)

@app.middleware("http")
async def security_middleware(request: Request, call_next):
    request_id = re.sub(r"[^A-Za-z0-9_-]", "", request.headers.get("x-request-id", ""))[:64] or secrets.token_hex(8)
    started = time.time()
    content_length = request.headers.get("content-length")
    body_too_large = bool(content_length and content_length.isdigit() and int(content_length) > MAX_BODY_BYTES)
    if not body_too_large and request.method in {"POST", "PATCH", "PUT"}:
        body = await request.body()
        body_too_large = len(body) > MAX_BODY_BYTES
    if body_too_large:
        response = JSONResponse(status_code=413, content={"detail": "Payload muito grande"})
    else:
        # Bearer/header auth não usa cookies: CSRF clássico não se aplica.
        # Ainda assim, mutações cross-origin fora da allowlist são recusadas.
        origin = request.headers.get("origin")
        cookie_auth = bool(request.cookies.get(ADMIN_COOKIE) or request.cookies.get(CUSTOMER_COOKIE))
        header_auth = bool(request.headers.get("authorization") or request.headers.get("x-admin-token"))
        csrf_ok = request.headers.get("x-droidpulse-client") == "portal" or (origin and origin in CORS_ORIGINS)
        if request.method not in {"GET", "HEAD", "OPTIONS"} and origin and origin not in CORS_ORIGINS:
            response = JSONResponse(status_code=403, content={"detail": "Origem não autorizada"})
        elif (request.method not in {"GET", "HEAD", "OPTIONS"} and cookie_auth and not header_auth and not csrf_ok
              and request.url.path not in {"/auth/login", "/auth/logout", "/customer/login", "/customer/logout",
                                           "/customer/register", "/customer/forgot-password", "/customer/reset-password"}):
            # Sessão por cookie: mutação exige header próprio do portal
            # (cross-origin não consegue enviá-lo sem preflight aprovado).
            response = JSONResponse(status_code=403, content={"detail": "Origem não autorizada"})
        else:
            response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(), payment=()"
    response.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
    response.headers["Cross-Origin-Resource-Policy"] = "same-site"
    if request.url.scheme == "https" or (TRUST_PROXY and request.headers.get("x-forwarded-proto") == "https"):
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    if request.url.path.startswith(("/admin", "/customer", "/auth", "/devices")):
        response.headers["Cache-Control"] = "no-store, private"
        response.headers["Pragma"] = "no-cache"
    # Log de acesso sem query, corpo, tokens ou conteúdo do cliente.
    print(json.dumps({"event":"http_access","request_id":request_id,"method":request.method,"path":request.url.path,"status":response.status_code,"duration_ms":round((time.time()-started)*1000)}), flush=True)
    return response


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def make_token(subject: str, role: str, customer_id: int | None = None, token_version: int = 0) -> str:
    header = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    ttl = ADMIN_SESSION_SECONDS if role == "admin" else CUSTOMER_SESSION_SECONDS
    payload_data: dict[str, Any] = {"sub": subject, "role": role, "iss": "droidpulse", "aud": "droidpulse-portal", "iat": int(time.time()), "nbf": int(time.time()) - 5, "jti": secrets.token_urlsafe(18), "exp": int(time.time()) + ttl}
    if role == "admin":
        payload_data["tv"] = int(token_version or 0)
    if customer_id is not None:
        payload_data["customer_id"] = customer_id
        payload_data["tv"] = int(token_version or 0)
    payload = _b64(json.dumps(payload_data, separators=(",", ":")).encode())
    signature = _b64(hmac.new(SESSION_SIGNING_KEY.encode(), f"{header}.{payload}".encode(), hashlib.sha256).digest())
    return f"{header}.{payload}.{signature}"


def decode_token(token: str) -> dict | None:
    try:
        header, payload, signature = token.split(".")
        expected = _b64(hmac.new(SESSION_SIGNING_KEY.encode(), f"{header}.{payload}".encode(), hashlib.sha256).digest())
        if not secrets.compare_digest(signature, expected):
            return None
        header_data = json.loads(base64.urlsafe_b64decode(header + "=" * (-len(header) % 4)))
        if header_data.get("alg") != "HS256":
            return None
        data = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        if int(data.get("exp", 0)) <= int(time.time()) or int(data.get("nbf", 0)) > int(time.time()) + 60:
            return None
        if data.get("iss") not in {None, "droidpulse"} or data.get("aud") not in {None, "droidpulse-portal"}:
            return None
        if data.get("jti"):
            init_db()
            with db() as conn:
                revoked = conn.execute("SELECT id FROM revoked_sessions WHERE jti_hash = ?", (hashlib.sha256(str(data["jti"]).encode()).hexdigest(),)).fetchone()
            if revoked:
                return None
        return data
    except Exception:
        return None


ADMIN_COOKIE = "dp_admin_session"
CUSTOMER_COOKIE = "dp_customer_session"

def _cookie_secure(request: Request | None) -> bool:
    if ENVIRONMENT == "production":
        return True
    return bool(request and (request.url.scheme == "https" or (TRUST_PROXY and request.headers.get("x-forwarded-proto") == "https")))

def session_response(request: Request, body: dict, cookie_name: str, token: str, ttl: int, status_code: int = 200) -> JSONResponse:
    """Sessão em cookie httpOnly (JS não lê). Portal pede supressão do
    access_token no corpo via X-DroidPulse-Client; clientes de API sem o
    header continuam recebendo o token (compatibilidade)."""
    payload = dict(body)
    if request.headers.get("x-droidpulse-client") == "portal":
        payload.pop("access_token", None)
        payload["session"] = "cookie"
    response = JSONResponse(status_code=status_code, content=payload)
    response.set_cookie(cookie_name, token, max_age=ttl, path="/", httponly=True,
                        secure=_cookie_secure(request), samesite="lax")
    return response

def clear_session_cookie(request: Request, cookie_name: str) -> JSONResponse:
    response = JSONResponse(content={"message": "Sessão encerrada"})
    response.delete_cookie(cookie_name, path="/", httponly=True,
                           secure=_cookie_secure(request), samesite="lax")
    return response

def admin_token_version() -> int:
    init_db()
    with db() as conn:
        row = conn.execute("SELECT token_version FROM admin_security WHERE id = 1").fetchone()
    return int(row["token_version"]) if row else 0

def valid_session_token(token: str) -> bool:
    data = decode_token(token)
    return bool(data and data.get("sub") == ADMIN_EMAIL and data.get("role") == "admin" and int(data.get("tv", 0) or 0) == admin_token_version())

def require_admin(request: Request, x_admin_token: str | None = Header(default=None)) -> None:
    token = x_admin_token or request.cookies.get(ADMIN_COOKIE)
    internal_ok = ALLOW_INTERNAL_ADMIN_TOKEN and bool(token) and secrets.compare_digest(token, ADMIN_TOKEN)
    if not token or not (internal_ok or valid_session_token(token)):
        raise HTTPException(status_code=401, detail="Sessão inválida ou expirada")

def revoke_token(token: str) -> None:
    data = decode_token(token)
    if not data or not data.get("jti"):
        return
    init_db()
    with db() as conn:
        try:
            conn.execute("INSERT INTO revoked_sessions (jti_hash, expires_at, created_at) VALUES (?, ?, ?)", (hashlib.sha256(str(data["jti"]).encode()).hexdigest(), datetime.fromtimestamp(int(data["exp"]), timezone.utc).isoformat(), iso(now())))
        except Exception:
            pass


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 600_000)
    return f"pbkdf2_sha256$600000${base64.b64encode(salt).decode()}${base64.b64encode(digest).decode()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _scheme, iterations, salt_b64, digest_b64 = stored.split("$", 3)
        digest = hashlib.pbkdf2_hmac("sha256", password.encode(), base64.b64decode(salt_b64), int(iterations))
        return secrets.compare_digest(base64.b64encode(digest).decode(), digest_b64)
    except Exception:
        return False


COMMON_PASSWORDS = {"1234567890", "senha12345", "password123", "qwerty12345", "admin12345", "droidpulse1"}
def validate_password_strength(password: str, email: str = "") -> None:
    lowered = password.lower()
    if len(password) < 10 or len(password) > 128 or not any(c.isalpha() for c in password) or not any(c.isdigit() for c in password):
        raise HTTPException(status_code=422, detail="Use uma senha com pelo menos 10 caracteres, letras e números")
    if lowered in COMMON_PASSWORDS or (email and lowered == email.strip().lower()):
        raise HTTPException(status_code=422, detail="Essa senha é fraca ou previsível; escolha outra")

_DUMMY_HASH = "pbkdf2_sha256$600000$" + base64.b64encode(b"0"*16).decode() + "$" + base64.b64encode(b"0"*32).decode()

def _secret_keys() -> list[str]:
    """DROIDPULSE_SECRET_KEYS (lista, 1ª cifra e todas decifram) permite
    rotação sem trocar a chave real de uma vez; DROIDPULSE_SECRET_KEY
    continua aceita como chave única/legada."""
    raw = os.getenv("DROIDPULSE_SECRET_KEYS", "").strip()
    keys = [k.strip() for k in raw.split(",") if k.strip()]
    legacy = os.getenv("DROIDPULSE_SECRET_KEY", "").strip()
    if legacy and legacy not in keys:
        keys.append(legacy)
    return keys

def _fernet():
    keys = _secret_keys()
    if not keys:
        return None
    from cryptography.fernet import Fernet, MultiFernet
    return MultiFernet([Fernet(k.encode()) for k in keys])

def encrypt_text(value: str | None) -> str | None:
    if value is None or value == "" or value.startswith("enc:v1:"):
        return value
    fernet = _fernet()
    if not fernet:
        if ENVIRONMENT == "production" and os.getenv("DROIDPULSE_REQUIRE_FIELD_ENCRYPTION") == "1":
            raise HTTPException(status_code=503, detail="Criptografia de campos não configurada")
        return value
    return "enc:v1:" + fernet.encrypt(value.encode()).decode()

def decrypt_text(value: str | None) -> str | None:
    if not value or not value.startswith("enc:v1:"):
        return value
    fernet = _fernet()
    if not fernet:
        return None
    try:
        return fernet.decrypt(value[7:].encode()).decode()
    except Exception:
        return None

def mask_email(value: str | None) -> str | None:
    if not value or "@" not in value:
        return value
    local, domain = value.split("@", 1)
    return (local[:1] + "***@" + domain) if local else "***@" + domain

def mask_phone(value: str | None) -> str | None:
    if not value:
        return value
    digits = re.sub(r"\D", "", value)
    return "***" + digits[-4:] if len(digits) >= 4 else "***"

def mask_secret(value: str | None) -> str | None:
    if not value:
        return value
    return "***" + value[-4:] if len(value) > 4 else "***"

def sanitize_audit_details(details: dict | None) -> dict:
    allowed = {}
    for key, value in (details or {}).items():
        if key.lower() in {"email", "password", "token", "license_key", "proxy_host", "proxy_username", "proof_text", "payment_proof_text", "body", "phone"}:
            continue
        if isinstance(value, (str, int, float, bool)) or value is None:
            allowed[key] = value[:200] if isinstance(value, str) else value
        elif isinstance(value, list):
            allowed[key] = [str(v)[:100] for v in value[:20]]
    return allowed

def totp_code(secret_b32: str, timestamp: int | None = None) -> str:
    counter = int((timestamp or time.time()) // 30)
    digest = hmac.new(base64.b32decode(secret_b32), counter.to_bytes(8, "big"), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code = (int.from_bytes(digest[offset:offset+4], "big") & 0x7FFFFFFF) % 1_000_000
    return f"{code:06d}"

def verify_totp(secret_encrypted: str | None, code: str | None) -> bool:
    secret = decrypt_text(secret_encrypted)
    if not secret or not code or not re.fullmatch(r"\d{6}", code.strip()):
        return False
    return any(secrets.compare_digest(totp_code(secret, int(time.time()) + delta), code.strip()) for delta in (-30, 0, 30))

def make_recovery_codes() -> tuple[list[str], str]:
    codes = [f"{secrets.token_hex(3)}-{secrets.token_hex(3)}-{secrets.token_hex(3)}" for _ in range(8)]
    hashes = [hashlib.sha256(code.replace("-", "").upper().encode()).hexdigest() for code in codes]
    return codes, json.dumps(hashes)

def consume_recovery_code(stored: str | None, code: str | None) -> str | None:
    if not stored or not code:
        return None
    try:
        hashes = json.loads(stored)
    except Exception:
        return None
    candidate = hashlib.sha256(code.replace("-", "").replace(" ", "").upper().encode()).hexdigest()
    if candidate not in hashes:
        return None
    hashes.remove(candidate)
    return json.dumps(hashes)


def require_customer(request: Request, authorization: str | None = Header(default=None)) -> dict:
    token = authorization.split(" ", 1)[1].strip() if authorization and authorization.lower().startswith("bearer ") else request.cookies.get(CUSTOMER_COOKIE)
    if not token:
        raise HTTPException(status_code=401, detail="Faça login como cliente")
    data = decode_token(token)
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
    model_config = ConfigDict(extra="forbid")
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)
    totp_code: str | None = Field(default=None, max_length=20)
    recovery_code: str | None = Field(default=None, max_length=40)


class CustomerRegister(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)
    name: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=30)
    license_key: str | None = Field(default=None, max_length=200)
    accept_terms: bool = False
    accept_privacy: bool = False


class ActivateLicense(BaseModel):
    model_config = ConfigDict(extra="forbid")
    license_key: str = Field(min_length=8, max_length=200)


class CreateLicense(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_email: EmailStr
    max_devices: int = Field(ge=1, le=100)
    days_valid: int = Field(ge=1, le=3650)
    city_target: str = Field(min_length=1, max_length=100)
    base_lat: float = Field(ge=-90, le=90)
    base_lon: float = Field(ge=-180, le=180)


class StartShift(BaseModel):
    model_config = ConfigDict(extra="forbid")
    hours: float = Field(gt=0, le=24)


class StopShift(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(default="manual", max_length=100)


class TaskCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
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
    model_config = ConfigDict(extra="forbid")
    provider: Literal["simulated", "vmos", "redroid", "local"] = "simulated"
    external_device_id: str | None = Field(default=None, max_length=200)
    provider_status: str = Field(default="provisioned", max_length=50)
    proxy_protocol: str | None = Field(default=None, max_length=20)
    proxy_host: str | None = Field(default=None, max_length=255)
    proxy_port: int | None = Field(default=None, ge=1, le=65535)
    proxy_username: str | None = Field(default=None, max_length=200)
    proxy_password: str | None = Field(default=None, max_length=256)
    proxy_status: str = Field(default="configured", max_length=50)


def license_dict(row: dict, active_devices_count: int = 0, include_key: bool = False) -> dict:
    expires = parse_dt(row["expires_at"])
    result = {
        "id": row["id"],
        "client_email": mask_email(row["client_email"]),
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
    if customer_view:
        keys = ["id", "license_id", "instance_uid", "city_target", "status", "provider", "provider_status", "proxy_status", "current_proxy_city", "total_shift_hours", "total_data_mb", "last_heartbeat", "created_at", "updated_at"]
        result = {key: row.get(key) for key in keys}
    else:
        result = dict(row)
        result.pop("proxy_password_encrypted", None)
        result["proxy_username_masked"] = mask_secret(result.pop("proxy_username", None))
        result.pop("owner_customer_id", None)
        result.pop("license_expires_at", None)
        result.pop("license_status", None)
        if result.get("customer_email"):
            result["customer_email"] = mask_email(result["customer_email"])
    result["simulated"] = (result.get("provider") or "simulated") == "simulated"
    result["local_farm"] = (result.get("provider") or "") == "local"
    return result


def task_dict(row: dict) -> dict:
    result = dict(row)
    for source, target in (("payload_json", "payload"), ("result_json", "result")):
        raw = result.pop(source, None)
        try:
            result[target] = json.loads(raw) if raw else None
        except json.JSONDecodeError:
            result[target] = {"raw": raw}
    if isinstance(result.get("result"), dict):
        result["result"] = {k: v for k, v in result["result"].items() if k != "provider_response"}
    if result.get("error"):
        result["error"] = "A tarefa falhou. Verifique o aparelho/provedor ou fale com o suporte."
    if result.get("customer_email"):
        result["customer_email"] = mask_email(result["customer_email"])
    if result.get("customer_name"):
        result["customer_name"] = decrypt_text(result["customer_name"])
    if isinstance(result.get("payload"), dict) and result["payload"].get("apk_url"):
        result["payload"] = {**result["payload"], "apk_url": "[url omitida]"}
    result["simulated"] = (result.get("provider") or "simulated") == "simulated"
    return result


def paginate(items: list[dict], page: int, page_size: int) -> dict:
    start = (page - 1) * page_size
    return {"items": items[start : start + page_size], "total": len(items), "page": page, "page_size": page_size}


def encrypt_proxy_password(password: str | None) -> str | None:
    if not password:
        return None
    fernet = _fernet()
    if not fernet:
        raise HTTPException(status_code=503, detail="Defina DROIDPULSE_SECRET_KEY antes de salvar senha de proxy")
    return fernet.encrypt(password.encode()).decode()


def activate_license_for_customer(conn: Connection, customer: dict, license_key: str) -> dict:
    row = conn.execute("SELECT * FROM licenses WHERE license_key = ?", (license_key.strip(),)).fetchone()
    if not row:
        raise HTTPException(status_code=422, detail="Licença inválida ou indisponível")
    if row["client_email"].strip().lower() != customer["email"].strip().lower():
        raise HTTPException(status_code=422, detail="Licença inválida ou indisponível")
    if parse_dt(row["expires_at"]) <= now() or row["status"] != "active":
        raise HTTPException(status_code=422, detail="Licença inválida ou indisponível")
    if row.get("customer_id") and int(row["customer_id"]) != int(customer["id"]):
        raise HTTPException(status_code=422, detail="Licença inválida ou indisponível")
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
    """Liveness: processo vivo; não depende de banco/provedor."""
    return {
        "status": "ok",
        "service": "droidpulse-api",
        "version": APP_VERSION,
        "schema_version": SCHEMA_VERSION,
        "simulated": PROVIDER_MODE == "simulated",
    }


@app.get("/ready")
def readiness() -> JSONResponse:
    """Readiness para cutover: banco, schema e configuração, sem segredos."""
    checks = {"database": False, "schema": False, "configuration": not CONFIG_REPORT["errors"]}
    schema_version = None
    try:
        init_db()
        with db() as conn:
            conn.execute("SELECT 1").fetchone()
            checks["database"] = True
            row = conn.execute("SELECT MAX(version) AS version FROM schema_migrations").fetchone()
            schema_version = int(row["version"]) if row and row.get("version") is not None else None
            checks["schema"] = schema_version == SCHEMA_VERSION
    except Exception:
        pass
    ready = all(checks.values())
    return JSONResponse(
        status_code=200 if ready else 503,
        content={
            "status": "ready" if ready else "not_ready",
            "service": "droidpulse-api",
            "version": APP_VERSION,
            "schema_version": schema_version,
            "expected_schema_version": SCHEMA_VERSION,
            "database": CONFIG_REPORT["database"],
            "checks": checks,
            "configuration_errors": CONFIG_REPORT["errors"],
            "configuration_warnings": CONFIG_REPORT["warnings"],
        },
    )


@app.post("/auth/login")
def login(payload: LoginRequest, request: Request) -> dict:
    enforce_rate_limit(request, "admin-login", 20, 900, payload.email)
    check_auth_lockout(request, "admin:" + payload.email.strip().lower())
    if not ADMIN_EMAIL or not ADMIN_PASSWORD:
        raise HTTPException(status_code=503, detail="Login por e-mail e senha ainda não configurado")
    email_ok = secrets.compare_digest(payload.email.strip().lower(), ADMIN_EMAIL)
    password_ok = secrets.compare_digest(payload.password, ADMIN_PASSWORD)
    if not (email_ok and password_ok):
        record_auth_failure(request, "admin:" + payload.email.strip().lower())
        raise HTTPException(status_code=401, detail="E-mail ou senha inválidos")
    init_db()
    with db() as conn:
        security = conn.execute("SELECT * FROM admin_security WHERE id = 1").fetchone()
        if security and security.get("totp_enabled"):
            remaining = consume_recovery_code(security.get("recovery_codes_hash"), payload.recovery_code)
            if remaining is not None:
                conn.execute("UPDATE admin_security SET recovery_codes_hash = ?, updated_at = ? WHERE id = 1", (remaining, iso(now())))
            elif not verify_totp(security.get("totp_secret_encrypted"), payload.totp_code):
                record_auth_failure(request, "admin:" + payload.email.strip().lower())
                raise HTTPException(status_code=401, detail="Informe o código de autenticação em duas etapas")
    clear_auth_failures(request, "admin:" + payload.email.strip().lower())
    token = make_token(ADMIN_EMAIL, "admin", token_version=admin_token_version())
    return session_response(request, {"access_token": token, "token_type": "bearer", "expires_in": ADMIN_SESSION_SECONDS}, ADMIN_COOKIE, token, ADMIN_SESSION_SECONDS)

@app.post("/auth/logout")
def admin_logout(request: Request, x_admin_token: str | None = Header(default=None)):
    require_admin(request, x_admin_token)
    token = x_admin_token or request.cookies.get(ADMIN_COOKIE)
    if token:
        revoke_token(token)
    return clear_session_cookie(request, ADMIN_COOKIE)

@app.post("/customer/logout")
def customer_logout(request: Request, authorization: str | None = Header(default=None), customer: dict = Depends(require_customer)):
    token = authorization.split(" ", 1)[1].strip() if authorization and authorization.lower().startswith("bearer ") else request.cookies.get(CUSTOMER_COOKIE)
    if token:
        revoke_token(token)
    return clear_session_cookie(request, CUSTOMER_COOKIE)

@app.post("/customer/register", status_code=201)
def customer_register(payload: CustomerRegister, request: Request):
    enforce_rate_limit(request, "register", 10, 3600, payload.email)
    validate_password_strength(payload.password, payload.email)
    if not (payload.accept_terms and payload.accept_privacy):
        raise HTTPException(status_code=422, detail="Aceite os Termos e a Política de Privacidade para criar a conta")
    init_db()
    email = payload.email.strip().lower()
    created = iso(now())
    with db() as conn:
        if conn.execute("SELECT id FROM customers WHERE email = ?", (email,)).fetchone():
            verify_password(payload.password, _DUMMY_HASH)
            return JSONResponse(status_code=202, content={"status": "accepted", "message": "Se os dados estiverem corretos, a conta estará pronta. Tente entrar ou fale com o suporte."})
        cursor = conn.execute(
            "INSERT INTO customers (email, password_hash, name, phone, terms_accepted_at, terms_version, privacy_accepted_at, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (email, hash_password(payload.password), encrypt_text(payload.name), encrypt_text(payload.phone), created, TERMS_VERSION, created, created, created),
        )
        customer = conn.execute("SELECT * FROM customers WHERE id = ?", (cursor.lastrowid,)).fetchone()
        license_row = activate_license_for_customer(conn, customer, payload.license_key) if payload.license_key else None
        audit(conn, "customer", customer["id"], "customer.registered", "customer", int(customer["id"]), {"terms_version": TERMS_VERSION})
    token = make_token(email, "customer", int(customer["id"]), int(customer.get("token_version") or 0))
    return session_response(request, {
        "access_token": token,
        "token_type": "bearer",
        "expires_in": CUSTOMER_SESSION_SECONDS,
        "customer": {"id": customer["id"], "email": email, "name": payload.name, "phone": payload.phone},
        "license": license_dict(license_row, include_key=False) if license_row else None,
    }, CUSTOMER_COOKIE, token, CUSTOMER_SESSION_SECONDS, status_code=201)


@app.post("/customer/login")
def customer_login(payload: LoginRequest, request: Request) -> dict:
    enforce_rate_limit(request, "customer-login", 30, 900, payload.email)
    check_auth_lockout(request, "customer:" + payload.email.strip().lower())
    init_db()
    email = payload.email.strip().lower()
    with db() as conn:
        customer = conn.execute("SELECT * FROM customers WHERE email = ? AND status = 'active'", (email,)).fetchone()
        password_ok = verify_password(payload.password, customer["password_hash"] if customer else _DUMMY_HASH)
        if not customer or not password_ok:
            record_auth_failure(request, "customer:" + email)
            raise HTTPException(status_code=401, detail="E-mail ou senha inválidos")
        if customer.get("totp_enabled"):
            remaining = consume_recovery_code(customer.get("recovery_codes_hash"), payload.recovery_code)
            if remaining is not None:
                conn.execute("UPDATE customers SET recovery_codes_hash = ?, updated_at = ? WHERE id = ?", (remaining, iso(now()), customer["id"]))
            elif not verify_totp(customer.get("totp_secret_encrypted"), payload.totp_code):
                record_auth_failure(request, "customer:" + email)
                raise HTTPException(status_code=401, detail="Informe o código de autenticação em duas etapas")
    clear_auth_failures(request, "customer:" + email)
    token = make_token(email, "customer", int(customer["id"]), int(customer.get("token_version") or 0))
    return session_response(request, {
        "access_token": token,
        "token_type": "bearer",
        "expires_in": CUSTOMER_SESSION_SECONDS,
        "customer": {"id": customer["id"], "email": email, "name": decrypt_text(customer.get("name")), "phone": decrypt_text(customer.get("phone"))},
    }, CUSTOMER_COOKIE, token, CUSTOMER_SESSION_SECONDS)


@app.post("/customer/activate-license")
def customer_activate(payload: ActivateLicense, request: Request, customer: dict = Depends(require_customer)) -> dict:
    enforce_rate_limit(request, "activate-license", 10, 3600, str(customer["id"]))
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
        "customer": {"id": customer["id"], "email": customer["email"], "name": decrypt_text(customer.get("name")), "phone": decrypt_text(customer.get("phone"))},
        "licenses": [license_dict(row, row["active_devices_count"], include_key=False) for row in licenses],
        "devices": [device_dict(row, customer_view=True) for row in devices],
        "subscription": order_dict(latest_order) if latest_order else None,
        "notices": [n for n in ([renewal_notice(latest_order, effective_order_status(latest_order))] if latest_order else []) if n and n.get("message")],
        "support": support_config(),
        "provider_mode": PROVIDER_MODE,
        "simulated": PROVIDER_MODE == "simulated",
        "public_urls": PUBLIC_URLS,
        "schema_version": SCHEMA_VERSION,
    }


@app.get("/customer/tasks")
def customer_tasks(customer: dict = Depends(require_customer), page: int = Query(1, ge=1, le=1000), page_size: int = Query(50, ge=1, le=200)) -> dict:
    with db() as conn:
        rows = conn.execute("SELECT * FROM tasks WHERE customer_id = ? ORDER BY id DESC", (customer["id"],)).fetchall()
    return paginate([task_dict(row) for row in rows], page, page_size)


@app.post("/customer/tasks", status_code=201)
def customer_create_task(payload: TaskCreate, request: Request, customer: dict = Depends(require_customer)) -> dict:
    enforce_rate_limit(request, "customer-tasks", 60, 3600, str(customer["id"]))
    task_payload = payload.model_dump(exclude={"device_id", "task_type"}, exclude_none=True)
    if payload.task_type in {"install_app", "open_app"}:
        package = payload.package_name or (TIKTOK_PACKAGE if payload.task_type == "open_app" else None)
        if not package:
            raise HTTPException(status_code=422, detail="Informe package_name")
        try:
            task_payload["package_name"] = validate_package(package)
        except ProviderError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    if payload.apk_url:
        try:
            task_payload["apk_url"] = validate_public_https_url(payload.apk_url)
        except ProviderError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    with db() as conn:
        device = owned_device(conn, int(customer["id"]), payload.device_id)
        task = enqueue_task(conn, int(customer["id"]), device, payload.task_type, task_payload)
        audit(conn, "customer", customer["id"], "task.created", "task", int(task["id"]), {"device_id": payload.device_id, "task_type": payload.task_type})
    return task_dict(task)


@app.post("/customer/devices/{device_id}/start", status_code=201)
def customer_start_device(device_id: int, request: Request, customer: dict = Depends(require_customer)) -> dict:
    enforce_rate_limit(request, "device-actions", 60, 3600, str(customer["id"]))
    with db() as conn:
        device = owned_device(conn, int(customer["id"]), device_id)
        conn.execute("UPDATE devices SET status = 'starting', updated_at = ? WHERE id = ?", (iso(now()), device_id))
        task = enqueue_task(conn, int(customer["id"]), device, "device_start", {})
    return task_dict(task)


@app.post("/customer/devices/{device_id}/stop", status_code=201)
def customer_stop_device(device_id: int, request: Request, customer: dict = Depends(require_customer)) -> dict:
    enforce_rate_limit(request, "device-actions", 60, 3600, str(customer["id"]))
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
    url = _env("SUPPORT_URL", "DROIDPULSE_SUPPORT_URL")
    if url and not re.match(r"^https://[A-Za-z0-9.-]+(?::443)?(?:/[^\s]*)?$", url):
        url = ""
    return {
        "email": _env("SUPPORT_EMAIL", "DROIDPULSE_SUPPORT_EMAIL") or "ivcinformatica2026@gmail.com",
        "whatsapp": re.sub(r"\D", "", _env("SUPPORT_WHATSAPP", "DROIDPULSE_SUPPORT_WHATSAPP")) or "5511950299838",
        "url": url or None,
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
        + _emv("59", _pix_ascii(config["recipient_name"] or "DroidMalha", 25))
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
        (actor_type, str(actor_id) if actor_id is not None else None, action, entity_type, entity_id, json.dumps(sanitize_audit_details(details)), iso(now())),
    )


def effective_order_status(row: dict) -> str:
    if row["status"] == "active" and row.get("current_period_end") and parse_dt(row["current_period_end"]) <= now():
        return "expired"
    return row["status"]


SUPPLIER = {
    "name": "IVC Informática",
    "product": "DroidMalha, um produto da IVC Informática",
    "area": "Santana de Parnaíba e região",
    "email": "ivcinformatica2026@gmail.com",
    "whatsapp": "(11) 95029-9838",
}

def receipt_dict(row: dict, status: str) -> dict | None:
    """Comprovante do pedido pago/aprovado (Pix manual conferido). Não é
    nota fiscal; serve como recibo simples da contratação."""
    if not row.get("approved_at") and status not in {"active", "suspended", "expired"}:
        return None
    return {
        "receipt_number": f"DP-{int(row['id']):06d}",
        "issued_at": row.get("approved_at") or row.get("updated_at"),
        "supplier": SUPPLIER,
        "plan_name": row["plan_name"],
        "amount_cents": int(row["amount_cents"]),
        "amount_brl": f"{int(row['amount_cents']) / 100:.2f}",
        "currency": row.get("currency") or "BRL",
        "payment_method": "Pix manual conferido pelo suporte",
        "payment_reference": row["payment_reference"],
        "period_start": row.get("current_period_start"),
        "period_end": row.get("current_period_end"),
        "status": status,
        "note": "Comprovante simples da contratação; não substitui nota fiscal quando aplicável.",
    }

def renewal_notice(row: dict, status: str) -> dict | None:
    period_end = row.get("current_period_end")
    if status == "expired":
        return {"level": "expired", "days_remaining": 0, "period_end": period_end,
                "message": "Sua assinatura venceu. Faça um novo pedido para renovar e voltar a usar os aparelhos."}
    if status != "active" or not period_end:
        return None
    days = max(0, (parse_dt(period_end) - now()).days)
    if row.get("cancel_at_period_end"):
        return {"level": "cancel_scheduled", "days_remaining": days, "period_end": period_end,
                "message": f"Cancelamento agendado: o acesso continua por {days} dia(s), até o fim do período pago, sem renovação."}
    if days <= 1:
        level, message = "warning", "Sua assinatura vence em até 1 dia. Renove pelo portal para não interromper os aparelhos."
    elif days <= 3:
        level, message = "warning", f"Sua assinatura vence em {days} dia(s). Renove pelo portal para não interromper os aparelhos."
    elif days <= 7:
        level, message = "notice", f"Sua assinatura vence em {days} dia(s). Você já pode renovar pelo portal."
    else:
        return {"level": "ok", "days_remaining": days, "period_end": period_end, "message": None}
    return {"level": level, "days_remaining": days, "period_end": period_end, "message": message}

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
        "payment_proof_text": decrypt_text(row.get("payment_proof_text")),
        "payment_reported_at": row.get("payment_reported_at"),
        "license_id": row.get("license_id"),
        "city_target": row.get("city_target"),
        "current_period_start": row.get("current_period_start"),
        "current_period_end": period_end,
        "days_remaining": max(0, (parse_dt(period_end) - now()).days) if period_end and status == "active" else 0,
        "approved_at": row.get("approved_at"),
        "cancelled_at": row.get("cancelled_at"),
        "cancel_at_period_end": bool(row.get("cancel_at_period_end")),
        "cancellation_requested_at": row.get("cancellation_requested_at"),
        "suspended_at": row.get("suspended_at"),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "payment": payment_instructions(row),
        "receipt": receipt_dict(row, status),
        "renewal_notice": renewal_notice(row, status),
    }
    if admin_view:
        result["customer_email"] = mask_email(row.get("customer_email"))
        result["customer_name"] = decrypt_text(row.get("customer_name"))
        result["approved_by"] = row.get("approved_by")
        result["admin_note"] = decrypt_text(row.get("admin_note"))
    return result


def public_plan(plan: dict) -> dict:
    return {**plan, "slug": plan["code"], "price_brl": f"{plan['price_cents'] / 100:.2f}"}


class OrderCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    plan_code: Literal["starter", "pro", "agency"] | None = None
    plan_slug: Literal["starter", "pro", "agency"] | None = None
    max_devices: int | None = Field(default=None, ge=1, le=100)  # informativo; o plano manda
    city_target: str = Field(default="SaoPaulo", min_length=1, max_length=100)
    base_lat: float = Field(default=-23.55052, ge=-90, le=90)
    base_lon: float = Field(default=-46.633308, ge=-180, le=180)


class ReportPayment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    proof_text: str | None = Field(default=None, max_length=2000)
    note: str | None = Field(default=None, max_length=2000)


class ProfilePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=30)


class ChangePassword(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=10, max_length=128)


class ForgotPassword(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr


class AdminOrderAction(BaseModel):
    model_config = ConfigDict(extra="forbid")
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
        "public_urls": PUBLIC_URLS,
        "schema_version": SCHEMA_VERSION,
    }


@app.get("/public/support")
def public_support() -> dict:
    return {"support": support_config()}


@app.post("/customer/orders", status_code=201)
def customer_create_order(payload: OrderCreate, request: Request, customer: dict = Depends(require_customer)) -> dict:
    enforce_rate_limit(request, "customer-orders", 10, 3600, str(customer["id"]))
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
def customer_orders(customer: dict = Depends(require_customer), page: int = Query(1, ge=1, le=1000), page_size: int = Query(50, ge=1, le=200)) -> dict:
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
def customer_report_payment(order_id: int, request: Request, payload: ReportPayment | None = None, customer: dict = Depends(require_customer)) -> dict:
    enforce_rate_limit(request, "report-payment", 10, 3600, str(customer["id"]))
    proof = (((payload.proof_text or payload.note) if payload else None) or "").strip() or None
    with db() as conn:
        row = _own_order(conn, int(customer["id"]), order_id)
        if row["status"] not in {"pending_payment", "pending_approval"}:
            raise HTTPException(status_code=409, detail="Este pedido não está aguardando pagamento")
        reported_at = row.get("payment_reported_at") or iso(now())
        conn.execute(
            "UPDATE orders SET status = 'pending_approval', payment_proof_text = COALESCE(?, payment_proof_text), payment_reported_at = ?, updated_at = ? WHERE id = ?",
            (encrypt_text(proof), reported_at, iso(now()), order_id),
        )
        row = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
        audit(conn, "customer", customer["id"], "order.payment_reported", "order", order_id, {"has_proof_text": bool(proof)})
    return order_dict(row)


@app.post("/customer/orders/{order_id}/cancel")
def customer_cancel_order(order_id: int, customer: dict = Depends(require_customer)) -> dict:
    """Cancela pelo portal: pendente cancela na hora; ativo/suspenso agenda
    o encerramento para o fim do período já pago (sem renovação)."""
    with db() as conn:
        row = _own_order(conn, int(customer["id"]), order_id)
        status = effective_order_status(row)
        if status in {"pending_payment", "pending_approval"}:
            conn.execute(
                "UPDATE orders SET status = 'cancelled', cancelled_at = ?, updated_at = ? WHERE id = ?",
                (iso(now()), iso(now()), order_id),
            )
            audit(conn, "customer", customer["id"], "order.cancelled", "order", order_id, {})
            message = "Pedido cancelado."
        elif status in {"active", "suspended"}:
            if row.get("cancel_at_period_end"):
                message = "Cancelamento já agendado para o fim do período atual."
            else:
                conn.execute(
                    "UPDATE orders SET cancel_at_period_end = 1, cancellation_requested_at = ?, updated_at = ? WHERE id = ?",
                    (iso(now()), iso(now()), order_id),
                )
                audit(conn, "customer", customer["id"], "order.cancellation_scheduled", "order", order_id, {"period_end": row.get("current_period_end")})
                message = "Assinatura cancelada: o acesso continua até o fim do período já pago e não haverá renovação."
        else:
            raise HTTPException(status_code=409, detail="Este pedido já está encerrado e não pode ser cancelado.")
        row = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
    return {**order_dict(row), "message": message}


def profile_dict(customer: dict) -> dict:
    return {
        "id": customer["id"],
        "email": customer["email"],
        "name": decrypt_text(customer.get("name")),
        "phone": decrypt_text(customer.get("phone")),
        "totp_enabled": bool(customer.get("totp_enabled")),
        "email_verified": bool(customer.get("email_verified_at")),
        "terms_version": customer.get("terms_version"),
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
            (encrypt_text(name), encrypt_text(phone), iso(now()), customer["id"]),
        )
        updated = conn.execute("SELECT * FROM customers WHERE id = ?", (customer["id"],)).fetchone()
        audit(conn, "customer", customer["id"], "customer.profile_updated", "customer", int(customer["id"]), {"fields": sorted(fields)})
    return {"customer": profile_dict(updated), "support": support_config()}


@app.post("/customer/change-password")
@app.patch("/customer/password")
def customer_change_password(payload: ChangePassword, request: Request, customer: dict = Depends(require_customer)) -> dict:
    enforce_rate_limit(request, "change-password", 10, 3600, str(customer["id"]))
    validate_password_strength(payload.new_password, customer["email"])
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
    token = make_token(customer["email"], "customer", int(customer["id"]), new_version)
    return session_response(request, {
        "message": "Senha alterada. Sessões anteriores foram encerradas.",
        "access_token": token,
        "token_type": "bearer",
        "expires_in": CUSTOMER_SESSION_SECONDS,
    }, CUSTOMER_COOKIE, token, CUSTOMER_SESSION_SECONDS)


@app.post("/customer/forgot-password")
@app.post("/customer/password-recovery")
def customer_forgot_password(payload: ForgotPassword, request: Request) -> dict:
    enforce_rate_limit(request, "forgot-password", 5, 3600, payload.email)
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


class TotpConfirm(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(min_length=6, max_length=6)
    password: str = Field(min_length=1, max_length=128)

class AccountDelete(BaseModel):
    model_config = ConfigDict(extra="forbid")
    password: str = Field(min_length=1, max_length=128)
    confirm: Literal["EXCLUIR"]

def _new_totp_setup(account_label: str) -> tuple[str, str]:
    if not _secret_keys():
        raise HTTPException(status_code=503, detail="Defina DROIDPULSE_SECRET_KEY antes de ativar 2FA")
    secret = base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")
    uri = f"otpauth://totp/DroidMalha:{account_label}?secret={secret}&issuer=DroidMalha&digits=6&period=30"
    return secret, uri

@app.post("/customer/2fa/setup")
def customer_2fa_setup(request: Request, customer: dict = Depends(require_customer)) -> dict:
    enforce_rate_limit(request, "2fa-setup", 5, 3600, str(customer["id"]))
    secret, uri = _new_totp_setup(customer["email"])
    with db() as conn:
        conn.execute("UPDATE customers SET totp_pending_encrypted = ?, updated_at = ? WHERE id = ?", (encrypt_text(secret), iso(now()), customer["id"]))
    return {"secret": secret, "otpauth_uri": uri, "message": "Adicione ao autenticador e confirme com um código. Guarde o segredo fora do portal."}

@app.post("/customer/2fa/confirm")
def customer_2fa_confirm(payload: TotpConfirm, request: Request, customer: dict = Depends(require_customer)) -> dict:
    enforce_rate_limit(request, "2fa-confirm", 10, 3600, str(customer["id"]))
    if not verify_password(payload.password, customer["password_hash"]) or not verify_totp(customer.get("totp_pending_encrypted"), payload.code):
        raise HTTPException(status_code=401, detail="Senha ou código 2FA inválido")
    codes, hashes = make_recovery_codes()
    with db() as conn:
        conn.execute("UPDATE customers SET totp_secret_encrypted = totp_pending_encrypted, totp_pending_encrypted = NULL, totp_enabled = 1, recovery_codes_hash = ?, token_version = token_version + 1, updated_at = ? WHERE id = ?", (hashes, iso(now()), customer["id"]))
        audit(conn, "customer", customer["id"], "customer.2fa_enabled", "customer", int(customer["id"]), {})
        updated = conn.execute("SELECT * FROM customers WHERE id = ?", (customer["id"],)).fetchone()
    token = make_token(customer["email"], "customer", int(customer["id"]), int(updated["token_version"]))
    return session_response(request, {"message": "2FA ativado. Guarde os códigos de recuperação; eles não serão exibidos novamente.", "recovery_codes": codes, "access_token": token, "expires_in": CUSTOMER_SESSION_SECONDS}, CUSTOMER_COOKIE, token, CUSTOMER_SESSION_SECONDS)

@app.post("/customer/2fa/disable")
def customer_2fa_disable(payload: TotpConfirm, request: Request, customer: dict = Depends(require_customer)) -> dict:
    enforce_rate_limit(request, "2fa-disable", 10, 3600, str(customer["id"]))
    if not verify_password(payload.password, customer["password_hash"]) or not verify_totp(customer.get("totp_secret_encrypted"), payload.code):
        raise HTTPException(status_code=401, detail="Senha ou código 2FA inválido")
    with db() as conn:
        conn.execute("UPDATE customers SET totp_secret_encrypted = NULL, totp_pending_encrypted = NULL, totp_enabled = 0, recovery_codes_hash = NULL, token_version = token_version + 1, updated_at = ? WHERE id = ?", (iso(now()), customer["id"]))
        audit(conn, "customer", customer["id"], "customer.2fa_disabled", "customer", int(customer["id"]), {})
        updated = conn.execute("SELECT * FROM customers WHERE id = ?", (customer["id"],)).fetchone()
    token = make_token(customer["email"], "customer", int(customer["id"]), int(updated["token_version"]))
    return session_response(request, {"message": "2FA desativado", "access_token": token, "expires_in": CUSTOMER_SESSION_SECONDS}, CUSTOMER_COOKIE, token, CUSTOMER_SESSION_SECONDS)

@app.post("/admin/2fa/setup", dependencies=[Depends(require_admin)])
def admin_2fa_setup(request: Request) -> dict:
    enforce_rate_limit(request, "admin-2fa-setup", 5, 3600, "admin")
    secret, uri = _new_totp_setup(ADMIN_EMAIL or "admin")
    init_db()
    with db() as conn:
        conn.execute("INSERT INTO admin_security (id, totp_pending_encrypted, updated_at) VALUES (1, ?, ?) ON CONFLICT(id) DO UPDATE SET totp_pending_encrypted = excluded.totp_pending_encrypted, updated_at = excluded.updated_at", (encrypt_text(secret), iso(now())))
    return {"secret": secret, "otpauth_uri": uri, "message": "Adicione ao autenticador e confirme com um código."}

@app.post("/admin/2fa/confirm", dependencies=[Depends(require_admin)])
def admin_2fa_confirm(payload: TotpConfirm, request: Request) -> dict:
    enforce_rate_limit(request, "admin-2fa-confirm", 10, 3600, "admin")
    init_db()
    with db() as conn:
        security = conn.execute("SELECT * FROM admin_security WHERE id = 1").fetchone()
        if not security or not secrets.compare_digest(payload.password, ADMIN_PASSWORD) or not verify_totp(security.get("totp_pending_encrypted"), payload.code):
            raise HTTPException(status_code=401, detail="Senha ou código 2FA inválido")
        codes, hashes = make_recovery_codes()
        conn.execute("UPDATE admin_security SET totp_secret_encrypted = totp_pending_encrypted, totp_pending_encrypted = NULL, totp_enabled = 1, recovery_codes_hash = ?, token_version = token_version + 1, updated_at = ? WHERE id = 1", (hashes, iso(now())))
        audit(conn, "admin", "admin", "admin.2fa_enabled", "admin", None, {})
    return {"message": "2FA do admin ativado. Faça login novamente.", "recovery_codes": codes}

@app.post("/admin/2fa/disable", dependencies=[Depends(require_admin)])
def admin_2fa_disable(payload: TotpConfirm, request: Request) -> dict:
    enforce_rate_limit(request, "admin-2fa-disable", 10, 3600, "admin")
    init_db()
    with db() as conn:
        security = conn.execute("SELECT * FROM admin_security WHERE id = 1").fetchone()
        if not security or not secrets.compare_digest(payload.password, ADMIN_PASSWORD) or not verify_totp(security.get("totp_secret_encrypted"), payload.code):
            raise HTTPException(status_code=401, detail="Senha ou código 2FA inválido")
        conn.execute("UPDATE admin_security SET totp_secret_encrypted = NULL, totp_pending_encrypted = NULL, totp_enabled = 0, recovery_codes_hash = NULL, token_version = token_version + 1, updated_at = ? WHERE id = 1", (iso(now()),))
        audit(conn, "admin", "admin", "admin.2fa_disabled", "admin", None, {})
    return {"message": "2FA do admin desativado. Faça login novamente."}

class EmailVerifyConfirm(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(min_length=6, max_length=6)


def _send_email(to: str, subject: str, body: str) -> bool:
    """SMTP opcional e gratuito (ex.: conta do provedor do dono). Sem SMTP,
    a verificação é assistida pelo suporte — nenhum serviço pago é exigido."""
    host = _env("SMTP_HOST", "DROIDPULSE_SMTP_HOST")
    if not host:
        return False
    port = int(_env("SMTP_PORT", "DROIDPULSE_SMTP_PORT") or "587")
    user = _env("SMTP_USER", "DROIDPULSE_SMTP_USER")
    password = _env("SMTP_PASSWORD", "DROIDPULSE_SMTP_PASSWORD")
    sender = _env("SMTP_FROM", "DROIDPULSE_SMTP_FROM") or user
    if not sender:
        return False
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = sender, to, subject
    msg.set_content(body)
    with smtplib.SMTP(host, port, timeout=15) as smtp:
        smtp.starttls()
        if user:
            smtp.login(user, password)
        smtp.send_message(msg)
    return True


@app.get("/customer/2fa/status")
def customer_2fa_status(customer: dict = Depends(require_customer)) -> dict:
    return {"totp_enabled": bool(customer.get("totp_enabled")), "email_verified": bool(customer.get("email_verified_at"))}


@app.get("/admin/2fa/status", dependencies=[Depends(require_admin)])
def admin_2fa_status() -> dict:
    init_db()
    with db() as conn:
        row = conn.execute("SELECT totp_enabled FROM admin_security WHERE id = 1").fetchone()
    return {"totp_enabled": bool(row and row.get("totp_enabled"))}


@app.post("/customer/email-verification/request")
def customer_email_verification_request(request: Request, customer: dict = Depends(require_customer)) -> dict:
    enforce_rate_limit(request, "email-verify-request", 5, 3600, str(customer["id"]))
    if customer.get("email_verified_at"):
        return {"email_verified": True, "message": "E-mail já verificado."}
    code = f"{secrets.randbelow(1000000):06d}"
    code_hash = hashlib.sha256(f"{customer['id']}:{code}".encode()).hexdigest()
    expires = iso(now() + timedelta(minutes=30))
    with db() as conn:
        conn.execute(
            "UPDATE customers SET email_verification_requested_at = ?, email_verification_code_hash = ?, email_verification_expires_at = ?, updated_at = ? WHERE id = ?",
            (iso(now()), code_hash, expires, iso(now()), customer["id"]),
        )
        audit(conn, "customer", customer["id"], "customer.email_verification_requested", "customer", int(customer["id"]), {})
    sent = False
    try:
        sent = _send_email(customer["email"], "Código de verificação DroidMalha", f"Seu código de verificação é {code}. Ele vale por 30 minutos. Se não foi você, ignore esta mensagem.")
    except Exception:
        sent = False
    if sent:
        return {"email_verified": False, "delivery": "email", "message": "Enviamos um código de 6 dígitos para o seu e-mail. Ele vale por 30 minutos."}
    return {
        "email_verified": False,
        "delivery": "assisted",
        "message": "Verificação assistida: fale com o suporte pelo WhatsApp/e-mail oficiais informando o e-mail da conta; após conferir que é você, o administrador marca o e-mail como verificado. Nunca envie senha ou código 2FA.",
        "support": support_config(),
    }


@app.post("/customer/email-verification/confirm")
def customer_email_verification_confirm(payload: EmailVerifyConfirm, request: Request, customer: dict = Depends(require_customer)) -> dict:
    enforce_rate_limit(request, "email-verify-confirm", 10, 3600, str(customer["id"]))
    expected = customer.get("email_verification_code_hash")
    expires = customer.get("email_verification_expires_at")
    provided = hashlib.sha256(f"{customer['id']}:{payload.code}".encode()).hexdigest()
    if not expected or not expires or parse_dt(expires) <= now() or not secrets.compare_digest(provided, expected):
        raise HTTPException(status_code=401, detail="Código inválido ou expirado. Solicite um novo código.")
    with db() as conn:
        conn.execute(
            "UPDATE customers SET email_verified_at = ?, email_verification_code_hash = NULL, email_verification_expires_at = NULL, updated_at = ? WHERE id = ?",
            (iso(now()), iso(now()), customer["id"]),
        )
        audit(conn, "customer", customer["id"], "customer.email_verified", "customer", int(customer["id"]), {"method": "code"})
    return {"email_verified": True, "message": "E-mail verificado."}


@app.post("/admin/customers/{customer_id}/verify-email", dependencies=[Depends(require_admin)])
def admin_verify_customer_email(customer_id: int) -> dict:
    """Verificação assistida: só após conferir a identidade pelo canal oficial."""
    init_db()
    with db() as conn:
        customer = conn.execute("SELECT id FROM customers WHERE id = ?", (customer_id,)).fetchone()
        if not customer:
            raise HTTPException(status_code=404, detail="Cliente não encontrado")
        conn.execute(
            "UPDATE customers SET email_verified_at = ?, email_verification_code_hash = NULL, email_verification_expires_at = NULL, updated_at = ? WHERE id = ?",
            (iso(now()), iso(now()), customer_id),
        )
        audit(conn, "admin", "admin", "customer.email_verified", "customer", customer_id, {"method": "assisted"})
    return {"email_verified": True, "message": "E-mail marcado como verificado (processo assistido)."}


@app.get("/customer/data-export")
def customer_data_export(request: Request, customer: dict = Depends(require_customer)) -> dict:
    enforce_rate_limit(request, "data-export", 5, 3600, str(customer["id"]))
    with db() as conn:
        orders = conn.execute("SELECT * FROM orders WHERE customer_id = ? ORDER BY id", (customer["id"],)).fetchall()
        licenses = conn.execute("SELECT * FROM licenses WHERE customer_id = ? ORDER BY id", (customer["id"],)).fetchall()
        devices = conn.execute("SELECT d.* FROM devices d JOIN licenses l ON l.id = d.license_id WHERE l.customer_id = ? ORDER BY d.id", (customer["id"],)).fetchall()
        tasks = conn.execute("SELECT * FROM tasks WHERE customer_id = ? ORDER BY id", (customer["id"],)).fetchall()
        tickets = conn.execute("SELECT * FROM support_tickets WHERE customer_id = ? ORDER BY id", (customer["id"],)).fetchall()
        audit(conn, "customer", customer["id"], "customer.data_exported", "customer", int(customer["id"]), {})
        return {"exported_at": iso(now()), "customer": profile_dict(customer), "orders": [order_dict(r) for r in orders], "licenses": [license_dict(r, include_key=False) for r in licenses], "devices": [device_dict(r, customer_view=True) for r in devices], "tasks": [task_dict(r) for r in tasks], "tickets": [ticket_dict(conn, r, include_messages=True) for r in tickets]}

@app.delete("/customer/account")
def customer_delete_account(payload: AccountDelete, request: Request, customer: dict = Depends(require_customer)) -> dict:
    enforce_rate_limit(request, "account-delete", 3, 3600, str(customer["id"]))
    if not verify_password(payload.password, customer["password_hash"]):
        raise HTTPException(status_code=401, detail="Senha inválida")
    with db() as conn:
        active = conn.execute("SELECT id FROM orders WHERE customer_id = ? AND status = 'active'", (customer["id"],)).fetchone()
        if active:
            raise HTTPException(status_code=409, detail="Cancele a assinatura ativa no portal (Assinatura e pedidos) e aguarde o fim do período antes de excluir a conta")
        # Minimização: remove conteúdo pessoal e mantém apenas registros
        # financeiros/operacionais anonimizados pelo período legal aplicável.
        conn.execute("DELETE FROM support_messages WHERE ticket_id IN (SELECT id FROM support_tickets WHERE customer_id = ?)", (customer["id"],))
        conn.execute("DELETE FROM support_tickets WHERE customer_id = ?", (customer["id"],))
        conn.execute("UPDATE tasks SET payload_json = '{}', result_json = NULL, error = NULL WHERE customer_id = ?", (customer["id"],))
        conn.execute("UPDATE orders SET payment_proof_text = NULL, admin_note = NULL WHERE customer_id = ?", (customer["id"],))
        conn.execute("UPDATE licenses SET client_email = ?, customer_id = NULL, status = 'cancelled' WHERE customer_id = ?", (f"deleted-{customer['id']}@invalid.local", customer["id"]))
        conn.execute("UPDATE customers SET email = ?, password_hash = ?, name = NULL, phone = NULL, status = 'deleted', totp_secret_encrypted = NULL, totp_pending_encrypted = NULL, totp_enabled = 0, recovery_codes_hash = NULL, token_version = token_version + 1, deleted_at = ?, updated_at = ? WHERE id = ?", (f"deleted-{customer['id']}@invalid.local", hash_password(secrets.token_urlsafe(32)), iso(now()), iso(now()), customer["id"]))
        audit(conn, "customer", customer["id"], "customer.account_deleted", "customer", int(customer["id"]), {})
    response = JSONResponse(content={"message": "Conta excluída e dados pessoais removidos/anonimizados, ressalvados registros que a lei exige reter."})
    response.delete_cookie(CUSTOMER_COOKIE, path="/", httponly=True, secure=_cookie_secure(request), samesite="lax")
    return response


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
        "public_urls": PUBLIC_URLS,
        "schema_version": SCHEMA_VERSION,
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
def admin_orders(status: str | None = Query(default=None), page: int = Query(1, ge=1, le=1000), page_size: int = Query(100, ge=1, le=500)) -> dict:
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
    result["license"] = license_dict(license_row, include_key=True)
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
    result["license"] = license_dict(license_row, include_key=True)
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
        raise HTTPException(status_code=422, detail="Licença inválida ou indisponível")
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
def admin_audit_log(entity_type: str | None = Query(default=None), entity_id: int | None = Query(default=None), page: int = Query(1, ge=1, le=1000), page_size: int = Query(100, ge=1, le=500)) -> dict:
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
    model_config = ConfigDict(extra="forbid")
    subject: str = Field(min_length=3, max_length=200)
    message: str | None = Field(default=None, min_length=1, max_length=5000)
    body: str | None = Field(default=None, min_length=1, max_length=5000)
    category: str = Field(default="general", max_length=50)
    priority: Literal["low", "normal", "high"] = "normal"
    order_id: int | None = None
    device_id: int | None = None


class TicketMessageCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: str | None = Field(default=None, min_length=1, max_length=5000)
    body: str | None = Field(default=None, min_length=1, max_length=5000)


class TicketPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["open", "answered", "closed"] | None = None
    priority: Literal["low", "normal", "high"] | None = None


class AdminCustomerPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["active", "suspended"] | None = None
    name: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=30)


class DeviceStatusPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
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
        "subject": decrypt_text(row["subject"]),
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
        result["customer_email"] = mask_email(row.get("customer_email"))
        result["customer_name"] = decrypt_text(row.get("customer_name"))
    if include_messages:
        messages = conn.execute(
            "SELECT * FROM support_messages WHERE ticket_id = ? ORDER BY id", (row["id"],)
        ).fetchall()
        result["messages"] = [{**dict(message), "body": decrypt_text(message["body"])} for message in messages]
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
        (ticket["id"], author_type, str(author_id), encrypt_text(body), created),
    )
    conn.execute(
        "UPDATE support_tickets SET status = ?, last_message_at = ?, closed_at = NULL, updated_at = ? WHERE id = ?",
        (new_status, created, created, ticket["id"]),
    )
    return conn.execute("SELECT * FROM support_tickets WHERE id = ?", (ticket["id"],)).fetchone()


@app.post("/customer/support/tickets", status_code=201)
@app.post("/customer/tickets", status_code=201)
def customer_create_ticket(payload: TicketCreate, request: Request, customer: dict = Depends(require_customer)) -> dict:
    enforce_rate_limit(request, "support-tickets", 10, 3600, str(customer["id"]))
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
            (customer["id"], encrypt_text(payload.subject.strip()), payload.category, payload.priority, payload.order_id, payload.device_id, created, created, created),
        )
        ticket_id = int(cursor.lastrowid)
        conn.execute(
            "INSERT INTO support_messages (ticket_id, author_type, author_id, body, created_at) VALUES (?, 'customer', ?, ?, ?)",
            (ticket_id, str(customer["id"]), encrypt_text(body), created),
        )
        row = conn.execute("SELECT * FROM support_tickets WHERE id = ?", (ticket_id,)).fetchone()
        audit(conn, "customer", customer["id"], "ticket.created", "ticket", ticket_id, {"category": payload.category})
        return ticket_dict(conn, row, include_messages=True)


@app.get("/customer/support/tickets")
@app.get("/customer/tickets")
def customer_tickets(customer: dict = Depends(require_customer), status: str | None = Query(default=None), page: int = Query(1, ge=1, le=1000), page_size: int = Query(50, ge=1, le=200)) -> dict:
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
def customer_ticket_message(ticket_id: int, payload: TicketMessageCreate, request: Request, customer: dict = Depends(require_customer)) -> dict:
    enforce_rate_limit(request, "support-messages", 60, 3600, str(customer["id"]))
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
def admin_tickets(status: str | None = Query(default=None), customer_id: int | None = Query(default=None), page: int = Query(1, ge=1, le=1000), page_size: int = Query(100, ge=1, le=500)) -> dict:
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
    profile = profile_dict(customer)
    profile["email"] = mask_email(profile["email"])
    profile["phone"] = mask_phone(profile.get("phone"))
    return {
        **profile,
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
def admin_customers(search: str | None = Query(default=None), page: int = Query(1, ge=1, le=1000), page_size: int = Query(100, ge=1, le=500)) -> dict:
    init_db()
    with db() as conn:
        rows = conn.execute("SELECT * FROM customers ORDER BY id DESC").fetchall()
        if search:
            needle = search.strip().lower()
            rows = [row for row in rows if needle in (row.get("email") or "").lower() or needle in (decrypt_text(row.get("name")) or "").lower()]
        items = [_admin_customer_summary(conn, row) for row in rows]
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
        token_version = int(customer.get("token_version") or 0) + (1 if status == "suspended" and customer.get("status") != "suspended" else 0)
        conn.execute(
            "UPDATE customers SET status = ?, name = ?, phone = ?, token_version = ?, updated_at = ? WHERE id = ?",
            (status, encrypt_text(name), encrypt_text(phone), token_version, iso(now()), customer_id),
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
        "public_urls": PUBLIC_URLS,
        "schema_version": SCHEMA_VERSION,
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
def list_licenses(page: int = Query(1, ge=1, le=1000), page_size: int = Query(100, ge=1, le=500)) -> dict:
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
        item["customer_email"] = mask_email(r.get("customer_email"))
        item["customer_name"] = decrypt_text(r.get("customer_name"))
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
    result = license_dict(row, include_key=True)
    result["days_valid"] = payload.days_valid
    return result


@app.get("/admin/devices", dependencies=[Depends(require_admin)])
def list_devices(
    customer_id: int | None = Query(default=None),
    license_id: int | None = Query(default=None),
    status: str | None = Query(default=None),
    provider: str | None = Query(default=None),
    page: int = Query(1, ge=1, le=1000),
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
    if payload.proxy_protocol and payload.proxy_protocol.lower() not in {"http", "https", "socks5"}:
        raise HTTPException(status_code=422, detail="Protocolo de proxy inválido")
    if payload.proxy_status not in {"not_configured", "configured", "active", "error", "simulated", "disabled"}:
        raise HTTPException(status_code=422, detail="Status de proxy inválido")
    if payload.provider_status not in {"not_provisioned", "provisioned", "active", "error", "simulated", "disabled"}:
        raise HTTPException(status_code=422, detail="Status de provedor inválido")
    if payload.proxy_host and (not re.fullmatch(r"[A-Za-z0-9.-]+", payload.proxy_host) or ".." in payload.proxy_host):
        raise HTTPException(status_code=422, detail="Host de proxy inválido")
    if payload.external_device_id and re.search(r"[\s;|&$`<>]", payload.external_device_id):
        raise HTTPException(status_code=422, detail="ID externo inválido")
    init_db()
    encrypted = encrypt_proxy_password(payload.proxy_password)
    with db() as conn:
        if not conn.execute("SELECT id FROM devices WHERE id = ?", (device_id,)).fetchone():
            raise HTTPException(status_code=404, detail="Dispositivo não encontrado")
        conn.execute(
            """
            UPDATE devices SET provider = ?, external_device_id = ?, provider_status = ?,
                proxy_protocol = ?, proxy_host = ?, proxy_port = ?, proxy_username = COALESCE(?, proxy_username),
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
    page: int = Query(1, ge=1, le=1000),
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
def list_shifts(page: int = Query(1, ge=1, le=1000), page_size: int = Query(100, ge=1, le=500)) -> dict:
    init_db()
    with db() as conn:
        rows = conn.execute("SELECT * FROM shifts ORDER BY id DESC").fetchall()
    return paginate([dict(r) for r in rows], page, page_size)


@app.post("/devices/start-shift", dependencies=[Depends(require_admin)], status_code=201)
def start_shift(payload: StartShift) -> dict:
    init_db()
    started = now()
    with db() as conn:
        devices = conn.execute("SELECT d.* FROM devices d JOIN licenses l ON l.id = d.license_id WHERE d.status NOT IN ('running', 'disabled') AND l.status = 'active' AND l.expires_at > ? ORDER BY d.id", (iso(started),)).fetchall()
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



# ---------------------------------------------------------------------------
# Farm local: agente outbound-only no PC do operador.
# O agente inicia TODAS as conexões para a API (HTTPS). Nenhuma porta do PC,
# do Docker ou do ADB é aberta para a internet. O token do nó é mostrado uma
# única vez, guardado só como HMAC-SHA256, tem expiração e pode ser revogado
# ou rotacionado pelo admin. Cada nó só enxerga tarefas de aparelhos que o
# admin atribuiu explicitamente a ele (farm_node_id + local_slot).
# ---------------------------------------------------------------------------

class FarmNodeCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=2, max_length=80)
    capacity: int = Field(default=4, ge=1, le=16)
    max_concurrent: int = Field(default=4, ge=1, le=16)
    token_ttl_days: int = Field(default=90, ge=1, le=365)


class FarmPairRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(min_length=16, max_length=200)
    agent_version: str = Field(default="", max_length=40)


class FarmSlotHeartbeat(BaseModel):
    model_config = ConfigDict(extra="forbid")
    slot: int = Field(ge=1, le=16)
    status: Literal["online", "offline", "error", "starting"] = "offline"


class FarmHeartbeat(BaseModel):
    model_config = ConfigDict(extra="forbid")
    agent_version: str = Field(default="", max_length=40)
    slots: list[FarmSlotHeartbeat] = Field(default_factory=list, max_length=16)
    running_task_ids: list[int] = Field(default_factory=list, max_length=16)


class FarmClaimRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    max_tasks: int = Field(default=1, ge=1, le=8)


class FarmTaskResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["completed", "failed"]
    message: str = Field(default="", max_length=300)
    error_code: str = Field(default="", max_length=60)


class FarmDeviceAssign(BaseModel):
    model_config = ConfigDict(extra="forbid")
    local_slot: int = Field(ge=1, le=16)


def _farm_secret_hash(secret: str) -> str:
    return hmac.new(SESSION_SIGNING_KEY.encode(), secret.encode(), hashlib.sha256).hexdigest()


def _farm_node_dict(row: dict, devices: list[dict] | None = None) -> dict:
    last_seen = row.get("last_seen_at")
    online = bool(last_seen and parse_dt(last_seen) > now() - timedelta(seconds=90) and row["status"] == "active")
    result = {
        "id": row["id"], "name": row["name"], "status": row["status"],
        "capacity": row["capacity"], "max_concurrent": row["max_concurrent"],
        "online": online, "agent_version": row.get("agent_version"),
        "last_seen_at": last_seen, "paired_at": row.get("paired_at"),
        "token_expires_at": row.get("token_expires_at"),
        "token_revoked_at": row.get("token_revoked_at"),
        "created_at": row["created_at"], "updated_at": row["updated_at"],
    }
    if devices is not None:
        result["devices"] = [
            {"id": d["id"], "local_slot": d.get("local_slot"), "status": d["status"],
             "provider_status": d.get("provider_status"), "last_heartbeat": d.get("last_heartbeat")}
            for d in devices
        ]
    return result


def _issue_farm_token(conn: Connection, node: dict, ttl_days: int) -> tuple[str, str]:
    secret = secrets.token_urlsafe(32)
    token = f"dpnode_{node['id']}_{secret}"
    expires = iso(now() + timedelta(days=max(1, min(ttl_days, 365))))
    conn.execute(
        "UPDATE farm_nodes SET token_hash = ?, token_expires_at = ?, token_revoked_at = NULL, status = 'active', updated_at = ? WHERE id = ?",
        (_farm_secret_hash(token), expires, iso(now()), node["id"]),
    )
    return token, expires


def _issue_pairing_code(conn: Connection, node_id: int) -> tuple[str, str]:
    conn.execute("UPDATE farm_pairing_codes SET used_at = ? WHERE node_id = ? AND used_at IS NULL", (iso(now()), node_id))
    code = "dp-pair-" + secrets.token_urlsafe(24)
    expires = iso(now() + timedelta(minutes=max(1, min(FARM_PAIRING_TTL_MINUTES, 60))))
    conn.execute(
        "INSERT INTO farm_pairing_codes (node_id, code_hash, expires_at, created_at) VALUES (?, ?, ?, ?)",
        (node_id, _farm_secret_hash(code), expires, iso(now())),
    )
    return code, expires


def require_farm_node(x_farm_node_token: str | None = Header(default=None)) -> dict:
    if not x_farm_node_token or len(x_farm_node_token) > 300:
        raise HTTPException(status_code=401, detail="Token do nó inválido ou expirado")
    init_db()
    with db() as conn:
        node = conn.execute("SELECT * FROM farm_nodes WHERE token_hash = ?", (_farm_secret_hash(x_farm_node_token.strip()),)).fetchone()
    if not node or node["status"] != "active" or node.get("token_revoked_at"):
        raise HTTPException(status_code=401, detail="Token do nó inválido ou expirado")
    if not node.get("token_expires_at") or parse_dt(node["token_expires_at"]) <= now():
        raise HTTPException(status_code=401, detail="Token do nó inválido ou expirado")
    return node


@app.post("/admin/farm-nodes", dependencies=[Depends(require_admin)], status_code=201)
def admin_create_farm_node(payload: FarmNodeCreate) -> dict:
    if payload.max_concurrent > payload.capacity:
        raise HTTPException(status_code=422, detail="max_concurrent não pode passar da capacidade")
    init_db()
    created = iso(now())
    with db() as conn:
        cursor = conn.execute(
            "INSERT INTO farm_nodes (name, status, capacity, max_concurrent, created_at, updated_at) VALUES (?, 'pending', ?, ?, ?, ?)",
            (payload.name.strip(), payload.capacity, payload.max_concurrent, created, created),
        )
        node_id = int(cursor.lastrowid)
        code, expires = _issue_pairing_code(conn, node_id)
        node = conn.execute("SELECT * FROM farm_nodes WHERE id = ?", (node_id,)).fetchone()
        audit(conn, "admin", "admin", "farm_node.created", "farm_node", node_id, {"capacity": payload.capacity})
    return {"node": _farm_node_dict(node), "pairing_code": code, "pairing_expires_at": expires,
            "token_ttl_days": payload.token_ttl_days,
            "warning": "Código de pareamento de uso único. Guarde fora do Git e use em até 15 minutos."}


@app.get("/admin/farm-nodes", dependencies=[Depends(require_admin)])
def admin_list_farm_nodes() -> dict:
    init_db()
    with db() as conn:
        nodes = conn.execute("SELECT * FROM farm_nodes ORDER BY id DESC").fetchall()
        items = []
        for node in nodes:
            devices = conn.execute("SELECT * FROM devices WHERE farm_node_id = ? ORDER BY local_slot", (node["id"],)).fetchall()
            items.append(_farm_node_dict(node, devices))
    return {"items": items, "total": len(items)}


@app.post("/admin/farm-nodes/{node_id}/pairing-code", dependencies=[Depends(require_admin)])
def admin_new_pairing_code(node_id: int) -> dict:
    init_db()
    with db() as conn:
        node = conn.execute("SELECT * FROM farm_nodes WHERE id = ?", (node_id,)).fetchone()
        if not node or node["status"] == "revoked":
            raise HTTPException(status_code=404, detail="Nó não encontrado ou revogado")
        code, expires = _issue_pairing_code(conn, node_id)
        audit(conn, "admin", "admin", "farm_node.pairing_code_issued", "farm_node", node_id, {})
    return {"pairing_code": code, "pairing_expires_at": expires,
            "warning": "Ao parear, o token anterior deste nó deixa de valer."}


@app.post("/admin/farm-nodes/{node_id}/rotate-token", dependencies=[Depends(require_admin)])
def admin_rotate_farm_token(node_id: int) -> dict:
    init_db()
    with db() as conn:
        node = conn.execute("SELECT * FROM farm_nodes WHERE id = ?", (node_id,)).fetchone()
        if not node or node["status"] == "revoked":
            raise HTTPException(status_code=404, detail="Nó não encontrado ou revogado")
        token, expires = _issue_farm_token(conn, node, FARM_NODE_TOKEN_TTL_DAYS)
        audit(conn, "admin", "admin", "farm_node.token_rotated", "farm_node", node_id, {})
    return {"node_token": token, "token_expires_at": expires,
            "warning": "Token mostrado uma única vez. Atualize o agente local e reinicie-o."}


@app.post("/admin/farm-nodes/{node_id}/revoke", dependencies=[Depends(require_admin)])
def admin_revoke_farm_node(node_id: int) -> dict:
    init_db()
    with db() as conn:
        node = conn.execute("SELECT * FROM farm_nodes WHERE id = ?", (node_id,)).fetchone()
        if not node:
            raise HTTPException(status_code=404, detail="Nó não encontrado")
        conn.execute(
            "UPDATE farm_nodes SET status = 'revoked', token_hash = NULL, token_revoked_at = ?, updated_at = ? WHERE id = ?",
            (iso(now()), iso(now()), node_id),
        )
        conn.execute("UPDATE farm_pairing_codes SET used_at = ? WHERE node_id = ? AND used_at IS NULL", (iso(now()), node_id))
        # Tarefas em andamento voltam para a fila; o nó revogado não reporta mais.
        conn.execute(
            "UPDATE tasks SET status = 'queued', farm_node_id = NULL, claimed_at = NULL, lease_expires_at = NULL, updated_at = ? WHERE farm_node_id = ? AND status = 'running'",
            (iso(now()), node_id),
        )
        audit(conn, "admin", "admin", "farm_node.revoked", "farm_node", node_id, {})
        node = conn.execute("SELECT * FROM farm_nodes WHERE id = ?", (node_id,)).fetchone()
    return {"node": _farm_node_dict(node)}


@app.put("/admin/farm-nodes/{node_id}/devices/{device_id}", dependencies=[Depends(require_admin)])
def admin_assign_device_to_farm_node(node_id: int, device_id: int, payload: FarmDeviceAssign) -> dict:
    init_db()
    with db() as conn:
        node = conn.execute("SELECT * FROM farm_nodes WHERE id = ?", (node_id,)).fetchone()
        device = conn.execute("SELECT * FROM devices WHERE id = ?", (device_id,)).fetchone()
        if not node or node["status"] == "revoked":
            raise HTTPException(status_code=404, detail="Nó não encontrado ou revogado")
        if not device:
            raise HTTPException(status_code=404, detail="Dispositivo não encontrado")
        if payload.local_slot > int(node["capacity"]):
            raise HTTPException(status_code=422, detail="Slot acima da capacidade do nó")
        clash = conn.execute(
            "SELECT id FROM devices WHERE farm_node_id = ? AND local_slot = ? AND id <> ?",
            (node_id, payload.local_slot, device_id),
        ).fetchone()
        if clash:
            raise HTTPException(status_code=409, detail="Slot já ocupado neste nó")
        conn.execute(
            "UPDATE devices SET farm_node_id = ?, local_slot = ?, provider = 'local', external_device_id = ?, provider_status = 'provisioned', updated_at = ? WHERE id = ?",
            (node_id, payload.local_slot, f"redroid-{payload.local_slot}:5555", iso(now()), device_id),
        )
        audit(conn, "admin", "admin", "farm_node.device_assigned", "device", device_id,
              {"farm_node_id": node_id, "local_slot": payload.local_slot})
        updated = conn.execute("SELECT * FROM devices WHERE id = ?", (device_id,)).fetchone()
    return device_dict(updated)


@app.delete("/admin/farm-nodes/{node_id}/devices/{device_id}", dependencies=[Depends(require_admin)])
def admin_unassign_device_from_farm_node(node_id: int, device_id: int) -> dict:
    init_db()
    with db() as conn:
        cursor = conn.execute(
            "UPDATE devices SET farm_node_id = NULL, local_slot = NULL, provider_status = 'not_provisioned', updated_at = ? WHERE id = ? AND farm_node_id = ?",
            (iso(now()), device_id, node_id),
        )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Aparelho não está neste nó")
        audit(conn, "admin", "admin", "farm_node.device_unassigned", "device", device_id, {"farm_node_id": node_id})
    return {"ok": True}


@app.post("/farm-agent/pair")
def farm_agent_pair(payload: FarmPairRequest, request: Request) -> dict:
    enforce_rate_limit(request, "farm-pair", 10, 600)
    init_db()
    with db() as conn:
        row = conn.execute(
            "SELECT * FROM farm_pairing_codes WHERE code_hash = ? AND used_at IS NULL",
            (_farm_secret_hash(payload.code.strip()),),
        ).fetchone()
        if not row or parse_dt(row["expires_at"]) <= now():
            raise HTTPException(status_code=401, detail="Código de pareamento inválido ou expirado")
        node = conn.execute("SELECT * FROM farm_nodes WHERE id = ?", (row["node_id"],)).fetchone()
        if not node or node["status"] == "revoked":
            raise HTTPException(status_code=401, detail="Código de pareamento inválido ou expirado")
        cursor = conn.execute(
            "UPDATE farm_pairing_codes SET used_at = ? WHERE id = ? AND used_at IS NULL", (iso(now()), row["id"])
        )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=401, detail="Código de pareamento inválido ou expirado")
        token, expires = _issue_farm_token(conn, node, FARM_NODE_TOKEN_TTL_DAYS)
        conn.execute(
            "UPDATE farm_nodes SET paired_at = ?, last_seen_at = ?, agent_version = ?, updated_at = ? WHERE id = ?",
            (iso(now()), iso(now()), payload.agent_version[:40] or None, iso(now()), node["id"]),
        )
        audit(conn, "farm_node", node["id"], "farm_node.paired", "farm_node", node["id"], {})
        node = conn.execute("SELECT * FROM farm_nodes WHERE id = ?", (node["id"],)).fetchone()
    return {"node": _farm_node_dict(node), "node_token": token, "token_expires_at": expires,
            "poll_seconds": 5, "heartbeat_seconds": 30}


@app.post("/farm-agent/heartbeat")
def farm_agent_heartbeat(payload: FarmHeartbeat, request: Request, node: dict = Depends(require_farm_node)) -> dict:
    enforce_rate_limit(request, "farm-heartbeat", 240, 600, str(node["id"]))
    slots = {item.slot: item.status for item in payload.slots if item.slot <= int(node["capacity"])}
    if len(slots) != len(payload.slots):
        raise HTTPException(status_code=422, detail="Slot duplicado ou acima da capacidade")
    lease = iso(now() + timedelta(seconds=max(60, min(FARM_TASK_LEASE_SECONDS, 900))))
    with db() as conn:
        conn.execute(
            "UPDATE farm_nodes SET last_seen_at = ?, agent_version = COALESCE(NULLIF(?, ''), agent_version), updated_at = ? WHERE id = ?",
            (iso(now()), payload.agent_version[:40], iso(now()), node["id"]),
        )
        for slot, status in slots.items():
            provider_status = {"online": "active", "starting": "provisioned", "offline": "error", "error": "error"}[status]
            conn.execute(
                "UPDATE devices SET provider_status = ?, last_heartbeat = ?, updated_at = ? WHERE farm_node_id = ? AND local_slot = ?",
                (provider_status, iso(now()), iso(now()), node["id"], slot),
            )
        for task_id in payload.running_task_ids:
            conn.execute(
                "UPDATE tasks SET lease_expires_at = ?, updated_at = ? WHERE id = ? AND farm_node_id = ? AND status = 'running'",
                (lease, iso(now()), int(task_id), node["id"]),
            )
        # Lease vencida: devolve para a fila (agente caiu/PC desligou).
        conn.execute(
            "UPDATE tasks SET status = 'queued', farm_node_id = NULL, claimed_at = NULL, lease_expires_at = NULL, updated_at = ? WHERE provider = 'local' AND status = 'running' AND lease_expires_at IS NOT NULL AND lease_expires_at <= ?",
            (iso(now()), iso(now())),
        )
    return {"ok": True, "server_time": iso(now()), "heartbeat_seconds": 30, "poll_seconds": 5}


@app.post("/farm-agent/tasks/claim")
def farm_agent_claim(payload: FarmClaimRequest, request: Request, node: dict = Depends(require_farm_node)) -> dict:
    enforce_rate_limit(request, "farm-claim", 600, 600, str(node["id"]))
    claimed: list[dict] = []
    with db() as conn:
        conn.execute(
            "UPDATE farm_nodes SET last_seen_at = ?, updated_at = ? WHERE id = ?", (iso(now()), iso(now()), node["id"])
        )
        conn.execute(
            "UPDATE tasks SET status = 'queued', farm_node_id = NULL, claimed_at = NULL, lease_expires_at = NULL, updated_at = ? WHERE provider = 'local' AND status = 'running' AND lease_expires_at IS NOT NULL AND lease_expires_at <= ?",
            (iso(now()), iso(now())),
        )
        running = conn.execute(
            "SELECT COUNT(*) AS total FROM tasks WHERE farm_node_id = ? AND status = 'running'", (node["id"],)
        ).fetchone()["total"]
        allowance = max(0, min(payload.max_tasks, int(node["max_concurrent"]) - int(running)))
        for _ in range(allowance):
            task = conn.execute(
                """
                SELECT t.*, d.local_slot AS local_slot
                FROM tasks t
                JOIN devices d ON d.id = t.device_id
                JOIN licenses l ON l.id = t.license_id
                LEFT JOIN customers c ON c.id = l.customer_id
                WHERE t.status = 'queued' AND t.provider = 'local'
                  AND d.farm_node_id = ? AND d.local_slot IS NOT NULL
                  AND d.status <> 'disabled' AND l.status = 'active' AND l.expires_at > ?
                  AND (c.id IS NULL OR c.status = 'active')
                  AND (t.scheduled_at IS NULL OR t.scheduled_at <= ?)
                ORDER BY t.id LIMIT 1
                """,
                (node["id"], iso(now()), iso(now())),
            ).fetchone()
            if not task:
                break
            lease = iso(now() + timedelta(seconds=max(60, min(FARM_TASK_LEASE_SECONDS, 900))))
            cursor = conn.execute(
                "UPDATE tasks SET status = 'running', farm_node_id = ?, claimed_at = ?, lease_expires_at = ?, attempts = attempts + 1, started_at = ?, updated_at = ? WHERE id = ? AND status = 'queued'",
                (node["id"], iso(now()), lease, iso(now()), iso(now()), task["id"]),
            )
            if cursor.rowcount == 0:
                continue
            try:
                task_payload = json.loads(task["payload_json"] or "{}")
            except json.JSONDecodeError:
                task_payload = {}
            claimed.append({
                "id": task["id"], "device_id": task["device_id"], "local_slot": task["local_slot"],
                "task_type": task["task_type"], "payload": task_payload,
                "lease_expires_at": lease, "attempts": int(task["attempts"] or 0) + 1,
            })
    return {"tasks": claimed, "poll_seconds": 5}


@app.post("/farm-agent/tasks/{task_id}/heartbeat")
def farm_agent_task_heartbeat(task_id: int, node: dict = Depends(require_farm_node)) -> dict:
    lease = iso(now() + timedelta(seconds=max(60, min(FARM_TASK_LEASE_SECONDS, 900))))
    with db() as conn:
        cursor = conn.execute(
            "UPDATE tasks SET lease_expires_at = ?, updated_at = ? WHERE id = ? AND farm_node_id = ? AND status = 'running'",
            (lease, iso(now()), task_id, node["id"]),
        )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Tarefa não está atribuída a este nó")
    return {"ok": True, "lease_expires_at": lease}


@app.post("/farm-agent/tasks/{task_id}/result")
def farm_agent_task_result(task_id: int, payload: FarmTaskResult, request: Request, node: dict = Depends(require_farm_node)) -> dict:
    enforce_rate_limit(request, "farm-result", 600, 600, str(node["id"]))
    safe_message = re.sub(r"https?://\S+", "[url omitida]", payload.message).strip()[:300]
    safe_code = re.sub(r"[^A-Za-z0-9_.-]", "", payload.error_code)[:60]
    with db() as conn:
        task = conn.execute(
            "SELECT * FROM tasks WHERE id = ? AND farm_node_id = ? AND status = 'running'", (task_id, node["id"])
        ).fetchone()
        if not task:
            raise HTTPException(status_code=404, detail="Tarefa não está atribuída a este nó")
        if task.get("lease_expires_at") and parse_dt(task["lease_expires_at"]) <= now():
            raise HTTPException(status_code=409, detail="Lease da tarefa expirou; ela voltará para a fila")
        result = {"simulated": False, "message": safe_message or ("Concluída no nó local." if payload.status == "completed" else "Falhou no nó local."),
                  "error_code": safe_code or None, "farm_node_id": node["id"]}
        conn.execute(
            "UPDATE tasks SET status = ?, result_json = ?, error = ?, completed_at = ?, lease_expires_at = NULL, updated_at = ? WHERE id = ? AND farm_node_id = ? AND status = 'running'",
            (payload.status, json.dumps(result), None if payload.status == "completed" else (safe_code or "local_task_failed"),
             iso(now()), iso(now()), task_id, node["id"]),
        )
        if payload.status == "completed":
            new_status = "stopped" if task["task_type"] == "device_stop" else "running"
            conn.execute(
                "UPDATE devices SET status = ?, provider_status = 'active', last_heartbeat = ?, updated_at = ? WHERE id = ? AND farm_node_id = ?",
                (new_status, iso(now()), iso(now()), task["device_id"], node["id"]),
            )
        elif task["task_type"] in {"device_start", "device_stop"}:
            conn.execute(
                "UPDATE devices SET status = 'error', provider_status = 'error', last_heartbeat = ?, updated_at = ? WHERE id = ? AND farm_node_id = ?",
                (iso(now()), iso(now()), task["device_id"], node["id"]),
            )
        audit(conn, "farm_node", node["id"], f"farm_task.{payload.status}", "task", task_id,
              {"device_id": task["device_id"], "error_code": safe_code or None})
    return {"ok": True, "task_id": task_id, "status": payload.status}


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
        device = conn.execute("""
            SELECT d.*, l.status AS license_status, l.expires_at AS license_expires_at, c.status AS customer_status
            FROM devices d JOIN licenses l ON l.id = d.license_id LEFT JOIN customers c ON c.id = l.customer_id
            WHERE d.id = ?
        """, (task["device_id"],)).fetchone()
    if not device:
        _finish_task(task["id"], "failed", error="Dispositivo removido")
        return
    if device.get("status") == "disabled" or device.get("license_status") != "active" or parse_dt(device["license_expires_at"]) <= now() or device.get("customer_status") not in {None, "active"}:
        _finish_task(task["id"], "failed", error="Licença/cliente inativo no momento da execução")
        return
    payload = json.loads(task["payload_json"] or "{}")
    provider_name = (task.get("provider") or device.get("provider") or "simulated").lower()
    try:
        provider = get_provider(provider_name)
        if task["task_type"] == "wait":
            seconds = min(float(payload.get("seconds", 5)), 30)
            if provider_name != "simulated":
                time.sleep(seconds)
            result = provider.execute(device, "wait", payload)
        elif task["task_type"] == "tiktok_routine":
            steps = []
            opened = provider.execute(device, "open_app", {"package_name": TIKTOK_PACKAGE})
            steps.append({"step": "open_tiktok", "status": opened.status, "external_task_id": opened.external_task_id})
            repetitions = min(int(payload.get("repetitions", 5)), 20)
            interval = min(float(payload.get("interval_seconds", 8)), 15)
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
            result={"simulated": result.simulated, "message": result.message, "provider_response": None},
            external_id=result.external_task_id,
        )
        if task["task_type"] == "device_start" and result.status in {"completed", "submitted"}:
            _set_device_status(device["id"], "running")
        elif task["task_type"] == "device_stop" and result.status in {"completed", "submitted"}:
            _set_device_status(device["id"], "stopped")
        elif result.status == "completed":
            _set_device_status(device["id"], "running")
    except Exception as exc:
        _finish_task(task["id"], "failed", error="Falha do provedor; detalhes omitidos por segurança")
        if task["task_type"] in {"device_start", "device_stop"}:
            _set_device_status(device["id"], "error")


def process_next_task() -> bool:
    init_db()
    # Primeiro consulta tarefas reais já submetidas.
    with db() as conn:
        submitted = conn.execute(
            "SELECT * FROM tasks WHERE status = 'submitted' AND provider <> 'local' AND external_task_id IS NOT NULL ORDER BY updated_at, id LIMIT 1"
        ).fetchone()
    if submitted and parse_dt(submitted["updated_at"]) > now() - timedelta(seconds=10):
        submitted = None
    if submitted:
        try:
            result = get_provider(submitted["provider"]).poll(str(submitted["external_task_id"]))
            if result.status == "completed":
                _finish_task(submitted["id"], "completed", {"simulated": result.simulated, "message": result.message, "provider_response": None}, external_id=result.external_task_id)
            else:
                with db() as conn:
                    conn.execute("UPDATE tasks SET updated_at = ? WHERE id = ?", (iso(now()), submitted["id"]))
        except Exception as exc:
            _finish_task(submitted["id"], "failed", error="Falha do provedor; detalhes omitidos por segurança")
        return True

    with db() as conn:
        if IS_POSTGRES:
            task = conn.execute(
                """
                SELECT * FROM tasks
                WHERE status = 'queued' AND provider <> 'local' AND (scheduled_at IS NULL OR scheduled_at <= ?)
                ORDER BY id FOR UPDATE SKIP LOCKED LIMIT 1
                """,
                (iso(now()),),
            ).fetchone()
        else:
            task = conn.execute(
                "SELECT * FROM tasks WHERE status = 'queued' AND provider <> 'local' AND (scheduled_at IS NULL OR scheduled_at <= ?) ORDER BY id LIMIT 1",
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



# --- Manutenção primordial gratuita: retenção LGPD, monitoramento/alerta,
# aviso de vencimento e rotação de chave. Roda no worker inline (Render
# free) e pode ser disparado pelo admin; nenhum serviço pago é exigido.
def _retention_days(name: str, default: int) -> int:
    try:
        return max(1, int(os.getenv(name, str(default))))
    except ValueError:
        return default

def run_retention() -> dict:
    """Expurgo/minimização conforme prazos documentados na privacidade.
    Pedidos/registros financeiros não são apagados aqui (retenção legal)."""
    init_db()
    now_dt = now()
    counts: dict[str, int] = {}
    with db() as conn:
        def run(label: str, sql: str, params: tuple) -> None:
            counts[label] = conn.execute(sql, params).rowcount
        run("revoked_sessions_expired", "DELETE FROM revoked_sessions WHERE expires_at <= ?", (iso(now_dt),))
        run("rate_limit_hits_old", "DELETE FROM rate_limit_hits WHERE hit_at <= ?", (time.time() - 86400,))
        run("auth_lockouts_stale", "DELETE FROM auth_lockouts WHERE locked_until <= ? AND updated_at <= ?",
            (time.time(), iso(now_dt - timedelta(days=30))))
        run("pairing_codes_old", "DELETE FROM farm_pairing_codes WHERE expires_at <= ?",
            (iso(now_dt - timedelta(days=30)),))
        run("email_verification_codes_expired",
            "UPDATE customers SET email_verification_code_hash = NULL, email_verification_expires_at = NULL "
            "WHERE email_verification_expires_at IS NOT NULL AND email_verification_expires_at <= ?", (iso(now_dt),))
        task_days = _retention_days("DROIDPULSE_RETENTION_TASKS_DAYS", 180)
        run("tasks_anonymized",
            "UPDATE tasks SET payload_json = '{}', result_json = NULL, error = NULL "
            "WHERE status IN ('completed', 'failed', 'cancelled') AND updated_at <= ? AND payload_json <> '{}'",
            (iso(now_dt - timedelta(days=task_days)),))
        ticket_days = _retention_days("DROIDPULSE_RETENTION_TICKETS_DAYS", 365)
        cutoff = iso(now_dt - timedelta(days=ticket_days))
        run("support_messages_deleted",
            "DELETE FROM support_messages WHERE ticket_id IN (SELECT id FROM support_tickets WHERE status = 'closed' AND COALESCE(closed_at, updated_at) <= ?)",
            (cutoff,))
        run("support_tickets_deleted",
            "DELETE FROM support_tickets WHERE status = 'closed' AND COALESCE(closed_at, updated_at) <= ?", (cutoff,))
        audit_days = _retention_days("DROIDPULSE_RETENTION_AUDIT_DAYS", 365)
        run("audit_log_old", "DELETE FROM audit_log WHERE created_at <= ? AND action NOT LIKE 'maintenance.%'",
            (iso(now_dt - timedelta(days=audit_days)),))
        run("shifts_old", "DELETE FROM shifts WHERE created_at <= ?",
            (iso(now_dt - timedelta(days=_retention_days("DROIDPULSE_RETENTION_SHIFTS_DAYS", 365))),))
        audit(conn, "system", "maintenance", "maintenance.retention", "system", None, counts)
    return {"status": "ok", "ran_at": iso(now_dt), "counts": counts}

def monitoring_snapshot() -> dict:
    init_db()
    now_dt = now()
    with db() as conn:
        def count(sql: str, params: tuple = ()) -> int:
            row = conn.execute(sql, params).fetchone()
            return int(list(row.values())[0]) if row else 0
        snapshot = {
            "status": "ok",
            "checked_at": iso(now_dt),
            "database": "postgresql" if IS_POSTGRES else "sqlite",
            "queued_tasks": count("SELECT COUNT(*) AS c FROM tasks WHERE status = 'queued'"),
            "stuck_tasks": count("SELECT COUNT(*) AS c FROM tasks WHERE status IN ('queued', 'running', 'submitted') AND updated_at <= ?",
                                 (iso(now_dt - timedelta(hours=2)),)),
            "failed_tasks_24h": count("SELECT COUNT(*) AS c FROM tasks WHERE status = 'failed' AND updated_at >= ?",
                                      (iso(now_dt - timedelta(hours=24)),)),
            "orders_pending_approval": count("SELECT COUNT(*) AS c FROM orders WHERE status = 'pending_approval'"),
            "orders_pending_approval_old": count("SELECT COUNT(*) AS c FROM orders WHERE status = 'pending_approval' AND updated_at <= ?",
                                                 (iso(now_dt - timedelta(hours=24)),)),
            "farm_nodes_offline": count("SELECT COUNT(*) AS c FROM farm_nodes WHERE status = 'active' AND (last_seen_at IS NULL OR last_seen_at <= ?)",
                                        (iso(now_dt - timedelta(minutes=15)),)),
            "subscriptions_expiring_7d": count(
                "SELECT COUNT(*) AS c FROM orders WHERE status = 'active' AND current_period_end IS NOT NULL AND current_period_end > ? AND current_period_end <= ?",
                (iso(now_dt), iso(now_dt + timedelta(days=7)))),
            "open_tickets": count("SELECT COUNT(*) AS c FROM support_tickets WHERE status <> 'closed'"),
        }
    alerts = []
    if snapshot["stuck_tasks"]:
        alerts.append(f"{snapshot['stuck_tasks']} tarefa(s) travada(s) há mais de 2h")
    if snapshot["failed_tasks_24h"] >= 5:
        alerts.append(f"{snapshot['failed_tasks_24h']} tarefas falharam nas últimas 24h")
    if snapshot["orders_pending_approval_old"]:
        alerts.append(f"{snapshot['orders_pending_approval_old']} pedido(s) aguardando aprovação há mais de 24h")
    if snapshot["farm_nodes_offline"]:
        alerts.append(f"{snapshot['farm_nodes_offline']} nó(s) da farm sem sinal há mais de 15 min")
    snapshot["alerts"] = alerts
    snapshot["status"] = "attention" if alerts else "ok"
    return snapshot

def _alert_already_sent(key: str, hours: int = 6) -> bool:
    init_db()
    with db() as conn:
        row = conn.execute(
            "SELECT id FROM audit_log WHERE action = 'maintenance.alert_sent' AND details_json LIKE ? AND created_at >= ? LIMIT 1",
            (f'%"{key}"%', iso(now() - timedelta(hours=hours))),
        ).fetchone()
    return bool(row)

def send_alerts(snapshot: dict) -> dict:
    """Alerta gratuito: webhook genérico opcional e/ou e-mail SMTP já
    configurado. Sem nenhum dos dois, o alerta fica no audit_log e no
    endpoint /admin/monitoring (consulta manual/rotina do Broxo)."""
    alerts = snapshot.get("alerts") or []
    if not alerts:
        return {"sent": False, "reason": "sem_alertas"}
    key = hashlib.sha256("|".join(alerts).encode()).hexdigest()[:16]
    if _alert_already_sent(key):
        return {"sent": False, "reason": "deduplicado_6h"}
    text = "DroidMalha — atenção:\n- " + "\n- ".join(alerts) + f"\nVerificado em {snapshot['checked_at']}."
    delivered = []
    webhook = _env("DROIDPULSE_ALERT_WEBHOOK_URL", "ALERT_WEBHOOK_URL")
    if webhook.startswith("https://"):
        try:
            req = urllib.request.Request(webhook, data=json.dumps({"text": text}).encode(),
                                         headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=10) as resp:  # noqa: S310 - URL do dono
                if resp.status < 300:
                    delivered.append("webhook")
        except Exception:
            pass
    admin_email = _env("DROIDPULSE_ALERT_EMAIL") or ADMIN_EMAIL
    if admin_email:
        try:
            if _send_email(admin_email, "DroidMalha: alerta de monitoramento", text):
                delivered.append("email")
        except Exception:
            pass
    init_db()
    with db() as conn:
        audit(conn, "system", "maintenance", "maintenance.alert_sent", "system", None,
              {"alert_key": key, "delivered": delivered, "alerts": len(alerts)})
    return {"sent": bool(delivered), "delivered": delivered, "alerts": alerts}

def send_due_notices() -> dict:
    """Aviso de vencimento 7/3/1 dias por e-mail (SMTP opcional); sem SMTP,
    o aviso continua no portal e na lista do /admin/monitoring."""
    init_db()
    sent = 0
    checked = 0
    with db() as conn:
        rows = conn.execute(
            "SELECT o.*, c.email AS customer_email FROM orders o JOIN customers c ON c.id = o.customer_id "
            "WHERE o.status = 'active' AND o.cancel_at_period_end = 0 AND o.current_period_end IS NOT NULL"
        ).fetchall()
    for row in rows:
        notice = renewal_notice(row, "active")
        if not notice or notice["level"] not in {"notice", "warning"}:
            continue
        days = notice["days_remaining"]
        if days not in {7, 3, 1, 0}:
            continue
        checked += 1
        key = f"due-{row['id']}-{days}"
        if _alert_already_sent(key, hours=24 * 20):
            continue
        delivered = False
        try:
            delivered = _send_email(
                row["customer_email"], "Sua assinatura DroidMalha está vencendo",
                f"{notice['message']}\n\nRenove pelo portal ou fale com o suporte: WhatsApp (11) 95029-9838 / ivcinformatica2026@gmail.com.\nDroidMalha, um produto da IVC Informática.")
        except Exception:
            delivered = False
        with db() as conn:
            audit(conn, "system", "maintenance", "maintenance.alert_sent", "order", int(row["id"]),
                  {"alert_key": key, "delivered": ["email"] if delivered else [], "days_remaining": days})
        sent += 1 if delivered else 0
    return {"checked": checked, "emails_sent": sent}

def rotate_encryption() -> dict:
    """Recifra campos com a 1ª chave de DROIDPULSE_SECRET_KEYS. Não troca
    chave sozinho: o dono adiciona a nova chave na frente, roda isto,
    confere e só depois remove a antiga."""
    fernet = _fernet()
    if not fernet:
        raise HTTPException(status_code=503, detail="Criptografia não configurada")
    fields = [
        ("customers", ["name", "phone", "totp_secret_encrypted", "totp_pending_encrypted"]),
        ("orders", ["payment_proof_text", "admin_note"]),
        ("support_tickets", ["subject"]),
        ("support_messages", ["body"]),
        ("admin_security", ["totp_secret_encrypted", "totp_pending_encrypted"]),
    ]
    counts: dict[str, int] = {}
    init_db()
    with db() as conn:
        for table, columns in fields:
            rows = conn.execute(f"SELECT id, {', '.join(columns)} FROM {table}").fetchall()
            changed = 0
            for row in rows:
                updates = {}
                for column in columns:
                    value = row.get(column)
                    if value and isinstance(value, str) and value.startswith("enc:v1:"):
                        plain = decrypt_text(value)
                        if plain is not None:
                            updates[column] = "enc:v1:" + fernet.encrypt(plain.encode()).decode()
                if updates:
                    assignments = ", ".join(f"{c} = ?" for c in updates)
                    conn.execute(f"UPDATE {table} SET {assignments} WHERE id = ?", (*updates.values(), row["id"]))
                    changed += 1
            counts[table] = changed
        proxy_rows = conn.execute("SELECT id, proxy_password_encrypted FROM devices WHERE proxy_password_encrypted IS NOT NULL").fetchall()
        changed = 0
        for row in proxy_rows:
            try:
                plain = fernet.decrypt(row["proxy_password_encrypted"].encode()).decode()
            except Exception:
                continue
            conn.execute("UPDATE devices SET proxy_password_encrypted = ? WHERE id = ?",
                         (fernet.encrypt(plain.encode()).decode(), row["id"]))
            changed += 1
        counts["devices_proxy"] = changed
        audit(conn, "admin", "admin", "maintenance.encryption_rotated", "system", None, counts)
    return {"status": "ok", "keys_configured": len(_secret_keys()), "reciphered_rows": counts}

@app.get("/admin/monitoring", dependencies=[Depends(require_admin)])
def admin_monitoring() -> dict:
    return monitoring_snapshot()

@app.post("/admin/maintenance/retention", dependencies=[Depends(require_admin)])
def admin_run_retention(request: Request) -> dict:
    enforce_rate_limit(request, "admin-maintenance", 10, 3600, "admin")
    return run_retention()

@app.post("/admin/maintenance/check", dependencies=[Depends(require_admin)])
def admin_maintenance_check(request: Request) -> dict:
    enforce_rate_limit(request, "admin-maintenance", 10, 3600, "admin")
    snapshot = monitoring_snapshot()
    return {"monitoring": snapshot, "alert": send_alerts(snapshot), "due_notices": send_due_notices()}

@app.post("/admin/maintenance/rotate-encryption", dependencies=[Depends(require_admin)])
def admin_rotate_encryption(request: Request) -> dict:
    enforce_rate_limit(request, "admin-maintenance", 5, 3600, "admin")
    return rotate_encryption()

def maintenance_loop() -> None:
    """Retenção diária + monitoramento/vencimento de hora em hora, dentro
    do processo gratuito já existente."""
    last_retention = 0.0
    while True:
        try:
            if time.time() - last_retention >= 86400:
                run_retention()
                last_retention = time.time()
            snapshot = monitoring_snapshot()
            send_alerts(snapshot)
            send_due_notices()
        except Exception:
            pass  # manutenção nunca derruba a API
        time.sleep(float(os.getenv("DROIDPULSE_MAINTENANCE_SECONDS", "3600")))

def worker_loop() -> None:
    interval = float(os.getenv("DROIDPULSE_WORKER_POLL_SECONDS", "2"))
    while True:
        try:
            if not process_next_task():
                time.sleep(interval)
        except Exception:
            # O worker não deve derrubar a API; a tarefa/erro fica no banco/log do processo.
            time.sleep(interval)
