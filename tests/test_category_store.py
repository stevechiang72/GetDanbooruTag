from backend.app.runtime import SqliteStore


def test_sqlite_category_cache_persists_and_overwrites(tmp_path):
    database = tmp_path / "app.sqlite3"
    store = SqliteStore(database)

    assert store.get_categories([]) == {}
    assert store.get_categories(["ganyu"]) == {}

    store.save_categories({"ganyu": "character", "solo": "general"})
    store.save_categories({"solo": "meta"})

    reopened = SqliteStore(database)
    assert reopened.get_categories(["ganyu", "solo", "missing"]) == {"ganyu": "character", "solo": "meta"}
