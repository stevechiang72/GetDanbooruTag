"""Local network access (ADR 0024): pairing, the guard, and what a paired device may not touch."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app.lan import LanAccess
from backend.app.main import create_app, serve_frontend
from backend.app.memory import MemoryLanDeviceStore, MemorySettingsStore
from backend.app.sqlite_store import SqliteStore
from tests.fakes import EmptyGateway, NoopAiProvider

LAN = "192.168.1.20"


def build(
    tmp_path: Path, *, enabled: bool = True, ai: NoopAiProvider | None = None
) -> tuple[LanAccess, TestClient, TestClient]:
    """The app, a client on this machine, and a client on the network (each addressed by its own Host)."""
    settings = MemorySettingsStore()
    lan = LanAccess(settings, MemoryLanDeviceStore())
    lan.set_enabled(enabled)
    app = create_app(
        danbooru_gateway=EmptyGateway(), ai_provider=ai or NoopAiProvider(), settings_store=settings, lan_access=lan
    )
    (tmp_path / "assets").mkdir(exist_ok=True)
    (tmp_path / "index.html").write_text("<html>ok</html>", encoding="utf-8")
    serve_frontend(app, tmp_path)
    local = TestClient(app, base_url="http://127.0.0.1:8766", client=("127.0.0.1", 5000))
    remote = TestClient(app, base_url=f"http://{LAN}:8766", client=(LAN, 5001))
    return lan, local, remote


def pair(local: TestClient, remote: TestClient, name: str = "手機") -> None:
    assert local.put("/api/lan", json={"enabled": True}).status_code == 200
    code = local.post("/api/lan/pairing").json()["code"]
    assert remote.post("/api/lan/pair", json={"code": code, "name": name}).status_code == 200


def test_this_machine_is_unchanged_and_other_hosts_are_still_rejected(tmp_path):
    _, local, _ = build(tmp_path, enabled=False)
    assert local.get("/api/settings").status_code == 200
    rebound = TestClient(local.app, base_url="http://evil.example:8766", client=("127.0.0.1", 5000))
    assert rebound.get("/api/settings").status_code == 400


def test_other_machines_are_refused_while_the_feature_is_off(tmp_path):
    _, _, remote = build(tmp_path, enabled=False)
    assert remote.get("/").status_code == 403
    assert remote.get("/api/lan/session").status_code == 403


def test_an_unpaired_device_gets_the_page_but_not_the_api(tmp_path):
    _, _, remote = build(tmp_path)
    assert remote.get("/").status_code == 200
    assert remote.get("/api/lan/session").json() == {"local": False, "paired": False}
    assert remote.get("/api/tag-list").status_code == 401
    assert remote.get("/docs").status_code == 401


def test_a_name_instead_of_an_ip_is_refused_even_when_paired(tmp_path):
    _, local, remote = build(tmp_path)
    pair(local, remote)
    named = TestClient(local.app, base_url="http://rebind.example:8766", client=(LAN, 5001))
    named.cookies.update(remote.cookies)
    assert named.get("/api/tag-list").status_code == 400


def test_pairing_code_pairs_a_device_once(tmp_path):
    _, local, remote = build(tmp_path)
    pair(local, remote)
    assert remote.get("/api/lan/session").json() == {"local": False, "paired": True}
    assert remote.get("/api/tag-list").status_code == 200
    assert [device["name"] for device in local.get("/api/lan").json()["devices"]] == ["手機"]
    # The code is spent.
    assert remote.post("/api/lan/pair", json={"code": "00000000", "name": "x"}).status_code == 403


def test_wrong_codes_cancel_the_pending_code(tmp_path):
    _, local, remote = build(tmp_path)
    local.put("/api/lan", json={"enabled": True})
    code = local.post("/api/lan/pairing").json()["code"]
    wrong = "0" * 8 if code != "0" * 8 else "1" * 8
    for _ in range(5):
        assert remote.post("/api/lan/pair", json={"code": wrong}).status_code == 403
    assert remote.post("/api/lan/pair", json={"code": code}).status_code == 403


def test_pairing_code_expires():
    now = [1000.0]
    lan = LanAccess(MemorySettingsStore(), MemoryLanDeviceStore(), clock=lambda: now[0])
    code, seconds = lan.start_pairing()
    now[0] += seconds + 1
    assert lan.pair(code, "late") is None


def test_a_paired_device_cannot_reach_settings_keys_backup_or_management(tmp_path):
    _, local, remote = build(tmp_path)
    pair(local, remote)
    assert remote.get("/api/settings").status_code == 200
    for method, path in [
        ("put", "/api/settings"),
        ("post", "/api/settings/test"),
        ("put", "/api/credentials/gemini"),
        ("get", "/api/backup"),
        ("post", "/api/backup/restore"),
        ("post", "/api/tag-database/sync"),
        ("get", "/api/lan"),
        ("put", "/api/lan"),
        ("post", "/api/lan/pairing"),
        ("delete", "/api/lan/devices/1"),
    ]:
        assert getattr(remote, method)(path).status_code == 403, (method, path)


def test_a_cross_origin_write_from_a_paired_device_is_refused(tmp_path):
    _, local, remote = build(tmp_path)
    pair(local, remote)
    body = {"tag": "smile", "section": "positive"}
    assert remote.post("/api/tag-list/items", json=body, headers={"Origin": "http://evil.example"}).status_code == 403
    assert remote.post("/api/tag-list/items", json=body, headers={"Origin": f"http://{LAN}:8766"}).status_code != 403


def test_revoking_a_device_ends_its_access(tmp_path):
    _, local, remote = build(tmp_path)
    pair(local, remote)
    device_id = local.get("/api/lan").json()["devices"][0]["id"]
    assert local.delete(f"/api/lan/devices/{device_id}").status_code == 200
    assert remote.get("/api/tag-list").status_code == 401
    assert local.delete(f"/api/lan/devices/{device_id}").status_code == 404


def test_turning_it_off_stops_paired_devices_and_cancels_the_code(tmp_path):
    lan, local, remote = build(tmp_path)
    pair(local, remote)
    local.put("/api/lan", json={"enabled": False})
    assert remote.get("/api/tag-list").status_code == 403
    assert local.post("/api/lan/pairing").status_code == 409


def test_sqlite_store_keeps_only_the_token_hash(tmp_path):
    store = SqliteStore(tmp_path / "db.sqlite3")
    lan = LanAccess(store, store)
    lan.set_enabled(True)
    code, _ = lan.start_pairing()
    token = lan.pair(code, "平板")
    assert token and lan.is_paired(token) and not lan.is_paired("other")
    assert token not in str(store.list_lan_devices())
    assert SqliteStore(tmp_path / "db.sqlite3").get()["lan_enabled"] == "1"
    assert lan.revoke(store.list_lan_devices()[0]["id"]) and not lan.is_paired(token)


@pytest.mark.parametrize("name", ["", "   "])
def test_a_device_without_a_name_gets_a_default(name):
    lan = LanAccess(MemorySettingsStore(), MemoryLanDeviceStore())
    code, _ = lan.start_pairing()
    assert lan.pair(code, name)
    assert lan.devices()[0]["name"] == "未命名裝置"


def test_a_program_pairs_for_a_token_and_sends_it_as_a_bearer_header(tmp_path):
    _, local, remote = build(tmp_path)
    local.put("/api/lan", json={"enabled": True})
    code = local.post("/api/lan/pairing").json()["code"]
    paired = remote.post("/api/lan/pair", json={"code": code, "name": "ComfyUI", "return_token": True}).json()
    assert paired["paired"] is True and "lan_token" not in remote.cookies
    header = {"Authorization": f"Bearer {paired['token']}"}
    assert remote.get("/api/prompts", headers=header).status_code == 200
    assert remote.get("/api/prompts", headers={"Authorization": "Bearer wrong"}).status_code == 401
    # The token is a paired device like any other: same limits, and removing it ends its access.
    assert remote.get("/api/backup", headers=header).status_code == 403
    device_id = local.get("/api/lan").json()["devices"][0]["id"]
    local.delete(f"/api/lan/devices/{device_id}")
    assert remote.get("/api/prompts", headers=header).status_code == 401


class CountingAi(NoopAiProvider):
    def __init__(self):
        self.calls: list[str] = []

    def infer_candidates(self, query):
        self.calls.append("infer_candidates")
        return [{"name": "umbrella"}]

    def infer_scene_tags(self, text):
        self.calls.append("infer_scene_tags")
        return [{"name": "umbrella"}]

    def localize_tags(self, tags):
        self.calls.append("localize_tags")
        return []


def test_a_paired_device_never_reaches_the_ai_but_this_machine_still_does(tmp_path):
    ai = CountingAi()
    _, local, remote = build(tmp_path, ai=ai)
    pair(local, remote)

    # Nothing in the tag database: this machine's search falls back to the AI, the device's does not.
    assert remote.post("/api/search", json={"query": "雨傘"}).json()["candidates"] == []
    assert remote.post("/api/describe", json={"text": "a girl with an umbrella"}).status_code == 409
    assert remote.post("/api/localizations", json={"tags": ["umbrella"]}).status_code == 200
    assert ai.calls == []

    assert [c["name"] for c in local.post("/api/search", json={"query": "雨傘"}).json()["candidates"]] == ["umbrella"]
    assert local.post("/api/describe", json={"text": "a girl with an umbrella"}).status_code == 200
    local.post("/api/localizations", json={"tags": ["umbrella"]})
    # A translation that comes back empty is retried one tag at a time, so more than one call is fine.
    assert ai.calls[:2] == ["infer_candidates", "infer_scene_tags"] and "localize_tags" in ai.calls[2:]


def test_a_paired_device_is_told_why_the_ai_is_off(tmp_path):
    ai = CountingAi()
    _, local, remote = build(tmp_path, ai=ai)
    pair(local, remote)
    assert remote.post("/api/describe", json={"text": "x"}).json()["detail"].startswith("從區域網路")


def test_a_devices_last_use_is_recorded_but_not_on_every_request():
    now = [1000.0]
    devices = MemoryLanDeviceStore()
    writes: list[float] = []
    original = devices.touch_lan_device
    devices.touch_lan_device = lambda token_hash, at: (writes.append(at), original(token_hash, at))[1]  # type: ignore[method-assign]
    lan = LanAccess(MemorySettingsStore(), devices, clock=lambda: now[0])
    code, _ = lan.start_pairing()
    token = lan.pair(code, "phone")
    assert lan.devices()[0]["last_seen"] is None

    assert lan.is_paired(token) and lan.is_paired(token)
    assert writes == [1000.0]
    now[0] += 61
    assert lan.is_paired(token)
    assert writes == [1000.0, 1061.0] and lan.devices()[0]["last_seen"] == 1061.0
    assert not lan.is_paired("unknown") and writes == [1000.0, 1061.0]


def test_sqlite_keeps_the_last_use_and_upgrades_an_older_table(tmp_path):
    import sqlite3

    path = tmp_path / "db.sqlite3"
    store = SqliteStore(path)
    lan = LanAccess(store, store)
    code, _ = lan.start_pairing()
    token = lan.pair(code, "tablet")
    assert token and lan.is_paired(token)
    assert store.list_lan_devices()[0]["last_seen"] is not None

    # A database made by the version before last_seen existed gains the column and keeps its devices.
    with sqlite3.connect(path) as connection:
        connection.execute("ALTER TABLE lan_devices DROP COLUMN last_seen")
        connection.execute("PRAGMA user_version = 11")
    assert SqliteStore(path).list_lan_devices()[0]["last_seen"] is None


def test_a_write_from_another_sites_page_is_refused_even_on_this_machine(tmp_path):
    _, local, _ = build(tmp_path)
    local.put("/api/lan", json={"enabled": True})
    other_site = {"Origin": "http://evil.example"}
    assert local.post("/api/lan/pairing", headers=other_site).status_code == 403
    assert local.post("/api/lan/pairing", headers={"Origin": "http://127.0.0.1:8766"}).status_code == 200
    # The dev server's page (Vite proxy) sends its own address as both Origin and Host.
    dev = TestClient(local.app, base_url="http://localhost:5173", client=("127.0.0.1", 5000))
    assert dev.post("/api/lan/pairing", headers={"Origin": "http://localhost:5173"}).status_code == 200
    assert local.get("/api/lan", headers=other_site).status_code == 200


def test_what_each_kind_of_request_needs():
    from backend.app.lan import access_for

    assert access_for("GET", "/") == access_for("GET", "/assets/x.js") == "open"
    assert access_for("POST", "/api/lan/pair") == access_for("GET", "/api/lan/session") == "open"
    assert access_for("POST", "/assets/x.js") == "paired"
    assert access_for("GET", "/api/lan") == access_for("PUT", "/api/lan") == "local"
    assert access_for("GET", "/api/backup") == access_for("PUT", "/api/credentials/gemini") == "local"
    assert access_for("GET", "/api/settings") == access_for("GET", "/api/tag-database") == "paired"
    assert access_for("PUT", "/api/settings") == access_for("POST", "/api/tag-database/sync") == "local"
    assert access_for("POST", "/api/tag-list/items") == "paired"
