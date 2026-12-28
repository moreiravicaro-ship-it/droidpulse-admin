#!/usr/bin/env python3
"""Export/import portátil dos dados DroidPulse entre SQLite e PostgreSQL.

O bundle JSON contém dados de clientes: trate como backup sensível, cifre
antes de enviar para Drive/nuvem e nunca commite. URLs de banco vêm somente
de variáveis de ambiente, nunca da linha de comando (evita vazamento em ps).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from portability import SCHEMA_VERSION  # noqa: E402

# Ordem compatível com chaves estrangeiras. schema_migrations vai por último
# para o destino registrar a versão somente após os dados entrarem.
TABLES = [
    "customers",
    "licenses",
    "devices",
    "shifts",
    "orders",
    "tasks",
    "audit_log",
    "support_tickets",
    "support_messages",
    "revoked_sessions",
    "admin_security",
    "farm_nodes",
    "farm_pairing_codes",
    "schema_migrations",
]
# orders referencia licenses e licenses referencia orders; a importação usa
# FK diferida/desligada dentro da transação e valida ao final quando possível.


def canonical(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def digest(value: Any) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()


def connect(kind: str, *, readonly: bool = False):
    if kind == "sqlite":
        path = os.getenv("SOURCE_SQLITE_PATH" if readonly else "TARGET_SQLITE_PATH", "").strip()
        if not path:
            raise SystemExit("Defina SOURCE_SQLITE_PATH ou TARGET_SQLITE_PATH")
        if readonly:
            return sqlite3.connect(f"file:{Path(path).resolve()}?mode=ro", uri=True)
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        return sqlite3.connect(path)
    if kind == "postgres":
        url = os.getenv("SOURCE_DATABASE_URL" if readonly else "TARGET_DATABASE_URL", "").strip()
        if not url.startswith(("postgres://", "postgresql://")):
            raise SystemExit("Defina SOURCE_DATABASE_URL/TARGET_DATABASE_URL PostgreSQL")
        try:
            import psycopg
            from psycopg.rows import dict_row
        except ImportError as exc:
            raise SystemExit("Instale psycopg[binary] para PostgreSQL") from exc
        return psycopg.connect(url, row_factory=dict_row)
    raise SystemExit(f"tipo inválido: {kind}")


def table_names(conn, kind: str) -> set[str]:
    cur = conn.cursor()
    if kind == "sqlite":
        cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
        return {row[0] for row in cur.fetchall()}
    cur.execute("SELECT tablename FROM pg_tables WHERE schemaname='public'")
    return {row["tablename"] for row in cur.fetchall()}


def columns(conn, kind: str, table: str) -> list[str]:
    cur = conn.cursor()
    if kind == "sqlite":
        cur.execute(f'PRAGMA table_info("{table}")')
        return [row[1] for row in cur.fetchall()]
    cur.execute(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema='public' AND table_name=%s ORDER BY ordinal_position",
        (table,),
    )
    return [row["column_name"] for row in cur.fetchall()]


def export_bundle(kind: str) -> dict:
    conn = connect(kind, readonly=True)
    try:
        existing = table_names(conn, kind)
        tables: dict[str, dict] = {}
        for table in TABLES:
            if table not in existing:
                continue
            cols = columns(conn, kind, table)
            cur = conn.cursor()
            order = "id" if "id" in cols else cols[0]
            cur.execute(f'SELECT * FROM "{table}" ORDER BY "{order}"')
            raw_rows = cur.fetchall()
            rows = []
            for raw in raw_rows:
                row = dict(raw) if kind == "postgres" else {cols[i]: raw[i] for i in range(len(cols))}
                rows.append({key: row.get(key) for key in cols})
            tables[table] = {"columns": cols, "rows": rows, "count": len(rows), "sha256": digest(rows)}
        bundle = {
            "format": "droidpulse-data-bundle",
            "format_version": 1,
            "schema_version": SCHEMA_VERSION,
            "source_kind": kind,
            "exported_at": datetime.now(timezone.utc).isoformat(),
            "tables": tables,
        }
        bundle["bundle_sha256"] = digest({k: v for k, v in bundle.items() if k != "exported_at"})
        return bundle
    finally:
        conn.close()


def verify_bundle(bundle: dict) -> None:
    if bundle.get("format") != "droidpulse-data-bundle" or bundle.get("format_version") != 1:
        raise SystemExit("bundle inválido")
    expected = digest({k: v for k, v in bundle.items() if k not in {"exported_at", "bundle_sha256"}})
    if bundle.get("bundle_sha256") != expected:
        raise SystemExit("checksum do bundle não confere")
    for table, payload in bundle.get("tables", {}).items():
        if table not in TABLES:
            raise SystemExit(f"tabela inesperada no bundle: {table}")
        if payload.get("count") != len(payload.get("rows", [])):
            raise SystemExit(f"contagem inválida em {table}")
        if payload.get("sha256") != digest(payload.get("rows", [])):
            raise SystemExit(f"checksum inválido em {table}")


def ensure_schema(kind: str) -> None:
    """Cria schema no destino usando o mesmo init_db da aplicação."""
    if kind == "postgres":
        os.environ["DATABASE_URL"] = os.environ["TARGET_DATABASE_URL"]
    else:
        os.environ.pop("DATABASE_URL", None)
        os.environ.pop("DROIDPULSE_DATABASE_URL", None)
        os.environ["DROIDPULSE_DB_PATH"] = os.environ["TARGET_SQLITE_PATH"]
    env = dict(os.environ)
    env.setdefault("DROIDPULSE_ADMIN_TOKEN", "migration-only-token-not-used")
    env.setdefault("DROIDPULSE_ENV", "test")
    # Subprocesso evita reutilizar DB_PATH/DATABASE_URL de um app já importado
    # no processo chamador (importante em testes e cutover).
    subprocess.run(
        [sys.executable, "-c", "import app; app.init_db()"],
        cwd=ROOT / "backend", env=env, check=True,
    )


def import_bundle(kind: str, bundle: dict, *, replace: bool) -> dict:
    verify_bundle(bundle)
    ensure_schema(kind)
    conn = connect(kind)
    try:
        cur = conn.cursor()
        nonempty = []
        for table in TABLES:
            cur.execute(f'SELECT COUNT(*) AS total FROM "{table}"')
            row = cur.fetchone()
            total = int(row["total"] if kind == "postgres" else row[0])
            if total:
                nonempty.append(table)
        # schema_migrations nasce no init_db; ela pode ser substituída.
        meaningful = [table for table in nonempty if table != "schema_migrations"]
        if meaningful and not replace:
            raise SystemExit(
                "destino não está vazio (" + ", ".join(meaningful) + "); "
                "use --replace somente com backup e janela de manutenção"
            )
        if kind == "sqlite":
            cur.execute("PRAGMA foreign_keys = OFF")
        else:
            cur.execute("SET session_replication_role = replica")
        try:
            if replace:
                for table in reversed(TABLES):
                    cur.execute(f'DELETE FROM "{table}"')
            else:
                cur.execute('DELETE FROM "schema_migrations"')
            counts = {}
            for table in TABLES:
                payload = bundle["tables"].get(table)
                if not payload:
                    counts[table] = 0
                    continue
                cols = payload["columns"]
                target_cols = columns(conn, kind, table)
                unknown = [col for col in cols if col not in target_cols]
                if unknown:
                    raise SystemExit(f"colunas desconhecidas em {table}: {', '.join(unknown)}")
                placeholder = "%s" if kind == "postgres" else "?"
                sql = (
                    f'INSERT INTO "{table}" (' + ", ".join(f'"{c}"' for c in cols) + ") VALUES ("
                    + ", ".join([placeholder] * len(cols)) + ")"
                )
                for row in payload["rows"]:
                    cur.execute(sql, tuple(row.get(col) for col in cols))
                counts[table] = len(payload["rows"])
            if kind == "postgres":
                for table in TABLES:
                    if "id" in columns(conn, kind, table):
                        cur.execute(
                            "SELECT setval(pg_get_serial_sequence(%s, 'id'), "
                            f"COALESCE((SELECT MAX(id) FROM \"{table}\"), 1), "
                            f"EXISTS(SELECT 1 FROM \"{table}\"))",
                            (table,),
                        )
                cur.execute("SET session_replication_role = origin")
            else:
                cur.execute("PRAGMA foreign_keys = ON")
                cur.execute("PRAGMA foreign_key_check")
                violations = cur.fetchall()
                if violations:
                    raise SystemExit(f"foreign_key_check encontrou {len(violations)} violação(ões)")
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        return counts
    finally:
        conn.close()


def write_private(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(data)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    export = sub.add_parser("export", help="exporta SQLite/PostgreSQL para bundle JSON")
    export.add_argument("--from", dest="source", choices=["sqlite", "postgres"], required=True)
    export.add_argument("--out", required=True)

    verify = sub.add_parser("verify", help="verifica checksums e contagens do bundle")
    verify.add_argument("--in", dest="input", required=True)

    imp = sub.add_parser("import", help="importa bundle para destino vazio")
    imp.add_argument("--to", dest="target", choices=["sqlite", "postgres"], required=True)
    imp.add_argument("--in", dest="input", required=True)
    imp.add_argument("--replace", action="store_true", help="apaga dados do destino antes; exige backup")
    imp.add_argument("--yes", action="store_true", help="confirma importação/replace")

    direct = sub.add_parser("sqlite-to-postgres", help="exporta e importa sem gravar bundle intermediário")
    direct.add_argument("--yes", action="store_true")
    direct.add_argument("--replace", action="store_true")

    args = parser.parse_args()
    if args.command == "export":
        bundle = export_bundle(args.source)
        write_private(Path(args.out), canonical(bundle) + b"\n")
        print(json.dumps({"status": "exported", "tables": {k: v["count"] for k, v in bundle["tables"].items()},
                          "bundle_sha256": bundle["bundle_sha256"]}, ensure_ascii=False))
        return 0
    if args.command == "verify":
        bundle = json.loads(Path(args.input).read_text())
        verify_bundle(bundle)
        print(json.dumps({"status": "ok", "tables": {k: v["count"] for k, v in bundle["tables"].items()},
                          "bundle_sha256": bundle["bundle_sha256"]}, ensure_ascii=False))
        return 0
    if not args.yes:
        raise SystemExit("confirme com --yes após conferir origem, destino e backup")
    if args.command == "import":
        bundle = json.loads(Path(args.input).read_text())
        counts = import_bundle(args.target, bundle, replace=args.replace)
    else:
        bundle = export_bundle("sqlite")
        counts = import_bundle("postgres", bundle, replace=args.replace)
    print(json.dumps({"status": "imported", "tables": counts}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
