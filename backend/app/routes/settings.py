"""Settings, credentials, connection test and Personal Data Backup."""

from __future__ import annotations

import logging

from fastapi import FastAPI, HTTPException

from ..constants import DEFAULT_OPENROUTER_MODEL, PROVIDER_NAMES
from ..http_helpers import selected_provider
from ..models import (
    BackupResponse,
    ConnectionTestResponse,
    CredentialRequest,
    CredentialStatusResponse,
    RestoreRequest,
    RestoreResponse,
    SettingsRequest,
    SettingsResponse,
)
from ..protocols import AiProvider, BackupStore, CredentialStore, SettingsStore

logger = logging.getLogger(__name__)


def register(
    app: FastAPI,
    *,
    ai_provider: AiProvider,
    settings_store: SettingsStore,
    credential_store: CredentialStore,
    backup_store: BackupStore | None,
    standalone: bool = False,
) -> None:
    def no_ai_in_standalone() -> None:
        # The standalone edition has no AI provider and never stores keys (ADR 0015).
        if standalone:
            raise HTTPException(status_code=409, detail="離線版沒有 AI 功能，也不會儲存任何 API Key。")

    def settings_response() -> SettingsResponse:
        settings = settings_store.get()
        return SettingsResponse(
            inference_provider=selected_provider(settings_store)[0],
            strata_model=settings["strata_model"],
            strata_endpoint=settings.get("strata_endpoint", "http://127.0.0.1:8080"),
            gemini_model=settings.get("gemini_model", "gemini-2.5-flash"),
            openrouter_model=settings.get("openrouter_model", DEFAULT_OPENROUTER_MODEL),
            danbooru_credentials_configured=credential_store.is_configured("danbooru_api_key"),
            gemini_credentials_configured=credential_store.is_configured("gemini_api_key"),
            openrouter_credentials_configured=credential_store.is_configured("openrouter_api_key"),
        )

    def require_backup_store() -> BackupStore:
        if backup_store is None:
            raise HTTPException(status_code=501, detail="目前的資料庫不支援備份。")
        return backup_store

    @app.get("/api/backup", response_model=BackupResponse)
    def export_backup() -> BackupResponse:
        return BackupResponse(data=require_backup_store().export_backup())

    @app.post("/api/backup/restore", response_model=RestoreResponse)
    def restore_backup(request: RestoreRequest) -> RestoreResponse:
        """Merge a backup file in. Add-only: existing data wins on conflict, settings and secrets are untouched."""
        store = require_backup_store()
        try:
            summary = store.restore_backup(request.data, apply=request.apply)
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from None
        return RestoreResponse(applied=request.apply, **summary)

    @app.get("/api/settings", response_model=SettingsResponse)
    def get_settings() -> SettingsResponse:
        return settings_response()

    @app.put("/api/settings", response_model=SettingsResponse)
    def update_settings(request: SettingsRequest) -> SettingsResponse:
        settings_store.update(request.model_dump())
        return settings_response()

    @app.post("/api/settings/test", response_model=ConnectionTestResponse)
    def test_ai_connection() -> ConnectionTestResponse:
        """Check the saved settings against the selected provider, so a typo shows up before the first search."""
        no_ai_in_standalone()
        provider, _ = selected_provider(settings_store)
        name = PROVIDER_NAMES[provider]
        try:
            ai_provider.check_connection()
        except Exception as error:
            logger.error("Selected AI provider failed the connection test: %s", type(error).__name__)
            return ConnectionTestResponse(ok=False, message=f"無法連線至 {name}；請檢查位址、模型與 API Key 設定。")
        return ConnectionTestResponse(ok=True, message=f"已連線至 {name}。")

    @app.put("/api/credentials/gemini", response_model=CredentialStatusResponse)
    def set_gemini_credential(request: CredentialRequest) -> CredentialStatusResponse:
        no_ai_in_standalone()
        credential_store.set("gemini_api_key", request.api_key)
        return CredentialStatusResponse(configured=True)

    @app.put("/api/credentials/openrouter", response_model=CredentialStatusResponse)
    def set_openrouter_credential(request: CredentialRequest) -> CredentialStatusResponse:
        no_ai_in_standalone()
        credential_store.set("openrouter_api_key", request.api_key)
        return CredentialStatusResponse(configured=True)

    @app.put("/api/credentials/danbooru", response_model=CredentialStatusResponse)
    def set_danbooru_credential(request: CredentialRequest) -> CredentialStatusResponse:
        no_ai_in_standalone()
        credential_store.set("danbooru_api_key", request.api_key)
        return CredentialStatusResponse(configured=True)
