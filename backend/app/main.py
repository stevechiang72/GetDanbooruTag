"""Application assembly: wires the stores and gateways into the route modules.

The route modules live in routes/, the request/response bodies in models.py and the collaborator
interfaces in protocols.py. Names the tests import from here are re-exported below.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .constants import DEFAULT_TAG_LIST_NAME  # noqa: F401
from .exporter import ListExporter
from .memory import (  # noqa: F401
    MemoryCategoryStore,
    MemoryCredentialStore,
    MemoryLocalizationStore,
    MemoryMappingStore,
    MemoryPresetStore,
    MemorySettingsStore,
    MemoryTagListStore,
)
from .protocols import (  # noqa: F401
    AiProvider,
    BackupStore,
    CategoryStore,
    CredentialStore,
    LocalizationStore,
    MappingStore,
    PresetStore,
    SettingsStore,
    TagGateway,
    TagListStore,
)
from .routes import prompts, search, settings, tag_list, tag_lists


def create_app(
    *,
    danbooru_gateway: TagGateway,
    ai_provider: AiProvider,
    tag_list_store: TagListStore | None = None,
    settings_store: SettingsStore | None = None,
    credential_store: CredentialStore | None = None,
    mapping_store: MappingStore | None = None,
    localization_store: LocalizationStore | None = None,
    category_store: CategoryStore | None = None,
    preset_store: PresetStore | None = None,
    backup_store: BackupStore | None = None,
) -> FastAPI:
    app = FastAPI(title="Danbooru Tag Explorer")
    tag_list_store = tag_list_store or MemoryTagListStore()
    settings_store = settings_store or MemorySettingsStore()
    credential_store = credential_store or MemoryCredentialStore()
    mapping_store = mapping_store or MemoryMappingStore()
    localization_store = localization_store or MemoryLocalizationStore()
    category_store = category_store or MemoryCategoryStore()
    preset_store = preset_store or MemoryPresetStore()
    exporter = ListExporter(danbooru_gateway, category_store, tag_list_store)

    search.register(
        app,
        danbooru_gateway=danbooru_gateway,
        ai_provider=ai_provider,
        mapping_store=mapping_store,
        localization_store=localization_store,
        settings_store=settings_store,
    )
    tag_list.register(app, tag_list_store=tag_list_store, exporter=exporter)
    tag_lists.register(app, tag_list_store=tag_list_store, exporter=exporter)
    prompts.register(app, tag_list_store=tag_list_store, preset_store=preset_store, exporter=exporter)
    settings.register(
        app,
        ai_provider=ai_provider,
        settings_store=settings_store,
        credential_store=credential_store,
        backup_store=backup_store,
    )
    return app


def create_default_app() -> FastAPI:
    from .runtime import (
        CachingAiProvider,
        CachingGateway,
        ConfiguredAiProvider,
        DanbooruGateway,
        SqliteStore,
        WindowsCredentialStore,
    )

    store = SqliteStore()
    credentials = WindowsCredentialStore()
    app = create_app(
        danbooru_gateway=CachingGateway(DanbooruGateway(), stats_store=store),
        ai_provider=CachingAiProvider(ConfiguredAiProvider(store, credentials), store),
        tag_list_store=store,
        settings_store=store,
        credential_store=credentials,
        mapping_store=store,
        localization_store=store,
        category_store=store,
        preset_store=store,
        backup_store=store,
    )
    # Reject requests whose Host is not this machine, which blocks DNS-rebinding from web pages.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
    frontend_dir = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if frontend_dir.exists():
        app.mount("/assets", StaticFiles(directory=frontend_dir / "assets"), name="assets")

        @app.get("/", include_in_schema=False)
        def index() -> FileResponse:
            return FileResponse(frontend_dir / "index.html")
    else:

        @app.get("/", include_in_schema=False)
        def unbuilt_index() -> dict[str, str]:
            return {"message": "前端尚未建置。請先執行 npm run build。"}
    return app
