"""Camada de provedores da farm.

Modos:
- simulated: não chama rede, não custa nada e sempre devolve simulated=True.
- vmos: usa a OpenAPI pública da VMOS Cloud com assinatura V2 SHA-256.

A VMOS documenta, entre outros, uploadFileV3 (instalar APK por URL),
asyncCmd (ADB), simulateClick e simulateSwipe. Para abrir app usamos ADB
(monkey) em vez de depender de payload não detalhado de startApp.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
import ipaddress
import socket
from urllib.parse import urlparse
from dataclasses import dataclass
from typing import Any

PACKAGE_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+$")
TIKTOK_PACKAGE = "com.zhiliaoapp.musically"


class ProviderError(RuntimeError):
    pass


@dataclass
class ProviderResult:
    status: str  # completed | submitted
    external_task_id: str | None = None
    message: str = ""
    simulated: bool = False
    raw: dict[str, Any] | None = None


def validate_package(package: str) -> str:
    package = (package or "").strip()
    if not PACKAGE_RE.match(package):
        raise ProviderError("Nome de pacote Android inválido")
    return package


def validate_public_https_url(url: str) -> str:
    parsed = urlparse((url or "").strip())
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.port not in {None, 443}:
        raise ProviderError("URL deve ser HTTPS pública, sem credenciais e na porta 443")
    host = parsed.hostname.lower()
    allowlist = {h.strip().lower() for h in os.getenv("DROIDPULSE_APK_HOST_ALLOWLIST", "").split(",") if h.strip()}
    if allowlist and host not in allowlist:
        raise ProviderError("Host do APK não está na allowlist configurada")
    if host in {"localhost", "metadata.google.internal"} or host.endswith((".local", ".internal", ".lan")):
        raise ProviderError("URL aponta para rede interna")
    try:
        addresses = {item[4][0] for item in socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)}
    except OSError as exc:
        raise ProviderError("Não foi possível resolver o host do APK") from exc
    for address in addresses:
        ip = ipaddress.ip_address(address)
        if not ip.is_global:
            raise ProviderError("URL resolve para IP privado/reservado")
    return parsed.geturl()

class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        validate_public_https_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class SimulatedProvider:
    name = "simulated"

    def execute(self, device: dict, task_type: str, payload: dict) -> ProviderResult:
        # Valida o mesmo contrato básico do provedor real, sem rede/custo.
        if task_type in {"install_app", "open_app"}:
            validate_package(payload.get("package_name") or (TIKTOK_PACKAGE if task_type == "open_app" else ""))
        if task_type == "install_app" and not (payload.get("apk_url") or payload.get("package_name")):
            raise ProviderError("Informe package_name ou apk_url")
        if payload.get("apk_url"):
            validate_public_https_url(str(payload["apk_url"]))
        return ProviderResult(
            status="completed",
            external_task_id=f"sim-{device['id']}-{int(time.time() * 1000)}",
            message="SIMULAÇÃO: nenhuma ação foi executada em Android real.",
            simulated=True,
            raw={"simulated": True, "task_type": task_type, "payload": payload},
        )

    def poll(self, external_task_id: str) -> ProviderResult:
        return ProviderResult("completed", external_task_id, "SIMULAÇÃO concluída.", True)


class VMOSProvider:
    name = "vmos"

    def __init__(self) -> None:
        self.base_url = os.getenv("VMOS_BASE_URL", "https://api.vmoscloud.com").rstrip("/")
        self.access_key = os.getenv("VMOS_ACCESS_KEY", "").strip()
        self.secret_key = os.getenv("VMOS_SECRET_KEY", "").strip()
        self.timeout = float(os.getenv("VMOS_TIMEOUT_SECONDS", "30"))
        if not self.access_key or not self.secret_key:
            raise ProviderError("VMOS_ACCESS_KEY/VMOS_SECRET_KEY não configuradas")
        parsed = urlparse(self.base_url)
        allowed = {h.strip().lower() for h in os.getenv("VMOS_HOST_ALLOWLIST", "api.vmoscloud.com").split(",") if h.strip()}
        if parsed.scheme != "https" or parsed.hostname not in allowed:
            raise ProviderError("VMOS_BASE_URL deve ser HTTPS e estar na allowlist")

    def _post(self, path: str, payload: dict) -> dict:
        body = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
        timestamp = str(int(time.time()))
        sign = hashlib.sha256((self.secret_key + timestamp + path + body).encode("utf-8")).hexdigest()
        request = urllib.request.Request(
            self.base_url + path,
            data=body.encode("utf-8"),
            method="POST",
            headers={
                "Content-Type": "application/json",
                "X-Access-Key": self.access_key,
                "X-Timestamp": timestamp,
                "X-Sign": sign,
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                data = json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise ProviderError(f"Falha de comunicação com a VMOS: {exc}") from exc
        if data.get("code") != 200:
            raise ProviderError(f"VMOS recusou a operação (code={data.get('code')}): {data.get('msg') or 'sem detalhe'}")
        return data

    @staticmethod
    def _external_id(data: dict) -> str | None:
        items = data.get("data")
        if isinstance(items, list) and items and isinstance(items[0], dict) and items[0].get("taskId") is not None:
            return str(items[0]["taskId"])
        if isinstance(items, dict) and items.get("taskId") is not None:
            return str(items["taskId"])
        return None

    def execute(self, device: dict, task_type: str, payload: dict) -> ProviderResult:
        pad_code = (device.get("external_device_id") or "").strip()
        if not pad_code:
            raise ProviderError("Dispositivo sem external_device_id/padCode da VMOS vinculado")

        if task_type == "device_start":
            data = self._post("/vcpcloud/api/padApi/padDetails", {"padCodes": [pad_code]})
            return ProviderResult("completed", None, "Aparelho VMOS localizado; instâncias mensais ficam ligadas no provedor.", False, data)
        if task_type == "device_stop":
            # Não desligamos/cancelamos o aluguel: só volta para a tela inicial.
            data = self._post("/vcpcloud/api/padApi/asyncCmd", {"padCodes": [pad_code], "scriptContent": "input keyevent 3"})
            return ProviderResult("submitted", self._external_id(data), "Comando de parar rotina enviado à VMOS.", False, data)
        if task_type == "install_app":
            package = validate_package(payload.get("package_name") or "")
            apk_url = (payload.get("apk_url") or "").strip()
            if not apk_url:
                raise ProviderError(
                    "Na VMOS, instalar por nome de pacote exige uma URL de APK confiável (apk_url). "
                    "Não fingimos download da Play Store sem essa URL."
                )
            apk_url = validate_public_https_url(apk_url)
            data = self._post(
                "/vcpcloud/api/padApi/uploadFileV3",
                {
                    "padCodes": [pad_code],
                    "url": apk_url,
                    "autoInstall": 1,
                    "packageName": package,
                    "fileName": package,
                    "isAuthorization": False,
                },
            )
            return ProviderResult("submitted", self._external_id(data), "Instalação enviada à VMOS.", False, data)
        if task_type == "open_app":
            package = validate_package(payload.get("package_name") or TIKTOK_PACKAGE)
            command = f"monkey -p {package} -c android.intent.category.LAUNCHER 1"
            data = self._post("/vcpcloud/api/padApi/asyncCmd", {"padCodes": [pad_code], "scriptContent": command})
            return ProviderResult("submitted", self._external_id(data), f"Abertura de {package} enviada à VMOS.", False, data)
        if task_type == "tap":
            data = self._post(
                "/vcpcloud/api/padApi/simulateClick",
                {
                    "padCodes": [pad_code],
                    "x": float(payload.get("x", 360)),
                    "y": float(payload.get("y", 640)),
                    "width": int(payload.get("width", 720)),
                    "height": int(payload.get("height", 1280)),
                },
            )
            return ProviderResult("completed", self._external_id(data), "Toque enviado à VMOS.", False, data)
        if task_type == "swipe":
            direction = str(payload.get("direction") or "BOTTOM_TO_TOP").upper()
            if direction not in {"LEFT_TO_RIGHT", "RIGHT_TO_LEFT", "TOP_TO_BOTTOM", "BOTTOM_TO_TOP"}:
                raise ProviderError("Direção de swipe inválida")
            body: dict[str, Any] = {
                "padCodes": [pad_code],
                "direction": direction,
                "width": int(payload.get("width", 1080)),
                "height": int(payload.get("height", 1920)),
            }
            for key in ("startX", "startY", "endX", "endY"):
                if payload.get(key) is not None:
                    body[key] = float(payload[key])
            data = self._post("/vcpcloud/api/padApi/simulateSwipe", body)
            return ProviderResult("completed", self._external_id(data), "Swipe enviado à VMOS.", False, data)
        if task_type == "wait":
            return ProviderResult("completed", None, "Espera executada pelo worker.", False)
        raise ProviderError(f"Tipo de tarefa não suportado pela VMOS: {task_type}")

    def poll(self, external_task_id: str) -> ProviderResult:
        if not external_task_id.isdigit():
            return ProviderResult("completed", external_task_id, "Sem taskId numérico para consultar na VMOS.")
        data = self._post("/vcpcloud/api/padApi/padTaskDetail", {"taskIds": [int(external_task_id)]})
        items = data.get("data") or []
        status = items[0].get("taskStatus") if items and isinstance(items[0], dict) else None
        if status == 3:
            return ProviderResult("completed", external_task_id, "Tarefa concluída na VMOS.", False, data)
        if status in {-1, -2, -3, -4}:
            raise ProviderError(f"Tarefa VMOS falhou/cancelou/expirou (taskStatus={status})")
        return ProviderResult("submitted", external_task_id, "Tarefa ainda em andamento na VMOS.", False, data)


class RedroidADBProvider:
    """Android self-hosted (redroid) controlado por ADB.

    external_device_id deve ser host:porta do ADB, por exemplo
    redroid-1:5555 dentro da rede Docker/VPN. Nunca exponha ADB na internet.
    O provisionamento dos containers redroid é operacional (host com
    binder/ashmem ou memfd, container privileged); este adaptador controla
    instâncias já criadas.
    """

    name = "redroid"

    def __init__(self) -> None:
        self.adb = os.getenv("REDROID_ADB_BINARY", "adb")
        self.default_host = os.getenv("REDROID_ADB_HOST", "").strip()
        self.timeout = float(os.getenv("REDROID_ADB_TIMEOUT_SECONDS", "120"))
        if not shutil.which(self.adb):
            raise ProviderError("Binário adb não encontrado; instale android-tools/adb no worker")

    def _target(self, device: dict) -> str:
        target = (device.get("external_device_id") or "").strip()
        if not target and self.default_host:
            target = f"{self.default_host}:{int(device.get('adb_port') or 5555)}"
        match = re.match(r"^([A-Za-z0-9_.-]+):([0-9]{1,5})$", target)
        if not match or not (1 <= int(match.group(2)) <= 65535):
            raise ProviderError("external_device_id do redroid deve ser host:porta ADB (rede privada)")
        host = match.group(1)
        try:
            ip = ipaddress.ip_address(host)
            if ip.is_global:
                raise ProviderError("ADB redroid não pode apontar para IP público")
        except ValueError:
            if "." in host and not host.endswith((".local", ".internal", ".lan")):
                raise ProviderError("ADB redroid deve usar hostname interno/VPN")
        return target

    def _run(self, args: list[str], timeout: float | None = None) -> str:
        try:
            proc = subprocess.run([self.adb, *args], capture_output=True, text=True, timeout=timeout or self.timeout, check=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ProviderError(f"Falha ao executar ADB: {exc}") from exc
        output = (proc.stdout + "\n" + proc.stderr).strip()
        if proc.returncode != 0:
            raise ProviderError(f"ADB falhou: {output[-500:]}")
        return output

    def _shell(self, device: dict, command: str) -> str:
        target = self._target(device)
        self._run(["connect", target], timeout=20)
        return self._run(["-s", target, "shell", command])

    def execute(self, device: dict, task_type: str, payload: dict) -> ProviderResult:
        target = self._target(device)
        if task_type == "device_start":
            self._run(["connect", target], timeout=20)
            state = self._run(["-s", target, "get-state"], timeout=20).strip()
            if state != "device":
                raise ProviderError(f"redroid {target} não está pronto (estado ADB: {state or 'desconhecido'})")
            return ProviderResult("completed", target, "Instância redroid online via ADB.", False)
        if task_type == "device_stop":
            self._shell(device, "input keyevent 3")
            return ProviderResult("completed", target, "Rotina parada; container redroid continua provisionado.", False)
        if task_type == "install_app":
            package = validate_package(payload.get("package_name") or "")
            apk_url = (payload.get("apk_url") or "").strip()
            apk_url = validate_public_https_url(apk_url)
            self._run(["connect", target], timeout=20)
            with tempfile.NamedTemporaryFile(suffix=".apk") as tmp:
                request = urllib.request.Request(apk_url, headers={"User-Agent": "DroidPulse/8.1"})
                max_bytes = int(os.getenv("DROIDPULSE_MAX_APK_BYTES", str(500 * 1024 * 1024)))
                try:
                    opener = urllib.request.build_opener(_SafeRedirectHandler())
                    with opener.open(request, timeout=self.timeout) as response:
                        validate_public_https_url(response.geturl())
                        total = 0
                        while chunk := response.read(1024 * 1024):
                            total += len(chunk)
                            if total > max_bytes:
                                raise ProviderError("APK excede o tamanho máximo permitido")
                            tmp.write(chunk)
                    tmp.seek(0)
                    if tmp.read(2) != b"PK":
                        raise ProviderError("Arquivo baixado não parece um APK/ZIP válido")
                except ProviderError:
                    raise
                except Exception as exc:
                    raise ProviderError(f"Falha ao baixar APK: {exc}") from exc
                tmp.flush()
                output = self._run(["-s", target, "install", "-r", tmp.name], timeout=max(self.timeout, 180))
            if "Success" not in output:
                raise ProviderError(f"Instalação ADB não confirmada: {output[-500:]}")
            return ProviderResult("completed", target, f"{package} instalado via ADB.", False)
        if task_type == "open_app":
            package = validate_package(payload.get("package_name") or TIKTOK_PACKAGE)
            output = self._shell(device, f"monkey -p {package} -c android.intent.category.LAUNCHER 1")
            if "No activities found" in output or "monkey aborted" in output.lower():
                raise ProviderError(f"Não foi possível abrir {package}: {output[-500:]}")
            return ProviderResult("completed", target, f"{package} aberto via ADB.", False)
        if task_type == "tap":
            self._shell(device, f"input tap {int(float(payload.get('x', 360)))} {int(float(payload.get('y', 640)))}")
            return ProviderResult("completed", target, "Toque executado via ADB.", False)
        if task_type == "swipe":
            width, height = int(payload.get("width", 1080)), int(payload.get("height", 1920))
            direction = str(payload.get("direction") or "BOTTOM_TO_TOP").upper()
            points = {
                "BOTTOM_TO_TOP": (width // 2, int(height * .78), width // 2, int(height * .25)),
                "TOP_TO_BOTTOM": (width // 2, int(height * .25), width // 2, int(height * .78)),
                "RIGHT_TO_LEFT": (int(width * .82), height // 2, int(width * .18), height // 2),
                "LEFT_TO_RIGHT": (int(width * .18), height // 2, int(width * .82), height // 2),
            }
            if direction not in points:
                raise ProviderError("Direção de swipe inválida")
            x1, y1, x2, y2 = points[direction]
            self._shell(device, f"input swipe {x1} {y1} {x2} {y2} 450")
            return ProviderResult("completed", target, "Swipe executado via ADB.", False)
        if task_type == "wait":
            return ProviderResult("completed", target, "Espera executada pelo worker.", False)
        raise ProviderError(f"Tipo de tarefa não suportado pelo redroid: {task_type}")

    def poll(self, external_task_id: str) -> ProviderResult:
        return ProviderResult("completed", external_task_id, "ADB é síncrono; sem polling pendente.", False)


def get_provider(name: str | None = None):
    mode = (name or os.getenv("DROIDPULSE_PROVIDER", "simulated")).strip().lower()
    if mode == "simulated":
        return SimulatedProvider()
    if mode == "vmos":
        return VMOSProvider()
    if mode == "redroid":
        return RedroidADBProvider()
    raise ProviderError(f"Provedor desconhecido: {mode}")
