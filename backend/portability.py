"""Contrato portátil de configuração do DroidPulse.

Este módulo não conhece Render, Oracle, Google Cloud ou VPS. Provedores só
fornecem variáveis de ambiente, rede/HTTPS e um PostgreSQL compatível.
Nenhuma função daqui devolve valores secretos.
"""

from __future__ import annotations

import base64
import os
import re
from dataclasses import dataclass
from typing import Mapping
from urllib.parse import urlparse

SCHEMA_VERSION = 1
APP_VERSION = "8.3.0-portable"


@dataclass(frozen=True)
class EnvSpec:
    name: str
    required_production: bool
    secret: bool
    purpose: str


ENV_INVENTORY: tuple[EnvSpec, ...] = (
    EnvSpec("DROIDPULSE_ENV", True, False, "production, staging, development ou test"),
    EnvSpec("DROIDPULSE_STRICT_CONFIG", False, False, "1 bloqueia subida com erro de configuração"),
    EnvSpec("DATABASE_URL", True, True, "PostgreSQL persistente; Neon ou banco do provedor"),
    EnvSpec("DROIDPULSE_DATABASE_URL", False, True, "alias legado de DATABASE_URL"),
    EnvSpec("DROIDPULSE_ALLOW_SQLITE_PRODUCTION", False, False, "exceção temporária e consciente"),
    EnvSpec("DROIDPULSE_DB_PATH", False, False, "SQLite local/teste ou exceção temporária"),
    EnvSpec("DROIDPULSE_ADMIN_EMAIL", True, False, "login administrativo"),
    EnvSpec("DROIDPULSE_ADMIN_PASSWORD", True, True, "senha administrativa"),
    EnvSpec("DROIDPULSE_ADMIN_TOKEN", True, True, "segredo interno; não é login público"),
    EnvSpec("DROIDPULSE_SESSION_SIGNING_KEY", True, True, "assinatura das sessões; manter na migração"),
    EnvSpec("DROIDPULSE_SECRET_KEY", True, True, "Fernet dos campos cifrados; manter na migração"),
    EnvSpec("DROIDPULSE_REQUIRE_FIELD_ENCRYPTION", True, False, "deve ser 1 em produção"),
    EnvSpec("DROIDPULSE_CORS_ORIGINS", True, False, "origens exatas de app/admin, separadas por vírgula"),
    EnvSpec("DROIDPULSE_PUBLIC_SITE_URL", True, False, "vitrine pública, ex.: https://droidpulse.com.br"),
    EnvSpec("DROIDPULSE_PUBLIC_APP_URL", True, False, "portal do cliente"),
    EnvSpec("DROIDPULSE_PUBLIC_ADMIN_URL", True, False, "painel administrativo"),
    EnvSpec("DROIDPULSE_PUBLIC_API_URL", True, False, "API pública usada por farm nodes e links"),
    EnvSpec("DROIDPULSE_TRUST_PROXY", False, False, "1 somente atrás de proxy confiável"),
    EnvSpec("DROIDPULSE_PROVIDER", False, False, "simulated, local, vmos ou redroid"),
    EnvSpec("DROIDPULSE_INLINE_WORKER", False, False, "0 quando houver worker separado"),
    EnvSpec("DROIDPULSE_WORKER_POLL_SECONDS", False, False, "intervalo do worker"),
    EnvSpec("DROIDPULSE_ADMIN_SESSION_SECONDS", False, False, "duração da sessão admin"),
    EnvSpec("DROIDPULSE_CUSTOMER_SESSION_SECONDS", False, False, "duração da sessão do cliente"),
    EnvSpec("DROIDPULSE_MAX_BODY_BYTES", False, False, "limite de payload HTTP"),
    EnvSpec("DROIDPULSE_TERMS_VERSION", False, False, "versão aceita no cadastro"),
    EnvSpec("DROIDPULSE_APK_HOST_ALLOWLIST", False, False, "hosts HTTPS permitidos para APK"),
    EnvSpec("DROIDPULSE_ALLOW_INTERNAL_ADMIN_TOKEN", False, False, "deve ficar 0/ausente em produção"),
    EnvSpec("DROIDPULSE_ENABLE_DOCS", False, False, "deve ficar 0/ausente em produção"),
    EnvSpec("DROIDPULSE_FARM_NODE_TOKEN_TTL_DAYS", False, False, "validade do token do farm node"),
    EnvSpec("DROIDPULSE_FARM_PAIRING_TTL_MINUTES", False, False, "validade do código de pareamento"),
    EnvSpec("DROIDPULSE_FARM_TASK_LEASE_SECONDS", False, False, "lease de tarefa local"),
    EnvSpec("PIX_KEY", False, True, "Pix manual, exibido só ao cliente dono do pedido"),
    EnvSpec("PIX_RECIPIENT_NAME", False, False, "recebedor Pix manual"),
    EnvSpec("PIX_CITY", False, False, "cidade Pix manual"),
    EnvSpec("PIX_INSTRUCTIONS", False, False, "instruções Pix manual"),
    EnvSpec("SUPPORT_EMAIL", False, False, "suporte público"),
    EnvSpec("SUPPORT_WHATSAPP", False, False, "suporte público"),
    EnvSpec("SUPPORT_URL", False, False, "suporte público HTTPS"),
    EnvSpec("VMOS_BASE_URL", False, False, "API VMOS, se usada"),
    EnvSpec("VMOS_ACCESS_KEY", False, True, "credencial VMOS, se usada"),
    EnvSpec("VMOS_SECRET_KEY", False, True, "credencial VMOS, se usada"),
    EnvSpec("REDROID_ADB_HOST", False, False, "host ADB privado, se usado"),
    EnvSpec("BACKUP_ENCRYPTION_PASSPHRASE", False, True, "frase dos backups; guardar fora do servidor"),
    EnvSpec("NEXT_PUBLIC_API_URL", False, False, "build legado; preferir /api-proxy em runtime"),
    EnvSpec("NEXT_PUBLIC_WS_URL", False, False, "WebSocket público, se usado"),
    EnvSpec("DROIDPULSE_API_UPSTREAM_URL", False, False, "upstream interno do proxy do frontend"),
)

_BOOL = {"0", "1", "true", "false", "yes", "no"}
_PLACEHOLDERS = ("troque", "placeholder", "example.com", "admin@example", "seudominio")
_INT_RANGES = {
    "DROIDPULSE_ADMIN_SESSION_SECONDS": (300, 86400),
    "DROIDPULSE_CUSTOMER_SESSION_SECONDS": (300, 604800),
    "DROIDPULSE_MAX_BODY_BYTES": (1024, 1048576),
    "DROIDPULSE_FARM_NODE_TOKEN_TTL_DAYS": (1, 365),
    "DROIDPULSE_FARM_PAIRING_TTL_MINUTES": (1, 60),
    "DROIDPULSE_FARM_TASK_LEASE_SECONDS": (30, 3600),
}
_PUBLIC_URLS = (
    "DROIDPULSE_PUBLIC_SITE_URL",
    "DROIDPULSE_PUBLIC_APP_URL",
    "DROIDPULSE_PUBLIC_ADMIN_URL",
    "DROIDPULSE_PUBLIC_API_URL",
)


def _value(env: Mapping[str, str], name: str) -> str:
    return str(env.get(name, "") or "").strip()


def _truthy(value: str) -> bool:
    return value.strip().lower() in {"1", "true", "yes"}


def _valid_url(value: str, schemes: set[str]) -> bool:
    try:
        parsed = urlparse(value)
        _ = parsed.port
    except ValueError:
        return False
    return (
        parsed.scheme in schemes
        and bool(parsed.hostname)
        and not parsed.username
        and not parsed.password
        and not parsed.query
        and not parsed.fragment
    )


def validate_environment(env: Mapping[str, str] | None = None) -> dict:
    """Valida sintaxe sempre e semântica de produção sem expor valores."""
    values = os.environ if env is None else env
    errors: list[str] = []
    warnings: list[str] = []
    environment = (_value(values, "DROIDPULSE_ENV") or "production").lower()
    production = environment == "production"
    if environment not in {"production", "staging", "development", "test"}:
        errors.append("DROIDPULSE_ENV deve ser production, staging, development ou test")

    for name in (
        "DROIDPULSE_STRICT_CONFIG",
        "DROIDPULSE_ALLOW_SQLITE_PRODUCTION",
        "DROIDPULSE_REQUIRE_FIELD_ENCRYPTION",
        "DROIDPULSE_TRUST_PROXY",
        "DROIDPULSE_INLINE_WORKER",
        "DROIDPULSE_ALLOW_INTERNAL_ADMIN_TOKEN",
        "DROIDPULSE_ENABLE_DOCS",
    ):
        value = _value(values, name)
        if value and value.lower() not in _BOOL:
            errors.append(f"{name} deve ser booleano (0/1)")

    for name, (minimum, maximum) in _INT_RANGES.items():
        value = _value(values, name)
        if not value:
            continue
        try:
            number = int(value)
        except ValueError:
            errors.append(f"{name} deve ser inteiro")
            continue
        if not minimum <= number <= maximum:
            errors.append(f"{name} fora do intervalo permitido ({minimum}..{maximum})")

    poll = _value(values, "DROIDPULSE_WORKER_POLL_SECONDS")
    if poll:
        try:
            if not 0.2 <= float(poll) <= 60:
                errors.append("DROIDPULSE_WORKER_POLL_SECONDS fora do intervalo permitido (0.2..60)")
        except ValueError:
            errors.append("DROIDPULSE_WORKER_POLL_SECONDS deve ser número")

    provider = (_value(values, "DROIDPULSE_PROVIDER") or "simulated").lower()
    if provider not in {"simulated", "local", "vmos", "redroid"}:
        errors.append("DROIDPULSE_PROVIDER inválido")
    if provider == "vmos" and not (_value(values, "VMOS_ACCESS_KEY") and _value(values, "VMOS_SECRET_KEY")):
        errors.append("VMOS exige VMOS_ACCESS_KEY e VMOS_SECRET_KEY")
    if provider == "redroid" and not _value(values, "REDROID_ADB_HOST"):
        warnings.append("provider redroid sem REDROID_ADB_HOST; tarefas reais podem falhar")

    database_url = _value(values, "DATABASE_URL") or _value(values, "DROIDPULSE_DATABASE_URL")
    if database_url and not database_url.startswith(("postgres://", "postgresql://")):
        errors.append("DATABASE_URL deve ser PostgreSQL (postgres:// ou postgresql://)")
    if database_url and production and "sslmode=" not in database_url and "@postgres:" not in database_url and "@localhost" not in database_url and "@127.0.0.1" not in database_url:
        warnings.append("DATABASE_URL externo sem sslmode explícito; confirme TLS com o provedor")

    cors = [item.strip().rstrip("/") for item in _value(values, "DROIDPULSE_CORS_ORIGINS").split(",") if item.strip()]
    for origin in cors:
        if origin == "*" or not _valid_url(origin, {"https", "http"}) or urlparse(origin).path not in {"", "/"}:
            errors.append("DROIDPULSE_CORS_ORIGINS contém origem inválida")
            break
        if production and not origin.startswith("https://"):
            errors.append("DROIDPULSE_CORS_ORIGINS deve usar HTTPS em produção")
            break

    public_urls: dict[str, str] = {}
    for name in _PUBLIC_URLS:
        value = _value(values, name).rstrip("/")
        if not value:
            continue
        public_urls[name] = value
        if not _valid_url(value, {"https", "http"}):
            errors.append(f"{name} deve ser URL http(s) sem credenciais/query/fragmento")
        elif production and not value.startswith("https://"):
            errors.append(f"{name} deve usar HTTPS em produção")

    for name, cors_name in (
        ("DROIDPULSE_PUBLIC_APP_URL", "portal"),
        ("DROIDPULSE_PUBLIC_ADMIN_URL", "admin"),
    ):
        public_url = public_urls.get(name)
        if public_url and cors:
            parsed = urlparse(public_url)
            origin = f"{parsed.scheme}://{parsed.netloc}"
            if origin not in cors:
                warnings.append(f"DROIDPULSE_CORS_ORIGINS não contém a URL pública do {cors_name}")

    secret_key = _value(values, "DROIDPULSE_SECRET_KEY")
    if secret_key:
        try:
            decoded = base64.urlsafe_b64decode(secret_key.encode() + b"=" * (-len(secret_key) % 4))
            if len(decoded) != 32:
                raise ValueError
        except Exception:
            errors.append("DROIDPULSE_SECRET_KEY deve ser uma chave Fernet válida")

    if production:
        for spec in ENV_INVENTORY:
            if not spec.required_production:
                continue
            if spec.name == "DATABASE_URL" and _truthy(_value(values, "DROIDPULSE_ALLOW_SQLITE_PRODUCTION")):
                continue
            if not _value(values, spec.name):
                errors.append(f"{spec.name} é obrigatória em produção")
        if not database_url and not _truthy(_value(values, "DROIDPULSE_ALLOW_SQLITE_PRODUCTION")):
            errors.append("produção exige DATABASE_URL PostgreSQL ou exceção explícita de SQLite")
        if _truthy(_value(values, "DROIDPULSE_ALLOW_SQLITE_PRODUCTION")):
            warnings.append("SQLite em produção é temporário; não usar com clientes pagantes")
        if not _truthy(_value(values, "DROIDPULSE_REQUIRE_FIELD_ENCRYPTION")):
            errors.append("DROIDPULSE_REQUIRE_FIELD_ENCRYPTION deve ser 1 em produção")
        if _truthy(_value(values, "DROIDPULSE_ALLOW_INTERNAL_ADMIN_TOKEN")):
            errors.append("DROIDPULSE_ALLOW_INTERNAL_ADMIN_TOKEN deve ficar desligado em produção")
        if _truthy(_value(values, "DROIDPULSE_ENABLE_DOCS")):
            warnings.append("documentação da API habilitada em produção")
        admin_email = _value(values, "DROIDPULSE_ADMIN_EMAIL").lower()
        if admin_email and not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", admin_email):
            errors.append("DROIDPULSE_ADMIN_EMAIL inválido")
        signing = _value(values, "DROIDPULSE_SESSION_SIGNING_KEY")
        internal = _value(values, "DROIDPULSE_ADMIN_TOKEN")
        if signing and len(signing) < 32:
            errors.append("DROIDPULSE_SESSION_SIGNING_KEY deve ter 32+ caracteres")
        if signing and internal and signing == internal:
            errors.append("chave de sessão e token interno devem ser diferentes")
        for spec in ENV_INVENTORY:
            value = _value(values, spec.name).lower()
            if value and any(marker in value for marker in _PLACEHOLDERS):
                errors.append(f"{spec.name} ainda contém placeholder")
        if provider == "simulated":
            warnings.append("provider simulated: nenhum Android real será acionado")

    return {
        "environment": environment,
        "strict": _truthy(_value(values, "DROIDPULSE_STRICT_CONFIG")),
        "valid": not errors,
        "errors": sorted(set(errors)),
        "warnings": sorted(set(warnings)),
        "public_urls": public_urls,
        "database": "postgresql" if database_url else "sqlite",
        "provider": provider,
    }


def inventory_report(env: Mapping[str, str] | None = None) -> list[dict]:
    """Inventário para migração: presença e finalidade, nunca o valor."""
    values = os.environ if env is None else env
    return [
        {
            "name": spec.name,
            "present": bool(_value(values, spec.name)),
            "required_production": spec.required_production,
            "secret": spec.secret,
            "purpose": spec.purpose,
        }
        for spec in ENV_INVENTORY
    ]
