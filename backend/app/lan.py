"""Local network access (ADR 0024): a pairing code turns a device into a paired device, a guard enforces it.

Off by default. When the user turns it on and restarts, the server listens on every interface, but
only a device that entered the one-time pairing code (and holds the cookie it was given) may use the
API, and the settings, keys, backup and the tag database controls stay on this machine.
"""

from __future__ import annotations

import hashlib
import ipaddress
import secrets
import socket
import threading
import time
from collections.abc import Callable, Sequence
from contextvars import ContextVar
from typing import Any, Literal

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from .protocols import LanDeviceStore, SettingsStore

COOKIE_NAME = "lan_token"
SETTING_KEY = "lan_enabled"
PAIRING_SECONDS = 300
MAX_PAIRING_ATTEMPTS = 5
MAX_DEVICE_NAME = 40
# A device's last-used time is written at most this often, so browsing does not write to the database.
TOUCH_SECONDS = 60
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost"})
SAFE_METHODS = ("GET", "HEAD")
# Open to a device that has not paired: the page and these two questions, nothing else.
OPEN_PATHS = frozenset({"/api/lan/session", "/api/lan/pair"})
# Never answered to a paired device: these configure the app, hold the keys or the user's data in bulk.
LOCAL_ONLY_PREFIXES = ("/api/lan", "/api/credentials", "/api/backup")
LOCAL_ONLY_WRITES = ("/api/settings", "/api/tag-database")

Access = Literal["open", "paired", "local"]


# True while a request from another machine is being answered. The routes then act like the offline
# edition for AI: a paired device must not spend the user's AI keys or quota (ADR 0024).
remote_request: ContextVar[bool] = ContextVar("remote_request", default=False)


def is_loopback(address: str) -> bool:
    try:
        return ipaddress.ip_address(address).is_loopback
    except ValueError:
        return False


def request_token(request: Request) -> str | None:
    """The pairing token: the browser's cookie, or `Authorization: Bearer` for a program such as the ComfyUI node."""
    header = request.headers.get("authorization", "")
    if header[:7].lower() == "bearer ":
        return header[7:].strip()
    return request.cookies.get(COOKIE_NAME)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def lan_addresses() -> list[str]:
    """This machine's private IPv4 addresses, the ones another device on the network can reach."""
    found: set[str] = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            found.add(str(info[4][0]))
    except OSError:
        pass
    try:
        # Connecting a UDP socket sends nothing; it only makes the OS choose the outgoing interface.
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("10.255.255.255", 1))
            found.add(str(probe.getsockname()[0]))
    except OSError:
        pass
    return sorted(address for address in found if ipaddress.ip_address(address).is_private and not is_loopback(address))


class LanAccess:
    """The on/off setting, the one pending pairing code, and the paired devices."""

    def __init__(
        self, settings: SettingsStore, devices: LanDeviceStore, *, clock: Callable[[], float] = time.time
    ) -> None:
        self._settings = settings
        self._devices = devices
        self._clock = clock
        self._code: str | None = None
        self._expires = 0.0
        self._failures = 0
        # Routes run in a thread pool: the code, its attempts and the touch times change together.
        self._lock = threading.Lock()
        self._touched: dict[str, float] = {}

    def enabled(self) -> bool:
        return self._settings.get().get(SETTING_KEY) == "1"

    def set_enabled(self, value: bool) -> None:
        self._settings.update({SETTING_KEY: "1" if value else "0"})
        if not value:
            with self._lock:
                self._code = None

    def start_pairing(self) -> tuple[str, int]:
        with self._lock:
            self._code = f"{secrets.randbelow(10**8):08d}"
            self._expires = self._clock() + PAIRING_SECONDS
            self._failures = 0
            return self._code, PAIRING_SECONDS

    def pair(self, code: str, name: str) -> str | None:
        """The new device's token when the code is the pending one, else None. Five misses cancel the code."""
        with self._lock:
            if self._code is None or self._clock() > self._expires:
                self._code = None
                return None
            if not secrets.compare_digest(code.strip(), self._code):
                self._failures += 1
                if self._failures >= MAX_PAIRING_ATTEMPTS:
                    self._code = None
                return None
            self._code = None
        token = secrets.token_urlsafe(32)
        self._devices.add_lan_device(name.strip()[:MAX_DEVICE_NAME] or "未命名裝置", hash_token(token), self._clock())
        return token

    def is_paired(self, token: str | None) -> bool:
        if not token:
            return False
        hashed = hash_token(token)
        if not self._devices.has_lan_device(hashed):
            return False
        now = self._clock()
        with self._lock:
            due = now - self._touched.get(hashed, 0.0) >= TOUCH_SECONDS
            if due:
                self._touched[hashed] = now
        if due:
            self._devices.touch_lan_device(hashed, now)
        return True

    def devices(self) -> list[dict[str, Any]]:
        return self._devices.list_lan_devices()

    def revoke(self, device_id: int) -> bool:
        return self._devices.remove_lan_device(device_id)


def host_name(scope: Scope) -> str:
    """The Host header without its port (and without brackets for an IPv6 literal)."""
    for key, value in scope["headers"]:
        if key == b"host":
            host = value.decode("latin-1")
            return host[1 : host.index("]")] if host.startswith("[") else host.rsplit(":", 1)[0]
    return ""


def is_private_literal(host: str) -> bool:
    """Only an address typed as an IP, never a name: a name could be a DNS-rebinding page's."""
    try:
        return ipaddress.ip_address(host).is_private
    except ValueError:
        return False


def access_for(method: str, path: str) -> Access:
    """What a request from another machine needs: nothing, a pairing, or to come from this machine."""
    if method in SAFE_METHODS and (path == "/" or path.startswith("/assets/")):
        return "open"
    if path in OPEN_PATHS:
        return "open"
    if path.startswith(LOCAL_ONLY_PREFIXES):
        return "local"
    if method not in SAFE_METHODS and path.startswith(LOCAL_ONLY_WRITES):
        return "local"
    return "paired"


def client_is_local(client: Sequence[Any] | None) -> bool:
    """The ASGI scope's client, (address, port): this machine?"""
    return client is not None and len(client) > 0 and is_loopback(str(client[0]))


def is_cross_origin(request: Request) -> bool:
    """A write whose Origin is not the address it was sent to: a web page of another site (browsers always send Origin)."""
    origin = request.headers.get("origin")
    return (
        request.method not in SAFE_METHODS
        and bool(origin)
        and (origin or "").split("://", 1)[-1] != request.headers.get("host")
    )


class LanGuard:
    """Pure ASGI middleware: this machine as before, everything else only when paired."""

    def __init__(self, app: ASGIApp, lan: LanAccess | None = None) -> None:
        self.app = app
        self.lan = lan

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        host = host_name(scope)
        remote = not client_is_local(scope.get("client"))
        denial = self.deny_remote(scope, host) if remote else self.deny_loopback(scope, host)
        if denial is None:
            marker = remote_request.set(remote)
            try:
                await self.app(scope, receive, send)
            finally:
                remote_request.reset(marker)
        elif scope["type"] == "http":
            await denial(scope, receive, send)
        else:
            await send({"type": "websocket.close", "code": 1008})

    @staticmethod
    def deny_loopback(scope: Scope, host: str) -> JSONResponse | None:
        # Rejecting any other Host blocks DNS-rebinding from web pages (ADR 0002); a write from another
        # site's page is refused too, so it cannot, say, replace the pending pairing code.
        if host not in LOOPBACK_HOSTS:
            return JSONResponse({"detail": "Invalid host header"}, status_code=400)
        if scope["type"] == "http" and is_cross_origin(Request(scope)):
            return JSONResponse({"detail": "來源不符。"}, status_code=403)
        return None

    def deny_remote(self, scope: Scope, host: str) -> JSONResponse | None:
        if self.lan is None or not self.lan.enabled():
            return JSONResponse({"detail": "區域網路連線未開啟。"}, status_code=403)
        if not is_private_literal(host):
            return JSONResponse({"detail": "請用 IP 位址連線。"}, status_code=400)
        request = Request(scope)
        access = access_for(request.method, request.url.path)
        if access == "open":
            return None
        if not self.lan.is_paired(request_token(request)):
            return JSONResponse({"detail": "此裝置尚未配對。"}, status_code=401)
        if access == "local":
            return JSONResponse({"detail": "這項設定只能在執行程式的電腦上操作。"}, status_code=403)
        if is_cross_origin(request):
            return JSONResponse({"detail": "來源不符。"}, status_code=403)
        return None
