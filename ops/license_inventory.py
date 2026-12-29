#!/usr/bin/env python3
"""Gera THIRD_PARTY_LICENSES.md a partir de node_modules e requirements.
Sem rede e sem custo: lê apenas metadados locais dos pacotes instalados."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

def js_packages():
    rows = {}
    modules = ROOT / "node_modules"
    if not modules.exists():
        return rows
    for pkg_file in modules.glob("*/package.json"):
        try:
            data = json.loads(pkg_file.read_text())
        except Exception:
            continue
        name, version = data.get("name"), data.get("version")
        if not name or not version:
            continue
        lic = data.get("license") or (data.get("licenses") or [{}])[0].get("type") or "não declarado"
        if isinstance(lic, dict):
            lic = lic.get("type", "não declarado")
        rows[name] = (version, str(lic))
    for scope in modules.glob("@*"):
        for pkg_file in scope.glob("*/package.json"):
            try:
                data = json.loads(pkg_file.read_text())
            except Exception:
                continue
            name, version = data.get("name"), data.get("version")
            if name and version:
                lic = data.get("license") or "não declarado"
                rows[name] = (version, str(lic.get("type") if isinstance(lic, dict) else lic))
    return rows

def py_packages():
    known = {
        "fastapi": "MIT", "uvicorn": "BSD-3-Clause", "pydantic": "MIT",
        "psycopg": "LGPL-3.0-only", "cryptography": "Apache-2.0 OR BSD-3-Clause",
        "pytest": "MIT", "httpx": "BSD-3-Clause",
    }
    rows = {}
    for req in ("backend/requirements.txt", "backend/requirements-dev.txt"):
        path = ROOT / req
        if not path.exists():
            continue
        for line in path.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            name = line.split("[")[0].split(">")[0].split("=")[0].split("<")[0].strip().lower()
            rows[name] = (line, known.get(name, "conferir no PyPI"))
    return rows

def main():
    js, py = js_packages(), py_packages()
    lines = [
        "# Licenças de terceiros",
        "",
        "Gerado por `ops/license_inventory.py` a partir dos pacotes instalados.",
        "O DroidPulse em si é proprietário (ver LICENSE); os componentes abaixo",
        "permanecem sob as licenças dos respectivos autores.",
        "",
        "## JavaScript / frontend",
        "",
        "| Pacote | Versão | Licença |",
        "|---|---|---|",
    ]
    lines += [f"| {n} | {v} | {l} |" for n, (v, l) in sorted(js.items())]
    lines += ["", "## Python / backend", "", "| Pacote | Requisito | Licença |", "|---|---|---|"]
    lines += [f"| {n} | {v} | {l} |" for n, (v, l) in sorted(py.items())]
    lines.append("")
    (ROOT / "THIRD_PARTY_LICENSES.md").write_text("\n".join(lines))
    print(f"ok: {len(js)} pacotes JS, {len(py)} pacotes Python")

if __name__ == "__main__":
    main()
