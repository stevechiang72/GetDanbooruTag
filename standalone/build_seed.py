"""Make the standalone edition's seed database from a complete local Tag Database (ADR 0015).

Usage: .venv\\Scripts\\python.exe standalone\\build_seed.py [source.sqlite3] [target.sqlite3]

The source defaults to the full app's database in %LOCALAPPDATA%\\DanbooruTagExplorer and is only read.
Only the Tag Database tables are kept: no tag lists, mappings, presets, settings or caches, and API keys
are never in the database at all (they live in Windows Credential Manager).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.app.standalone import DATABASE_NAME, build_seed  # noqa: E402


def main() -> None:
    local = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    source = Path(sys.argv[1]) if len(sys.argv) > 1 else local / "DanbooruTagExplorer" / DATABASE_NAME
    target = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "build" / "standalone" / "seed" / DATABASE_NAME
    if not source.exists():
        sys.exit(f"找不到資料庫：{source}。請先用 start.cmd 讓本機 Tag 資料庫下載完成。")
    try:
        counts = build_seed(source, target)
    except ValueError:
        sys.exit("本機 Tag 資料庫還沒下載完成（或格式較舊）。請先用 start.cmd 讓它下載或更新完成。")
    size = target.stat().st_size / 1024 / 1024
    print(f"已產生 {target}（{size:.1f} MB）：{counts['tags']:,} 個 Tag，{counts['localizations']:,} 個中文名稱。")


if __name__ == "__main__":
    main()
