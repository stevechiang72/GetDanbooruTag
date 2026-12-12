"""Local network access: who may connect, the pairing code, and the paired devices (ADR 0024).

Everything here except /session and /pair is refused to other machines by LanGuard.
"""

from __future__ import annotations

import os

from fastapi import FastAPI, HTTPException, Request, Response
from pydantic import BaseModel, Field

from ..lan import COOKIE_NAME, LanAccess, is_loopback, lan_addresses, request_token

LISTENING_ENV = "DANBOORU_LAN_LISTENING"


class LanEnabledRequest(BaseModel):
    enabled: bool


class PairRequest(BaseModel):
    code: str = Field(max_length=20)
    name: str = Field(default="", max_length=100)
    # A program (the ComfyUI node) cannot keep a cookie: it asks for the token in the answer instead.
    return_token: bool = False


def register(app: FastAPI, *, lan: LanAccess) -> None:
    @app.get("/api/lan/session")
    def session(request: Request) -> dict[str, bool]:
        """Whether this request comes from the machine running the app, and whether it may use the API."""
        local = request.client is not None and is_loopback(request.client.host)
        return {"local": local, "paired": local or lan.is_paired(request_token(request))}

    @app.post("/api/lan/pair")
    def pair(request: PairRequest, response: Response) -> dict[str, object]:
        token = lan.pair(request.code, request.name)
        if token is None:
            raise HTTPException(status_code=403, detail="配對碼不正確或已失效，請在電腦上重新產生。")
        if request.return_token:
            return {"paired": True, "token": token}
        response.set_cookie(
            COOKIE_NAME, token, max_age=60 * 60 * 24 * 365, httponly=True, samesite="strict", path="/"
        )
        return {"paired": True}

    def overview(request: Request) -> dict[str, object]:
        port = request.url.port or 80
        return {
            "enabled": lan.enabled(),
            # The server binds the network interfaces only at start, so a change waits for a restart.
            "listening": os.environ.get(LISTENING_ENV) == "1",
            "urls": [f"http://{address}:{port}" for address in lan_addresses()],
            "devices": lan.devices(),
        }

    @app.get("/api/lan")
    def get_lan(request: Request) -> dict[str, object]:
        return overview(request)

    @app.put("/api/lan")
    def set_lan(body: LanEnabledRequest, request: Request) -> dict[str, object]:
        lan.set_enabled(body.enabled)
        return overview(request)

    @app.post("/api/lan/pairing")
    def start_pairing() -> dict[str, object]:
        if not lan.enabled():
            raise HTTPException(status_code=409, detail="請先開啟區域網路連線。")
        code, seconds = lan.start_pairing()
        return {"code": code, "expires_in": seconds}

    @app.delete("/api/lan/devices/{device_id}")
    def remove_device(device_id: int, request: Request) -> dict[str, object]:
        if not lan.revoke(device_id):
            raise HTTPException(status_code=404, detail="找不到這個裝置。")
        return overview(request)
