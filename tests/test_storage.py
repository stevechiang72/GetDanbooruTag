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
            ("pupils", "瞳孔", "眼睛中央的開口。", "strata", "qwen3.8-flash-next-coder-iq1_m"),
        )

    store = SqliteStore(database)
    store.save_localizations(
        [{"name": "blue_pupils", "chinese_name": "藍色瞳孔", "description": "藍色的瞳孔。"}],
        provider="strata",
        model="qwen3.8-flash-next-coder-iq1_m",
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

    monkeypatch.setattr("backend.app.sqlite_store.sqlite3.connect", tracking_connect)
    store = SqliteStore(tmp_path / "app.sqlite3")
    store.update({"strata_model": "other"})
    store.replace_tags(["blue_eyes"])

    assert store.get_tags() == ["blue_eyes"]
    assert opened and len(closed) == len(opened)


def test_sqlite_store_migrates_ollama_settings_to_strata(tmp_path):
    database = tmp_path / "app.sqlite3"
    with sqlite3.connect(database) as connection:
        connection.execute("CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        connection.executemany(
            "INSERT INTO settings(key, value) VALUES (?, ?)",
            [
                ("inference_provider", "ollama"),
                ("ollama_model", "translategemma:4b"),
                ("ollama_endpoint", "http://127.0.0.1:11434"),
                ("gemini_model", "gemini-2.5-pro"),
            ],
        )

    settings = SqliteStore(database).get()

    assert settings["inference_provider"] == "strata"
    assert settings["strata_endpoint"] == "http://127.0.0.1:8080"
    assert settings["gemini_model"] == "gemini-2.5-pro"
    assert "ollama_model" not in settings and "ollama_endpoint" not in settings


def test_schema_version_is_recorded_and_existing_unversioned_databases_are_adopted(tmp_path):
    database = tmp_path / "app.sqlite3"
    first = SqliteStore(database)
    first.add_tag("blue_hair")
    with sqlite3.connect(database) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == len(SqliteStore.MIGRATIONS)
        connection.execute("PRAGMA user_version = 0")

    reopened = SqliteStore(database)

    assert reopened.get_tags() == ["blue_hair"]
    with sqlite3.connect(database) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == len(SqliteStore.MIGRATIONS)
        assert connection.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
