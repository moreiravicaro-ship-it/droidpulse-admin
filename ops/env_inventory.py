#!/usr/bin/env python3
"""Inventário/validação de variáveis sem imprimir valores."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from portability import inventory_report, validate_environment  # noqa: E402


def load_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw in path.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        values[name.strip()] = value.strip().strip('"').strip("'")
    return values


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", help="arquivo .env local; valores nunca são impressos")
    parser.add_argument("--format", choices=["markdown", "json"], default="markdown")
    parser.add_argument("--check", action="store_true", help="retorna erro se houver erro de configuração")
    args = parser.parse_args()

    values = dict(os.environ)
    if args.env_file:
        values.update(load_env_file(Path(args.env_file)))
    report = validate_environment(values)
    inventory = inventory_report(values)
    if args.format == "json":
        print(json.dumps({"validation": report, "inventory": inventory}, ensure_ascii=False, indent=2))
    else:
        print("# Inventário de variáveis DroidPulse (sem valores)\n")
        print(f"- Ambiente: `{report['environment']}`")
        print(f"- Banco: `{report['database']}`")
        print(f"- Provider: `{report['provider']}`")
        print(f"- Erros: {len(report['errors'])}; avisos: {len(report['warnings'])}\n")
        for item in report["errors"]:
            print(f"- ERRO: {item}")
        for item in report["warnings"]:
            print(f"- AVISO: {item}")
        print("\n| Variável | Presente | Obrigatória prod. | Segredo | Finalidade |")
        print("|---|---:|---:|---:|---|")
        for item in inventory:
            print(
                f"| `{item['name']}` | {'sim' if item['present'] else 'não'} | "
                f"{'sim' if item['required_production'] else 'não'} | "
                f"{'sim' if item['secret'] else 'não'} | {item['purpose']} |"
            )
    return 1 if args.check and report["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
