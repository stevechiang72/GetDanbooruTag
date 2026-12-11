"""A throwaway offline app for the browser tests in frontend/e2e (run by Playwright, not pytest).

Usage: python tests/e2e_server.py PORT
Every start builds a new database in a temporary folder: the curated tags of every Tag Group, a few
Chinese names, and a complete-looking Tag Database state, served by the standalone app (ADR 0015),
so the tests never reach Danbooru or an AI and never touch your own data.
"""

from __future__ import annotations

import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Every run's temporary folder starts with this, so later runs can find and remove old ones.
PREFIX = "danbooru-e2e-"
sys.path.insert(0, str(ROOT))

import uvicorn  # noqa: E402

from backend.app.sqlite_store import SqliteStore  # noqa: E402
from backend.app.standalone import create_standalone_app  # noqa: E402
from backend.app.tag_database import CATALOG_FORMAT  # noqa: E402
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
    app = create_standalone_app(database, ROOT / "frontend" / "dist")
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    main()
