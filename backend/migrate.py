"""Aplica migrações idempotentes e imprime apenas versão/status."""

from app import init_db
from portability import SCHEMA_VERSION


if __name__ == "__main__":
    init_db()
    print(f"schema_version={SCHEMA_VERSION} status=ok")
