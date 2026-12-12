"""A throwaway app for the browser tests in frontend/e2e (run by Playwright, not pytest).

Usage: python tests/e2e_server.py PORT [full]
Every start builds a new database in a temporary folder: the curated tags of every Tag Group, a few
Chinese names, and a complete-looking Tag Database state. Without "full" it is served by the standalone
app (ADR 0015); with "full" by the full edition's routes, with a scripted AI and example pictures
made here (see FULL_EDITION). Either way the tests never reach Danbooru or an AI and never touch
your own data.
"""

from __future__ import annotations

import shutil
import struct
import sys
import tempfile
import time
import zlib
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
# Every run's temporary folder starts with this, so later runs can find and remove old ones.
PREFIX = "danbooru-e2e-"
sys.path.insert(0, str(ROOT))

import uvicorn  # noqa: E402

from backend.app.errors import DanbooruUnavailable  # noqa: E402
from backend.app.lan import LanAccess  # noqa: E402
from backend.app.main import create_app, serve_frontend  # noqa: E402
from backend.app.memory import MemoryCredentialStore  # noqa: E402
from backend.app.sqlite_store import SqliteStore  # noqa: E402
from backend.app.standalone import NoDownloader, create_standalone_app  # noqa: E402
from backend.app.tag_database import CATALOG_FORMAT, AiGate, LocalTagGateway, TagDatabaseService  # noqa: E402
from backend.app.tag_groups import CATALOG  # noqa: E402


def seed(path: Path) -> None:
    store = SqliteStore(path)
    names = list(dict.fromkeys(tag for group in CATALOG.values() for tag, _ in group))
    store.save_catalog_tags(
        [{"name": name, "category": 0, "post_count": 100_000 - index * 10} for index, name in enumerate(names)],
        1,
    )
    store.save_catalog_other_names([("blue_hair", ["蓝色头发", "藍髮"])], 1)
    store.save_localizations(
        [{"name": name, "chinese_name": chinese} for group in CATALOG.values() for name, chinese in group],
        provider="strata",
        model="e2e",
    )
    store.set_catalog_state(
        {"generation": "1", "ready": "1", "last_synced_at": str(time.time()), "format": CATALOG_FORMAT}
    )


# What the full edition's fakes answer; frontend/e2e/full.e2e.ts relies on these.
FULL_EDITION = {
    # A search the Tag Database cannot answer goes to the AI; the made-up tag must be filtered out.
    "ai_query": "撐著傘走在雨中",
    "ai_candidates": ["umbrella", "not_a_real_tag"],
    # A scene description: two real tags and one the verification drops.
    "scene": ["long_hair", "smile", "made_up_scene_tag"],
    # Example pictures fail for this tag, as if Danbooru were down.
    "examples_down": "red_hair",
}


class ScriptedAi:
    """Answers the AI calls of the full edition with FULL_EDITION; never translates."""

    def infer_candidates(self, query: str) -> list[dict[str, Any]]:
        if query != FULL_EDITION["ai_query"]:
            return []
        return [{"name": name, "confidence": 0.9} for name in FULL_EDITION["ai_candidates"]]

    def infer_scene_tags(self, text: str) -> list[dict[str, Any]]:
        return [{"name": name, "confidence": 0.9} for name in FULL_EDITION["scene"]]

    def localize_tags(self, tags: list[str]) -> list[dict[str, Any]]:
        return []

    def check_connection(self) -> None:
        return None

    def forget_localization_misses(self, tags: list[str]) -> None:
        return None


def png(red: int, green: int, blue: int, size: int = 8) -> bytes:
    """A small one-colour PNG, standard library only."""
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    rows = b"".join(b"\x00" + bytes((red, green, blue)) * size for _ in range(size))
    header = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


class MadeUpExamples:
    """Three example pictures for every tag, except FULL_EDITION["examples_down"], which fails like Danbooru down."""

    pictures = [png(200, 60, 60), png(60, 160, 60), png(60, 60, 200)]

    def count(self, tag: str) -> int:
        if tag == FULL_EDITION["examples_down"]:
            raise DanbooruUnavailable("ConnectError")
        return len(self.pictures)

    def image(self, tag: str, index: int) -> tuple[bytes, str]:
        if not 0 <= index < self.count(tag):
            raise IndexError(index)
        return self.pictures[index], "image/png"


def create_full_app(database: Path):
    """The full edition's routes on the seeded database: local search, scripted AI, made-up examples."""
    store = SqliteStore(database)
    ai = ScriptedAi()
    # The worker never starts (create_app has no lifespan), so nothing is downloaded or translated.
    service = TagDatabaseService(store, NoDownloader(), ai, AiGate())
    app = create_app(
        danbooru_gateway=LocalTagGateway(store),
        ai_provider=ai,
        tag_database_service=service,
        tag_list_store=store,
        settings_store=store,
        credential_store=MemoryCredentialStore(),
        mapping_store=store,
        localization_store=store,
        category_store=store,
        preset_store=store,
        backup_store=store,
        personal_tag_store=store,
        example_images=MadeUpExamples(),
        lan_access=LanAccess(store, store),
    )
    serve_frontend(app, ROOT / "frontend" / "dist")
    return app


def remove_old_runs() -> None:
    # Playwright stops the server abruptly, so a run cannot clean up after itself; the next one does.
    for old in Path(tempfile.gettempdir()).glob(f"{PREFIX}*"):
        if old.is_dir() and time.time() - old.stat().st_mtime > 3600:
            shutil.rmtree(old, ignore_errors=True)


def main() -> None:
    port = int(sys.argv[1])
    remove_old_runs()
    folder = Path(tempfile.mkdtemp(prefix=PREFIX))
    database = folder / "danbooru_tag_explorer.sqlite3"
    seed(database)
    full = sys.argv[2:] == ["full"]
    app = create_full_app(database) if full else create_standalone_app(database, ROOT / "frontend" / "dist")
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    main()
