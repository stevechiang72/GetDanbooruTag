"""Application assembly: wires the stores and gateways into the route modules.

The route modules live in routes/, the request/response bodies in models.py and the collaborator
interfaces in protocols.py. Names the tests import from here are re-exported below.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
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
    MemoryPersonalTagStore,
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
    PersonalTagStore,
    PresetStore,
    SettingsStore,
    ExampleImages,
    TagGateway,
    TagListStore,
)
from .routes import examples, prompts, search, settings, tag_database, tag_list, tag_lists
from .tag_database import AiGate, GatedAiProvider, LocalTagGateway, SwitchingGateway, TagDatabaseService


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
    personal_tag_store: PersonalTagStore | None = None,
    tag_database_service: TagDatabaseService | None = None,
    example_images: ExampleImages | None = None,
    standalone: bool = False,
) -> FastAPI:
    """standalone builds the offline edition's routes (ADR 0015): no AI, no keys, no downloads."""
    app = FastAPI(title="Danbooru Tag Explorer")
    tag_list_store = tag_list_store or MemoryTagListStore()
    settings_store = settings_store or MemorySettingsStore()
    credential_store = credential_store or MemoryCredentialStore()
    mapping_store = mapping_store or MemoryMappingStore()
    localization_store = localization_store or MemoryLocalizationStore()
    category_store = category_store or MemoryCategoryStore()
    preset_store = preset_store or MemoryPresetStore()
    personal_tag_store = personal_tag_store or MemoryPersonalTagStore()
    exporter = ListExporter(danbooru_gateway, category_store, tag_list_store)

    search.register(
        app,
        danbooru_gateway=danbooru_gateway,
        ai_provider=ai_provider,
        mapping_store=mapping_store,
        localization_store=localization_store,
        settings_store=settings_store,
        similar_tags=tag_database_service.similar_tags if tag_database_service else None,
        tag_browser=tag_database_service,
        personal_tags=personal_tag_store,
        allow_ai=not standalone,
    )
    tag_list.register(
        app,
        tag_list_store=tag_list_store,
        exporter=exporter,
        localization_store=localization_store,
        personal_tags=personal_tag_store,
        danbooru_gateway=danbooru_gateway,
        mapping_store=mapping_store,
        resolve_terms=tag_database_service.resolve_terms if tag_database_service else None,
    )
    tag_lists.register(app, tag_list_store=tag_list_store, exporter=exporter)
    prompts.register(app, tag_list_store=tag_list_store, preset_store=preset_store, exporter=exporter)
    tag_database.register(app, service=tag_database_service, standalone=standalone)
    examples.register(app, example_images=None if standalone else example_images)
    settings.register(
        app,
        ai_provider=ai_provider,
        settings_store=settings_store,
        credential_store=credential_store,
        backup_store=backup_store,
        standalone=standalone,
    )
    return app


def create_default_app() -> FastAPI:
    from .runtime import (
        CachingAiProvider,
        CachingGateway,
        ConfiguredAiProvider,
        DanbooruDownloader,
        DanbooruGateway,
        SqliteStore,
        WindowsCredentialStore,
    )
    from .tag_examples import TagExamples

    def catalog_post_count(store: SqliteStore, tag: str) -> int | None:
        # The local Tag Database's count picks how example pictures are searched (ADR 0022).
        found = store.lookup_catalog([tag])
        return int(found[0]["post_count"]) if found else None

    store = SqliteStore()
    credentials = WindowsCredentialStore()
    ai = CachingAiProvider(ConfiguredAiProvider(store, credentials), store)
    gate = AiGate()
    # Searches go to the local Tag Database once its first complete download has finished (ADR 0011).
    service = TagDatabaseService(store, DanbooruDownloader(), ai, gate)
    gateway = SwitchingGateway(
        LocalTagGateway(store), CachingGateway(DanbooruGateway(), stats_store=store), service.is_ready
    )
    app = create_app(
        danbooru_gateway=gateway,
        ai_provider=GatedAiProvider(ai, gate),
        tag_database_service=service,
        tag_list_store=store,
        settings_store=store,
        credential_store=credentials,
        mapping_store=store,
        localization_store=store,
        category_store=store,
        preset_store=store,
        backup_store=store,
        personal_tag_store=store,
        example_images=TagExamples(post_count=lambda tag: catalog_post_count(store, tag), saved=store),
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        # The background worker runs only in the real app, never in apps built by tests.
        service.start()
        try:
            yield
        finally:
            service.stop()

    app.router.lifespan_context = lifespan
    serve_frontend(app, Path(__file__).resolve().parents[2] / "frontend" / "dist")
    return app


def serve_frontend(app: FastAPI, frontend_dir: Path) -> None:
    """Serve the built UI and accept only requests addressed to this machine."""
    # Reject requests whose Host is not this machine, which blocks DNS-rebinding from web pages.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
    if frontend_dir.exists():
        app.mount("/assets", StaticFiles(directory=frontend_dir / "assets"), name="assets")

        @app.get("/", include_in_schema=False)
        def index() -> FileResponse:
            return FileResponse(frontend_dir / "index.html")
    else:

        @app.get("/", include_in_schema=False)
        def unbuilt_index() -> dict[str, str]:
            return {"message": "前端尚未建置。請先執行 npm run build。"}
