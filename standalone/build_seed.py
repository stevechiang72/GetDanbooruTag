"""Make the standalone edition's seed database from a complete local Tag Database (ADR 0015).

Usage: .venv\\Scripts\\python.exe standalone\\build_seed.py [--allow-old-data] [source.sqlite3] [target.sqlite3]

It stops when the Tag data is older than the full app's own 7-day update, unless --allow-old-data is
given, and writes the release notes' section about the data beside the seed (release-notes-data.md).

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

from backend.app.standalone import DATABASE_NAME, build_seed, data_release_notes, seed_report  # noqa: E402

NOTES_NAME = "release-notes-data.md"


def main() -> None:
    arguments = sys.argv[1:]
    allow_old = "--allow-old-data" in arguments
    paths = [argument for argument in arguments if argument != "--allow-old-data"]
    local = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    source = Path(paths[0]) if paths else local / "DanbooruTagExplorer" / DATABASE_NAME
    target = Path(paths[1]) if len(paths) > 1 else ROOT / "build" / "standalone" / "seed" / DATABASE_NAME
    if not source.exists():
        sys.exit(f"找不到資料庫：{source}。請先用 start.cmd 讓本機 Tag 資料庫下載完成。")
    try:
        counts = build_seed(source, target)
    except ValueError:
        sys.exit("本機 Tag 資料庫還沒下載完成（或格式較舊）。請先用 start.cmd 讓它下載或更新完成。")
    size = target.stat().st_size / 1024 / 1024
    print(f"已產生 {target}（{size:.1f} MB）：{counts['tags']:,} 個 Tag，{counts['localizations']:,} 個中文名稱。")
    report = seed_report(target)
    print(f"Tag 資料日期：{report['date']}（{report['age_days']} 天前）。")
    if report["stale"] and not allow_old:
        sys.exit(
            f"Tag 資料已經 {report['age_days']} 天了，超過完整版自動更新的 {report['max_age_days']} 天。"
            "請先開啟 start.cmd，在設定的 Tag 資料庫按「立即更新」並等它完成；"
            "確定要用舊資料打包，請改用 build_standalone.cmd --allow-old-data。"
        )
    notes = target.parent.parent / NOTES_NAME
    notes.write_text(data_release_notes(report), encoding="utf-8")
    print(f"發布說明的資料段落：{notes}")


if __name__ == "__main__":
    main()
