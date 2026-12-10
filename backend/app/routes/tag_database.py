"""The local Tag Database: status, manual update, and pausing or resuming the background translation (ADR 0011)."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from ..tag_database import TagDatabaseService


class TranslationRequest(BaseModel):
    action: Literal["pause", "resume"]


def register(app: FastAPI, *, service: TagDatabaseService | None, standalone: bool = False) -> None:
    def status() -> dict[str, Any]:
        # Apps built without the service (tests, older setups) simply search online.
        current = service.status() if service else {"available": False, "ready": False}
        return {**current, "standalone": standalone}

    def fixed_snapshot() -> None:
        # The standalone edition ships one snapshot and never downloads or translates (ADR 0015).
        if standalone:
            raise HTTPException(status_code=409, detail="離線版的 Tag 資料庫是固定的，不會更新或翻譯。")

    @app.get("/api/tag-database")
    def get_status() -> dict[str, Any]:
        return status()

    @app.post("/api/tag-database/sync")
    def request_sync() -> dict[str, Any]:
        fixed_snapshot()
        if service:
            service.request_sync()
        return status()

    @app.post("/api/tag-database/translation")
    def control_translation(request: TranslationRequest) -> dict[str, Any]:
        fixed_snapshot()
        if service:
            if request.action == "pause":
                service.pause_translation()
            else:
                service.resume_translation()
        return status()
