import sqlite3

from backend.app.runtime import SqliteStore


def test_sqlite_localization_cache_persists_and_migrates_legacy_rows(tmp_path):
    database = tmp_path / "app.sqlite3"
    with sqlite3.connect(database) as connection:
        connection.execute(
            """
            CREATE TABLE tag_localization (
                tag TEXT PRIMARY KEY,
                chinese_name TEXT NOT NULL,
                description TEXT NOT NULL,
                provider TEXT NOT NULL,
                model TEXT NOT NULL,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        connection.execute(
            "INSERT INTO tag_localization(tag, chinese_name, description, provider, model) VALUES (?, ?, ?, ?, ?)",
            ("pupils", "瞳孔", "眼睛中央的開口。", "ollama", "translategemma:4b"),
        )

    store = SqliteStore(database)
    store.save_localizations(
        [{"name": "blue_pupils", "chinese_name": "藍色瞳孔", "description": "藍色的瞳孔。"}],
        provider="ollama",
        model="translategemma:4b",
    )

    assert store.get_localizations(["pupils", "blue_pupils"]) == {
        "pupils": {"chinese_name": "瞳孔", "description": "眼睛中央的開口。"},
        "blue_pupils": {"chinese_name": "藍色瞳孔", "description": "藍色的瞳孔。"},
    }


def test_sqlite_store_closes_every_connection(tmp_path, monkeypatch):
    opened: list[sqlite3.Connection] = []
    closed: list[sqlite3.Connection] = []
    real_connect = sqlite3.connect

    class TrackingConnection(sqlite3.Connection):
        def close(self) -> None:
            closed.append(self)
            super().close()

    def tracking_connect(*args, **kwargs):
        connection = real_connect(*args, factory=TrackingConnection, **kwargs)
        opened.append(connection)
        return connection

    monkeypatch.setattr("backend.app.runtime.sqlite3.connect", tracking_connect)
    store = SqliteStore(tmp_path / "app.sqlite3")
    store.update({"ollama_model": "other"})
    store.replace_tags(["blue_eyes"])

    assert store.get_tags() == ["blue_eyes"]
    assert opened and len(closed) == len(opened)
