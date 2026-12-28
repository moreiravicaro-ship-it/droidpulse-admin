import base64
import hashlib
import hmac
import json
import os
import secrets
import time
import sqlite3
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, EmailStr, Field

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = Path(os.getenv("DROIDPULSE_DB_PATH", BASE_DIR / "droidpulse.db"))
ADMIN_TOKEN = os.getenv("DROIDPULSE_ADMIN_TOKEN", "").strip()
if not ADMIN_TOKEN:
    raise RuntimeError("Defina DROIDPULSE_ADMIN_TOKEN antes de iniciar a API")
ADMIN_EMAIL = os.getenv("DROIDPULSE_ADMIN_EMAIL", "").strip().lower()
ADMIN_PASSWORD = os.getenv("DROIDPULSE_ADMIN_PASSWORD", "")
CORS_ORIGINS = [origin.strip() for origin in os.getenv("DROIDPULSE_CORS_ORIGINS", "http://localhost:3000").split(",") if origin.strip()]

@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(title="DroidPulse API", version="8.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def now() -> datetime:
    return datetime.now(timezone.utc)


def iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


@contextmanager
def db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with db() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS licenses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                client_email TEXT NOT NULL,
                license_key TEXT NOT NULL UNIQUE,
                max_devices INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'active',
                city_target TEXT NOT NULL,
                base_lat REAL NOT NULL,
                base_lon REAL NOT NULL,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS devices (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                license_id INTEGER NOT NULL REFERENCES licenses(id) ON DELETE CASCADE,
                instance_uid TEXT NOT NULL UNIQUE,
                adb_port INTEGER NOT NULL,
                city_target TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'stopped',
                current_lat REAL,
                current_lon REAL,
                current_proxy_ip TEXT,
                current_proxy_city TEXT,
                total_shift_hours REAL NOT NULL DEFAULT 0,
                total_data_mb REAL NOT NULL DEFAULT 0,
                total_gps_updates INTEGER NOT NULL DEFAULT 0,
                last_heartbeat TEXT,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS shifts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                device_id INTEGER NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
                duration_hours REAL NOT NULL,
                status TEXT NOT NULL DEFAULT 'active',
                started_at TEXT,
                ended_at TEXT,
                gps_updates_count INTEGER NOT NULL DEFAULT 0,
                proxy_rotations_count INTEGER NOT NULL DEFAULT 0,
                data_mb_used REAL NOT NULL DEFAULT 0,
                stop_reason TEXT,
                created_at TEXT NOT NULL
            );
            """
        )




def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def make_session_token(email: str) -> str:
    header = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    payload = _b64(json.dumps({"sub": email, "exp": int(time.time()) + 60 * 60 * 12}, separators=(",", ":")).encode())
    signature = _b64(hmac.new(ADMIN_TOKEN.encode(), f"{header}.{payload}".encode(), hashlib.sha256).digest())
    return f"{header}.{payload}.{signature}"


def valid_session_token(token: str) -> bool:
    try:
        header, payload, signature = token.split(".")
        expected = _b64(hmac.new(ADMIN_TOKEN.encode(), f"{header}.{payload}".encode(), hashlib.sha256).digest())
        if not secrets.compare_digest(signature, expected):
            return False
        data = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        return data.get("sub") == ADMIN_EMAIL and int(data.get("exp", 0)) > int(time.time())
    except Exception:
        return False


def require_admin(x_admin_token: str | None = Header(default=None)) -> None:
    if not x_admin_token or not (secrets.compare_digest(x_admin_token, ADMIN_TOKEN) or valid_session_token(x_admin_token)):
        raise HTTPException(status_code=401, detail="Sessão inválida ou expirada")


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=500)


@app.post("/auth/login")
def login(payload: LoginRequest) -> dict:
    if not ADMIN_EMAIL or not ADMIN_PASSWORD:
        raise HTTPException(status_code=503, detail="Login por e-mail e senha ainda não configurado")
    email_ok = secrets.compare_digest(payload.email.strip().lower(), ADMIN_EMAIL)
    password_ok = secrets.compare_digest(payload.password, ADMIN_PASSWORD)
    if not (email_ok and password_ok):
        raise HTTPException(status_code=401, detail="E-mail ou senha inválidos")
    return {"access_token": make_session_token(ADMIN_EMAIL), "token_type": "bearer", "expires_in": 60 * 60 * 12}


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


def license_dict(row: sqlite3.Row, active_devices_count: int = 0) -> dict:
    expires = datetime.fromisoformat(row["expires_at"])
    days_remaining = max(0, (expires - now()).days)
    status = row["status"] if expires > now() else "expired"
    return {
        "id": row["id"],
        "client_email": row["client_email"],
        "license_key": row["license_key"],
        "max_devices": row["max_devices"],
        "status": status,
        "expires_at": row["expires_at"],
        "days_remaining": days_remaining,
        "active_devices_count": active_devices_count,
        "city_target": row["city_target"],
        "created_at": row["created_at"],
    }


def device_dict(row: sqlite3.Row) -> dict:
    return dict(row)


def shift_dict(row: sqlite3.Row) -> dict:
    return dict(row)


def paginate(items: list[dict], page: int, page_size: int) -> dict:
    start = (page - 1) * page_size
    return {"items": items[start : start + page_size], "total": len(items), "page": page, "page_size": page_size}


@app.get("/health")
def health() -> dict:
    init_db()
    return {"status": "ok", "service": "droidpulse-api", "version": "8.0.0"}


@app.get("/admin/stats", dependencies=[Depends(require_admin)])
def stats() -> dict:
    init_db()
    with db() as conn:
        licenses = conn.execute("SELECT * FROM licenses").fetchall()
        devices = conn.execute("SELECT * FROM devices").fetchall()
        shifts = conn.execute("SELECT * FROM shifts").fetchall()
    current = now()
    active_licenses = [row for row in licenses if datetime.fromisoformat(row["expires_at"]) > current and row["status"] == "active"]
    price_by_devices = {2: 129, 5: 299, 15: 799}
    revenue = sum(price_by_devices.get(row["max_devices"], row["max_devices"] * 35) for row in active_licenses)
    today = current.date().isoformat()
    return {
        "total_licenses": len(licenses),
        "active_licenses": len(active_licenses),
        "expired_licenses": len(licenses) - len(active_licenses),
        "total_devices": len(devices),
        "running_devices": sum(1 for row in devices if row["status"] == "running"),
        "total_shifts_today": sum(1 for row in shifts if (row["started_at"] or row["created_at"]).startswith(today)),
        "active_shifts": sum(1 for row in shifts if row["status"] == "active"),
        "revenue_estimate_monthly": revenue,
        "proxy_usage_gb": round(sum(row["total_data_mb"] for row in devices) / 1024, 2),
    }


@app.get("/admin/licenses", dependencies=[Depends(require_admin)])
def list_licenses(page: int = Query(1, ge=1), page_size: int = Query(100, ge=1, le=500)) -> dict:
    init_db()
    with db() as conn:
        rows = conn.execute(
            """
            SELECT l.*, COUNT(d.id) AS active_devices_count
            FROM licenses l
            LEFT JOIN devices d ON d.license_id = l.id AND d.status = 'running'
            GROUP BY l.id
            ORDER BY l.id DESC
            """
        ).fetchall()
    return paginate([license_dict(row, row["active_devices_count"]) for row in rows], page, page_size)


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
            (payload.client_email, license_key, payload.max_devices, payload.city_target, payload.base_lat, payload.base_lon, iso(created), iso(expires)),
        )
        license_id = cursor.lastrowid
        for index in range(payload.max_devices):
            conn.execute(
                """
                INSERT INTO devices (license_id, instance_uid, adb_port, city_target, current_lat, current_lon, current_proxy_city, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (license_id, f"dp-{license_id}-{index + 1}-{secrets.token_hex(3)}", 5555 + index, payload.city_target, payload.base_lat, payload.base_lon, payload.city_target, iso(created)),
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
    return paginate([device_dict(row) for row in rows], page, page_size)


@app.post("/admin/devices/{device_id}/rotate-proxy", dependencies=[Depends(require_admin)])
def rotate_proxy(device_id: int) -> dict:
    init_db()
    with db() as conn:
        row = conn.execute("SELECT * FROM devices WHERE id = ?", (device_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Dispositivo não encontrado")
        proxy_ip = f"10.{secrets.randbelow(256)}.{secrets.randbelow(256)}.{secrets.randbelow(254) + 1}"
        conn.execute("UPDATE devices SET current_proxy_ip = ?, last_heartbeat = ? WHERE id = ?", (proxy_ip, iso(now()), device_id))
        conn.execute(
            "UPDATE shifts SET proxy_rotations_count = proxy_rotations_count + 1 WHERE device_id = ? AND status = 'active'",
            (device_id,),
        )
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
    return paginate([shift_dict(row) for row in rows], page, page_size)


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
            conn.execute("UPDATE devices SET status = 'running', last_heartbeat = ? WHERE id = ?", (iso(started), device["id"]))
            created.append(cursor.lastrowid)
    return {"started_shift_ids": created, "devices_started": len(created), "hours": payload.hours}


@app.post("/devices/stop-shift", dependencies=[Depends(require_admin)])
def stop_shift(payload: StopShift) -> dict:
    init_db()
    ended = now()
    with db() as conn:
        active = conn.execute("SELECT * FROM shifts WHERE status = 'active'").fetchall()
        for shift in active:
            started = datetime.fromisoformat(shift["started_at"]) if shift["started_at"] else ended
            elapsed_hours = max(0, (ended - started).total_seconds() / 3600)
            conn.execute(
                "UPDATE shifts SET status = 'completed', ended_at = ?, stop_reason = ? WHERE id = ?",
                (iso(ended), payload.reason, shift["id"]),
            )
            conn.execute(
                "UPDATE devices SET status = 'stopped', total_shift_hours = total_shift_hours + ?, last_heartbeat = ? WHERE id = ?",
                (elapsed_hours, iso(ended), shift["device_id"]),
            )
    return {"stopped_shifts": len(active), "reason": payload.reason}
