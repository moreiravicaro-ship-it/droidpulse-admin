#!/usr/bin/env python3
"""Teste de restauração em banco descartável (sem dados reais):
cria SQLite temporário com marcador, faz backup cifrado com os scripts
existentes, restaura em outro arquivo e confere integridade+marcador.
Uso: BACKUP_ENCRYPTION_PASSPHRASE=frase-teste python3 ops/restore-test.py
Para PostgreSQL/Neon, o procedimento mensal está em ops/BACKUP.md."""
import os, sqlite3, subprocess, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("BACKUP_ENCRYPTION_PASSPHRASE", "frase-de-teste-descartavel")

with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    source = tmp / "source.db"
    conn = sqlite3.connect(source)
    conn.execute("CREATE TABLE marker (value TEXT)")
    conn.execute("INSERT INTO marker VALUES ('droidpulse-restore-ok')")
    conn.commit(); conn.close()
    env = {**os.environ, "SOURCE_SQLITE_PATH": str(source), "BACKUP_DIR": str(tmp / "backups")}
    subprocess.run(["sh", str(ROOT / "ops/backup-sqlite.sh")], check=True, env=env, capture_output=True, text=True)
    backup = next((tmp / "backups").glob("*.db.enc"))
    target = tmp / "restored.db"
    env = {**os.environ, "TARGET_SQLITE_PATH": str(target), "CONFIRM_RESTORE": "RESTAURAR"}
    subprocess.run(["sh", str(ROOT / "ops/restore-sqlite.sh"), str(backup)], check=True, env=env, capture_output=True, text=True)
    conn = sqlite3.connect(f"file:{target}?mode=ro", uri=True)
    integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
    value = conn.execute("SELECT value FROM marker").fetchone()[0]
    conn.close()
    assert integrity == "ok" and value == "droidpulse-restore-ok", (integrity, value)
    print('{"status":"ok","restore_test":"sqlite descartavel","integrity":"ok","marker":"confere"}')
