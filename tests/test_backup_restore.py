import copy

import pytest
from fastapi.testclient import TestClient

from backend.app import backup, main
from backend.app.main import create_app, create_default_app
from backend.app.runtime import SqliteStore
from tests.fakes import EmptyGateway, NoopAiProvider


def build(tmp_path, name: str = "app.sqlite3"):
    store = SqliteStore(tmp_path / name)
    client = TestClient(
        create_app(
            danbooru_gateway=EmptyGateway(),
            ai_provider=NoopAiProvider(),
            tag_list_store=store,
            settings_store=store,
            mapping_store=store,
            preset_store=store,
            backup_store=store,
        )
    )
    return store, client


def fill(store: SqliteStore) -> None:
    store.add_tag("1girl")
    store.add_tag("blue_hair")
    store.add_tag("lowres", "negative")
    store.set_weights({"blue_hair": 1.3})
    store.set_mapping("藍髮", "blue_hair")
    store.save_preset("ComfyUI", {"prefix": "best quality", "group": True})
    store.save_lora_preset("我的角色", "sks, <lora:my_char:0.8>")
    store.create_list("場景")
    store.add_tag("classroom")


def test_round_trip_into_a_fresh_database_restores_everything_but_settings(tmp_path):
    source, source_client = build(tmp_path, "source.sqlite3")
    fill(source)
    source.update({"strata_model": "custom-model"})
    exported = source_client.get("/api/backup").json()["data"]

    fresh, fresh_client = build(tmp_path, "fresh.sqlite3")
    preview = fresh_client.post("/api/backup/restore", json={"data": exported}).json()
    assert preview["applied"] is False
    assert fresh.get_mapping("藍髮") is None
    assert [item["name"] for item in fresh.list_lists()] == ["預設"]

    applied = fresh_client.post("/api/backup/restore", json={"data": exported, "apply": True}).json()

    assert applied["applied"] is True
    assert applied["added"]["mappings"] == ["藍髮"]
    assert applied["added"]["prompt_presets"] == ["ComfyUI"]
    assert applied["added"]["lora_presets"] == ["我的角色"]
    assert fresh.list_lora_presets() == {"我的角色": "sks, <lora:my_char:0.8>"}
    # The fresh database's empty "預設" list is filled rather than reported as a conflict.
    assert applied["added"]["tag_lists"] == ["預設", "場景"]
    assert applied["conflicts"]["tag_lists"] == []
    assert fresh.get_mapping("藍髮") == "blue_hair"
    assert fresh.list_presets()["ComfyUI"] == {"prefix": "best quality", "group": True}
    assert fresh.get()["strata_model"] != "custom-model"
    scene = next(item for item in fresh.list_lists() if item["name"] == "場景")
    assert fresh.get_tags_of(scene["id"]) == ["classroom"]
    assert fresh.get_tags() == ["1girl", "blue_hair"]
    assert fresh.get_tags("negative") == ["lowres"]
    assert fresh.get_weights() == {"blue_hair": 1.3}
    assert len(fresh.list_lists()) == 2


def test_restore_into_the_same_database_changes_nothing(tmp_path):
    store, client = build(tmp_path)
    fill(store)
    exported = client.get("/api/backup").json()["data"]

    result = client.post("/api/backup/restore", json={"data": exported, "apply": True}).json()

    assert result["added"] == {
        "mappings": [],
        "tag_lists": [],
        "prompt_presets": [],
        "lora_presets": [],
        "favorite_tags": [],
    }
    assert result["conflicts"] == {"mappings": [], "tag_lists": [], "prompt_presets": [], "lora_presets": []}
    assert client.get("/api/backup").json()["data"] == exported


def test_conflicts_keep_the_current_data_and_are_reported(tmp_path):
    store, client = build(tmp_path)
    fill(store)
    exported = client.get("/api/backup").json()["data"]
    store.set_mapping("藍髮", "aqua_hair")
    store.save_preset("ComfyUI", {"prefix": "mine"})
    store.save_lora_preset("我的角色", "sks2")

    result = client.post("/api/backup/restore", json={"data": exported, "apply": True}).json()

    assert result["conflicts"]["lora_presets"] == ["我的角色"]
    assert store.list_lora_presets() == {"我的角色": "sks2"}
    assert result["conflicts"]["mappings"] == ["藍髮"]
    assert result["conflicts"]["prompt_presets"] == ["ComfyUI"]
    assert store.get_mapping("藍髮") == "aqua_hair"
    assert store.list_presets()["ComfyUI"] == {"prefix": "mine"}


def test_restore_rejects_malformed_backups_without_writing(tmp_path):
    store, client = build(tmp_path)
    good = {"version": 1, "local_mappings": [{"chinese_query": "藍髮", "tag": "blue_hair"}]}
    bad_weight = {**good, "tag_lists": [{"name": "x", "tags": ["a"], "weights": {"a": 9}}]}

    bad_lora = {**good, "lora_presets": [{"name": "x", "text": ""}]}
    for data in ({"version": 2}, {"local_mappings": []}, bad_weight, {**good, "prompt_presets": [{"name": "p"}]}, bad_lora):
        response = client.post("/api/backup/restore", json={"data": data, "apply": True})
        assert response.status_code == 422, data
    assert store.get_mapping("藍髮") is None


def test_backup_endpoints_report_unsupported_when_no_backup_store_is_configured():
    client = TestClient(create_app(danbooru_gateway=EmptyGateway(), ai_provider=NoopAiProvider()))

    assert client.get("/api/backup").status_code == 501
    assert client.post("/api/backup/restore", json={"data": {"version": 1}}).status_code == 501


def test_plan_restore_never_mutates_its_inputs():
    current = {"version": 1, "local_mappings": [{"chinese_query": "a", "tag": "x"}]}
    incoming = {"version": 1, "local_mappings": [{"chinese_query": "a", "tag": "y"}, {"chinese_query": "b", "tag": "z"}]}
    snapshot = copy.deepcopy((current, incoming))

    plan = backup.plan_restore(current, incoming)

    assert (current, incoming) == snapshot
    assert plan["additions"]["mappings"] == {"b": "z"}
    assert plan["summary"]["conflicts"]["mappings"] == ["a"]


def test_the_default_app_only_answers_requests_addressed_to_this_machine():
    default = TestClient(create_default_app(), client=("127.0.0.1", 50000))

    assert default.get("/api/settings", headers={"host": "evil.example"}).status_code == 400
    assert default.get("/api/settings", headers={"host": "127.0.0.1:8766"}).status_code == 200
    assert default.get("/api/settings", headers={"host": "localhost:5173"}).status_code == 200


def test_importing_the_module_does_not_build_an_application_or_touch_the_database():
    assert not hasattr(main, "app")


@pytest.mark.parametrize(
    "payload",
    [
        {"strata_endpoint": "ftp://example.com"},
        {"strata_endpoint": "not a url"},
        {"gemini_model": "../../evil"},
        {"gemini_model": "models/x?key=1"},
    ],
)
def test_settings_reject_unsafe_endpoint_and_model_values(payload):
    client = TestClient(create_app(danbooru_gateway=EmptyGateway(), ai_provider=NoopAiProvider()))
    body = {"inference_provider": "strata", "strata_model": "m", **payload}

    assert client.put("/api/settings", json=body).status_code == 422


def test_a_non_empty_list_with_the_same_name_is_a_conflict_not_overwritten(tmp_path):
    source, source_client = build(tmp_path, "source.sqlite3")
    source.add_tag("1girl")
    exported = source_client.get("/api/backup").json()["data"]
    target, target_client = build(tmp_path, "target.sqlite3")
    target.add_tag("solo")

    result = target_client.post("/api/backup/restore", json={"data": exported, "apply": True}).json()

    assert result["conflicts"]["tag_lists"] == ["預設"]
    assert result["added"]["tag_lists"] == []
    assert target.get_tags() == ["solo"]
