#!/usr/bin/env python3
"""DroidPulse Local Farm Agent — outbound-only.

Roda no PC do operador (Ubuntu). Ele INICIA todas as conexões:
  agente --HTTPS--> api.droidpulse.com.br (pareamento, heartbeat, tarefas)
  agente --ADB----> redroid-N:5555        (só rede interna do Docker)

Nenhuma porta é aberta para a internet e nenhum comando arbitrário vindo da
nuvem é executado: só tipos de tarefa da allowlist, com payload validado e
alvo ADB derivado do slot local (redroid-<slot>:5555), nunca de texto livre.

Uso:
  agent.py pair --api https://api.droidpulse.com.br --code dp-pair-...
  agent.py run
  agent.py status
Configuração por ambiente (ver ../.env.example). O token do nó fica em
arquivo 0600 (DROIDPULSE_AGENT_STATE, padrão /data/agent-state.json no
container ou ~/.config/droidpulse-agent/state.json fora dele).
"""
from __future__ import annotations

import argparse
import concurrent.futures
import ipaddress
import json
import os
import random
import re
import socket
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

VERSION = "1.0.0"
TIKTOK_PACKAGE = "com.zhiliaoapp.musically"
PACKAGE_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+$")
ALLOWED_TASKS = {"install_app", "open_app", "swipe", "tap", "wait", "tiktok_routine", "device_start", "device_stop"}


def log(message: str) -> None:
    # Log sanitizado: nunca token, código de pareamento ou URL de APK.
    safe = re.sub(r"(dpnode_|dp-pair-)[A-Za-z0-9_.-]+", r"\1[omitido]", str(message))
    safe = re.sub(r"https?://\S+", "[url omitida]", safe)
    print(f"[droidpulse-agent] {safe}", flush=True)


def env_int(name: str, default: int, minimum: int, maximum: int) -> int:
    try:
        return max(minimum, min(int(os.getenv(name, str(default))), maximum))
    except ValueError:
        return default


class AgentError(RuntimeError):
    def __init__(self, message: str, code: str = "agent_error"):
        super().__init__(message)
        self.code = code


def state_path() -> Path:
    configured = os.getenv("DROIDPULSE_AGENT_STATE", "").strip()
    if configured:
        return Path(configured)
    if Path("/data").is_dir() and os.access("/data", os.W_OK):
        return Path("/data/agent-state.json")
    return Path.home() / ".config" / "droidpulse-agent" / "state.json"


def load_state() -> dict:
    path = state_path()
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def save_state(state: dict) -> None:
    path = state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state), encoding="utf-8")
    os.chmod(tmp, 0o600)
    tmp.replace(path)
    os.chmod(path, 0o600)


def validate_api_url(url: str) -> str:
    url = (url or "").strip().rstrip("/")
    parsed = urlparse(url)
    allow_http_local = os.getenv("DROIDPULSE_AGENT_ALLOW_HTTP_LOCALHOST") == "1"
    if parsed.scheme == "https" and parsed.hostname:
        return url
    if allow_http_local and parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1"}:
        return url
    raise AgentError("API deve ser HTTPS (ex.: https://api.droidpulse.com.br)", "invalid_api_url")


class CloudClient:
    def __init__(self, api_url: str, token: str = ""):
        self.api_url = validate_api_url(api_url)
        self.token = token
        self.timeout = env_int("DROIDPULSE_AGENT_HTTP_TIMEOUT_SECONDS", 20, 5, 60)
        self.context = ssl.create_default_context()

    def post(self, path: str, payload: dict, authenticated: bool = True) -> dict:
        headers = {"Content-Type": "application/json", "User-Agent": f"DroidPulseAgent/{VERSION}"}
        if authenticated:
            if not self.token:
                raise AgentError("Agente ainda não pareado", "not_paired")
            headers["X-Farm-Node-Token"] = self.token
        request = urllib.request.Request(
            self.api_url + path,
            data=json.dumps(payload).encode("utf-8"),
            method="POST",
            headers=headers,
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout, context=self.context) as response:
                raw = response.read(256 * 1024)
        except urllib.error.HTTPError as exc:
            raise AgentError(f"API recusou {path} (HTTP {exc.code})", f"http_{exc.code}") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise AgentError(f"Sem conexão com a API em {path}", "network_error") from exc
        try:
            return json.loads(raw.decode("utf-8")) if raw else {}
        except json.JSONDecodeError as exc:
            raise AgentError("Resposta inválida da API", "invalid_response") from exc


def validate_public_https_url(url: str) -> str:
    parsed = urlparse((url or "").strip())
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.port not in {None, 443}:
        raise AgentError("APK deve vir de URL HTTPS pública na porta 443", "invalid_apk_url")
    host = parsed.hostname.lower()
    allowlist = {h.strip().lower() for h in os.getenv("DROIDPULSE_APK_HOST_ALLOWLIST", "").split(",") if h.strip()}
    if allowlist and host not in allowlist:
        raise AgentError("Host do APK fora da allowlist local", "apk_host_not_allowed")
    if host in {"localhost", "metadata.google.internal"} or host.endswith((".local", ".internal", ".lan")):
        raise AgentError("APK não pode apontar para rede interna", "invalid_apk_url")
    try:
        addresses = {item[4][0] for item in socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)}
    except OSError as exc:
        raise AgentError("Não foi possível resolver o host do APK", "apk_dns_error") from exc
    for address in addresses:
        if not ipaddress.ip_address(address).is_global:
            raise AgentError("APK resolve para IP privado/reservado", "invalid_apk_url")
    return parsed.geturl()


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        validate_public_https_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class AdbExecutor:
    """Executa tarefas da allowlist via ADB, sem shell e sem alvo livre."""

    def __init__(self) -> None:
        self.adb = os.getenv("DROIDPULSE_ADB_BINARY", "adb")
        self.capacity = env_int("DROIDPULSE_LOCAL_CAPACITY", 4, 1, 16)
        self.timeout = env_int("DROIDPULSE_ADB_TIMEOUT_SECONDS", 120, 10, 600)

    def target(self, slot: int) -> str:
        slot = int(slot)
        if not 1 <= slot <= self.capacity:
            raise AgentError("Slot fora da capacidade local", "invalid_slot")
        # Alvo derivado só do slot: a nuvem não escolhe host/porta ADB.
        return f"redroid-{slot}:5555"

    def _run(self, args: list[str], timeout: int | None = None) -> str:
        try:
            proc = subprocess.run([self.adb, *args], capture_output=True, text=True,
                                  timeout=timeout or self.timeout, check=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise AgentError("Falha ao executar ADB", "adb_error") from exc
        output = (proc.stdout + "\n" + proc.stderr).strip()
        if proc.returncode != 0:
            raise AgentError("ADB retornou erro", "adb_error")
        return output

    def _connect(self, slot: int) -> str:
        target = self.target(slot)
        self._run(["connect", target], timeout=20)
        return target

    def _shell(self, slot: int, command: str) -> str:
        target = self._connect(slot)
        return self._run(["-s", target, "shell", command])

    def slot_status(self, slot: int) -> str:
        try:
            target = self._connect(slot)
            state = self._run(["-s", target, "get-state"], timeout=15).strip()
            return "online" if state == "device" else "starting"
        except AgentError:
            return "offline"

    @staticmethod
    def _package(payload: dict, default: str = "") -> str:
        package = str(payload.get("package_name") or default).strip()
        if not PACKAGE_RE.match(package):
            raise AgentError("Nome de pacote Android inválido", "invalid_package")
        return package

    def execute(self, task: dict) -> str:
        task_type = str(task.get("task_type") or "")
        if task_type not in ALLOWED_TASKS:
            raise AgentError("Tipo de tarefa não permitido no agente local", "task_not_allowed")
        payload = task.get("payload") if isinstance(task.get("payload"), dict) else {}
        slot = int(task.get("local_slot") or 0)

        if task_type == "device_start":
            if self.slot_status(slot) != "online":
                raise AgentError("Android local ainda não está pronto", "device_offline")
            return "Android local online."
        if task_type == "device_stop":
            self._shell(slot, "input keyevent 3")
            return "Rotina parada; Android local continua provisionado."
        if task_type == "wait":
            time.sleep(min(max(float(payload.get("seconds", 5)), 0), 30))
            return "Espera concluída."
        if task_type == "open_app":
            package = self._package(payload, TIKTOK_PACKAGE)
            output = self._shell(slot, f"monkey -p {package} -c android.intent.category.LAUNCHER 1")
            if "No activities found" in output or "monkey aborted" in output.lower():
                raise AgentError("Não foi possível abrir o aplicativo", "open_app_failed")
            return "Aplicativo aberto no Android local."
        if task_type == "tap":
            x = int(min(max(float(payload.get("x", 360)), 0), 10000))
            y = int(min(max(float(payload.get("y", 640)), 0), 10000))
            self._shell(slot, f"input tap {x} {y}")
            return "Toque executado."
        if task_type == "swipe":
            width = int(min(max(int(payload.get("width", 1080)), 100), 10000))
            height = int(min(max(int(payload.get("height", 1920)), 100), 10000))
            direction = str(payload.get("direction") or "BOTTOM_TO_TOP").upper()
            points = {
                "BOTTOM_TO_TOP": (width // 2, int(height * .78), width // 2, int(height * .25)),
                "TOP_TO_BOTTOM": (width // 2, int(height * .25), width // 2, int(height * .78)),
                "RIGHT_TO_LEFT": (int(width * .82), height // 2, int(width * .18), height // 2),
                "LEFT_TO_RIGHT": (int(width * .18), height // 2, int(width * .82), height // 2),
            }
            if direction not in points:
                raise AgentError("Direção de swipe inválida", "invalid_payload")
            x1, y1, x2, y2 = points[direction]
            self._shell(slot, f"input swipe {x1} {y1} {x2} {y2} 450")
            return "Swipe executado."
        if task_type == "tiktok_routine":
            self.execute({**task, "task_type": "open_app", "payload": {"package_name": TIKTOK_PACKAGE}})
            repetitions = min(max(int(payload.get("repetitions", 5)), 1), 20)
            interval = min(max(float(payload.get("interval_seconds", 8)), 2.1), 15)
            for _ in range(repetitions):
                time.sleep(interval)
                self.execute({**task, "task_type": "swipe", "payload": payload})
            return "Rotina TikTok executada no Android local."
        if task_type == "install_app":
            package = self._package(payload)
            apk_url = validate_public_https_url(str(payload.get("apk_url") or ""))
            target = self._connect(slot)
            max_bytes = env_int("DROIDPULSE_MAX_APK_BYTES", 500 * 1024 * 1024, 1024 * 1024, 2 * 1024 * 1024 * 1024)
            with tempfile.NamedTemporaryFile(suffix=".apk") as tmp:
                request = urllib.request.Request(apk_url, headers={"User-Agent": f"DroidPulseAgent/{VERSION}"})
                try:
                    opener = urllib.request.build_opener(_SafeRedirectHandler(), urllib.request.HTTPSHandler(context=ssl.create_default_context()))
                    with opener.open(request, timeout=self.timeout) as response:
                        validate_public_https_url(response.geturl())
                        total = 0
                        while chunk := response.read(1024 * 1024):
                            total += len(chunk)
                            if total > max_bytes:
                                raise AgentError("APK excede o tamanho máximo", "apk_too_large")
                            tmp.write(chunk)
                    tmp.seek(0)
                    if tmp.read(2) != b"PK":
                        raise AgentError("Arquivo baixado não é um APK válido", "invalid_apk")
                except AgentError:
                    raise
                except Exception as exc:
                    raise AgentError("Falha ao baixar APK", "apk_download_failed") from exc
                tmp.flush()
                output = self._run(["-s", target, "install", "-r", tmp.name], timeout=max(self.timeout, 180))
            if "Success" not in output:
                raise AgentError("Instalação não confirmada pelo Android", "install_failed")
            return f"{package} instalado no Android local."
        raise AgentError("Tipo de tarefa não suportado", "task_not_allowed")


def cmd_pair(args: argparse.Namespace) -> int:
    api_url = validate_api_url(args.api or os.getenv("DROIDPULSE_API_URL", "https://api.droidpulse.com.br"))
    code = (args.code or os.getenv("DROIDPULSE_PAIRING_CODE", "")).strip()
    if not code:
        log("Informe --code com o código de pareamento gerado no admin.")
        return 2
    client = CloudClient(api_url)
    result = client.post("/farm-agent/pair", {"code": code, "agent_version": VERSION}, authenticated=False)
    token = str(result.get("node_token") or "")
    if not token:
        log("Pareamento não retornou token.")
        return 1
    save_state({"api_url": api_url, "node_token": token,
                "node_id": (result.get("node") or {}).get("id"),
                "token_expires_at": result.get("token_expires_at")})
    log(f"Pareado com sucesso. Token expira em {result.get('token_expires_at')}.")
    return 0


def cmd_status(_args: argparse.Namespace) -> int:
    state = load_state()
    executor = AdbExecutor()
    print(json.dumps({
        "version": VERSION,
        "api_url": state.get("api_url") or os.getenv("DROIDPULSE_API_URL", "https://api.droidpulse.com.br"),
        "paired": bool(state.get("node_token")),
        "node_id": state.get("node_id"),
        "token_expires_at": state.get("token_expires_at"),
        "slots": {slot: executor.slot_status(slot) for slot in range(1, executor.capacity + 1)},
    }, indent=2))
    return 0


def run_loop() -> int:
    state = load_state()
    api_url = os.getenv("DROIDPULSE_API_URL", "").strip() or state.get("api_url") or "https://api.droidpulse.com.br"
    token = os.getenv("DROIDPULSE_NODE_TOKEN", "").strip() or state.get("node_token") or ""
    if not token:
        log("Agente não pareado. Gere um código no admin e rode: agent.py pair --code ...")
        return 2
    client = CloudClient(api_url, token)
    executor = AdbExecutor()
    max_concurrent = env_int("DROIDPULSE_LOCAL_MAX_CONCURRENT", 4, 1, 8)
    poll_seconds = env_int("DROIDPULSE_AGENT_POLL_SECONDS", 5, 2, 60)
    heartbeat_seconds = env_int("DROIDPULSE_AGENT_HEARTBEAT_SECONDS", 30, 10, 300)
    running: dict[int, concurrent.futures.Future] = {}
    last_heartbeat = 0.0
    backoff = 2.0
    log(f"Agente {VERSION} iniciado (outbound-only, até {max_concurrent} tarefas simultâneas).")

    def execute_and_report(task: dict) -> None:
        task_id = int(task["id"])
        try:
            message = executor.execute(task)
            client.post(f"/farm-agent/tasks/{task_id}/result", {"status": "completed", "message": message})
            log(f"Tarefa {task_id} concluída.")
        except AgentError as exc:
            try:
                client.post(f"/farm-agent/tasks/{task_id}/result",
                            {"status": "failed", "message": str(exc)[:300], "error_code": exc.code})
            except AgentError:
                log(f"Tarefa {task_id} falhou e o resultado não pôde ser enviado; lease vai expirar.")
            log(f"Tarefa {task_id} falhou ({exc.code}).")
        except Exception:
            try:
                client.post(f"/farm-agent/tasks/{task_id}/result",
                            {"status": "failed", "message": "Erro interno do agente local.", "error_code": "internal_error"})
            except AgentError:
                pass
            log(f"Tarefa {task_id} falhou (internal_error).")

    with concurrent.futures.ThreadPoolExecutor(max_workers=max_concurrent) as pool:
        while True:
            try:
                done = [task_id for task_id, future in running.items() if future.done()]
                for task_id in done:
                    running.pop(task_id, None)
                if time.time() - last_heartbeat >= heartbeat_seconds:
                    client.post("/farm-agent/heartbeat", {
                        "agent_version": VERSION,
                        "slots": [{"slot": slot, "status": executor.slot_status(slot)}
                                  for slot in range(1, executor.capacity + 1)],
                        "running_task_ids": sorted(running),
                    })
                    last_heartbeat = time.time()
                free = max_concurrent - len(running)
                if free > 0:
                    claimed = client.post("/farm-agent/tasks/claim", {"max_tasks": free}).get("tasks") or []
                    for task in claimed[:free]:
                        task_id = int(task["id"])
                        if task_id not in running:
                            running[task_id] = pool.submit(execute_and_report, task)
                backoff = 2.0
                time.sleep(poll_seconds)
            except AgentError as exc:
                if exc.code in {"http_401", "http_403"}:
                    log("Token recusado pela API (revogado/expirado). Gere novo pareamento no admin.")
                    return 3
                log(f"Falha temporária ({exc.code}); nova tentativa em {int(backoff)}s.")
                time.sleep(backoff + random.uniform(0, 1))
                backoff = min(backoff * 2, 60)
            except KeyboardInterrupt:
                log("Agente encerrado pelo operador.")
                return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="DroidPulse Local Farm Agent (outbound-only)")
    sub = parser.add_subparsers(dest="command", required=True)
    pair = sub.add_parser("pair", help="Parear com a API usando código de uso único do admin")
    pair.add_argument("--api", default="")
    pair.add_argument("--code", default="")
    sub.add_parser("run", help="Rodar o agente (heartbeat + tarefas)")
    sub.add_parser("status", help="Mostrar pareamento e slots locais (sem segredos)")
    args = parser.parse_args()
    if args.command == "pair":
        return cmd_pair(args)
    if args.command == "status":
        return cmd_status(args)
    return run_loop()


if __name__ == "__main__":
    sys.exit(main())
