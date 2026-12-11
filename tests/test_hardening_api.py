import pytest
from fastapi.testclient import TestClient

from backend.app.routes import tag_list
from backend.app.errors import DuplicateListName
from backend.app.main import MemoryTagListStore, create_app
from backend.app.runtime import SqliteStore
from tests.png_helpers import comfy_prompt, make_png
from tests.fakes import EmptyGateway, NoopAiProvider


def build_client(**stores) -> TestClient:
    return TestClient(create_app(danbooru_gateway=EmptyGateway(), ai_provider=NoopAiProvider(), **stores))


def test_sqlite_reports_a_duplicate_list_name_as_a_domain_error(tmp_path):
    store = SqliteStore(tmp_path / "app.sqlite3")
    store.create_list("角色")

    with pytest.raises(DuplicateListName):
        store.create_list("角色")
    other = store.create_list("場景")
    with pytest.raises(DuplicateListName):
        store.rename_list(other, "角色")
    with pytest.raises(DuplicateListName):
        store.duplicate_list(other, "角色")
    assert [item["name"] for item in store.list_lists()] == ["預設", "角色", "場景"]  # nothing half-made


def test_a_name_collision_that_slips_past_the_check_is_a_conflict_not_a_server_error():
    class RacyStore(MemoryTagListStore):
        def create_list(self, name: str) -> int:
            raise DuplicateListName(name)

        def rename_list(self, list_id: int, name: str) -> None:
            raise DuplicateListName(name)

        def duplicate_list(self, list_id: int, name: str) -> int:
            raise DuplicateListName(name)

    client = build_client(tag_list_store=RacyStore())

    assert client.post("/api/tag-lists", json={"name": "角色"}).status_code == 409
    assert client.post("/api/tag-lists/1/duplicate", json={"name": "角色"}).status_code == 409
    assert client.put("/api/tag-lists/1", json={"name": "角色"}).status_code == 409


def test_image_import_requires_a_png_content_type():
    client = build_client()
    png = make_png({"prompt": comfy_prompt("1girl", "lowres")})

    for headers in ({"Content-Type": "text/plain"}, {"Content-Type": "application/json"}, {}):
        response = client.post("/api/tag-list/import-image", content=png, headers=headers)
        assert response.status_code == 415


def test_image_import_refuses_oversized_uploads_before_and_while_reading(monkeypatch):
    monkeypatch.setattr(tag_list, "IMAGE_IMPORT_LIMIT_BYTES", 100)
    client = build_client()
    headers = {"Content-Type": "image/png"}

    declared = client.post("/api/tag-list/import-image", content=b"x" * 500, headers=headers)
    streamed = client.post(
        "/api/tag-list/import-image", content=(b"x" * 60 for _ in range(5)), headers=headers
    )

    assert declared.status_code == 413
    assert streamed.status_code == 413
