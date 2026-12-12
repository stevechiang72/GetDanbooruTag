import http.server
import json
import sys
import threading
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "comfyui_node"))

import danbooru_tag_explorer  # noqa: E402
from danbooru_tag_explorer import NODE_CLASS_MAPPINGS, DanbooruTagListPicker, DanbooruTagListPrompt  # noqa: E402
from danbooru_tag_explorer.client import fetch_choices, fetch_prompts  # noqa: E402


class StubServer:
    """A throwaway local server that records requests and answers /api/prompts."""

    def __init__(self, status: int = 200, body: dict | None = None, paths: dict[str, dict] | None = None):
        self.requests: list[str] = []
        self.authorizations: list[str | None] = []
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                outer.requests.append(self.path)
                outer.authorizations.append(self.headers.get("Authorization"))
                answer = (paths or {}).get(urlparse(self.path).path, body)
                payload = json.dumps(answer if answer is not None else {"positive": "1girl", "negative": "lowres"})
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(payload.encode("utf-8"))

            def log_message(self, *args):
                pass

        self.server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def stub():
    servers: list[StubServer] = []

    def start(**kwargs):
        servers.append(StubServer(**kwargs))
        return servers[-1]

    yield start
    for server in servers:
        server.close()


def test_fetch_prompts_sends_the_preset_and_each_list_name(stub):
    server = stub(body={"positive": "masterpiece, 1girl", "negative": "lowres"})

    result = fetch_prompts(server.url + "/", "ComfyUI", ["角色", "服裝"])

    assert result == ("masterpiece, 1girl", "lowres")
    query = parse_qs(urlparse(server.requests[0]).query)
    assert urlparse(server.requests[0]).path == "/api/prompts"
    assert query == {"preset": ["ComfyUI"], "list": ["角色", "服裝"]}


def test_fetch_prompts_without_a_preset_or_lists_asks_for_the_active_list(stub):
    server = stub()

    fetch_prompts(server.url, "", [])

    assert urlparse(server.requests[0]).query == ""


def test_fetch_prompts_surfaces_the_server_error_message(stub):
    server = stub(status=404, body={"detail": "找不到這個 Prompt 預設。"})

    with pytest.raises(RuntimeError, match="找不到這個 Prompt 預設"):
        fetch_prompts(server.url, "missing", [])


def test_fetch_prompts_explains_how_to_fix_a_connection_failure():
    with pytest.raises(RuntimeError, match="start.cmd"):
        fetch_prompts("http://127.0.0.1:9", "", [], timeout=1)


def test_fetch_prompts_rejects_non_http_urls():
    with pytest.raises(RuntimeError, match="http"):
        fetch_prompts("file:///etc/passwd", "", [])


def test_the_node_returns_a_two_string_tuple_and_always_reruns(stub):
    server = stub()
    node = DanbooruTagListPrompt()

    assert node.fetch(server.url, "", "角色\n\n  服裝  \n") == ("1girl", "lowres")
    assert parse_qs(urlparse(server.requests[0]).query) == {"list": ["角色", "服裝"]}
    assert DanbooruTagListPrompt.RETURN_TYPES == ("STRING", "STRING")
    assert DanbooruTagListPrompt.RETURN_NAMES == ("positive", "negative")
    changed = DanbooruTagListPrompt.IS_CHANGED(base_url=server.url, preset="", tag_lists="")
    assert changed != changed  # NaN never equals its previous value, so ComfyUI re-runs the node
    assert NODE_CLASS_MAPPINGS["DanbooruTagListPrompt"] is DanbooruTagListPrompt
    assert "required" in DanbooruTagListPrompt.INPUT_TYPES()


APP = {
    "/api/tag-lists": {"lists": [{"id": 1, "name": "角色", "count": 3}, {"id": 2, "name": "服裝", "count": 5}], "active_id": 1},
    "/api/prompt-presets": {"presets": [{"name": "ComfyUI", "options": {}}]},
}


def test_the_dropdowns_offer_the_apps_lists_and_presets(stub, monkeypatch):
    server = stub(paths=APP)
    monkeypatch.setattr(danbooru_tag_explorer, "CHOICES_URL", server.url)

    assert fetch_choices(server.url) == (["角色", "服裝"], ["ComfyUI"])
    required = DanbooruTagListPicker.INPUT_TYPES()["required"]
    assert required["tag_list"][0] == ["（作用中清單）", "角色", "服裝"]
    assert required["tag_list_2"][0] == required["tag_list_3"][0] == ["（不使用）", "角色", "服裝"]
    assert required["preset"][0] == ["（預設選項）", "ComfyUI"]
    assert NODE_CLASS_MAPPINGS["DanbooruTagListPicker"] is DanbooruTagListPicker


def test_the_menu_still_loads_when_the_app_is_closed(monkeypatch):
    monkeypatch.setattr(danbooru_tag_explorer, "CHOICES_URL", "http://127.0.0.1:9")

    required = DanbooruTagListPicker.INPUT_TYPES()["required"]
    assert required["tag_list"][0] == ["（作用中清單）"]
    assert required["preset"][0] == ["（預設選項）"]


def test_every_dropdown_skips_comfyuis_own_list_check_so_the_apps_message_shows():
    import inspect

    dropdowns = {name for name, spec in DanbooruTagListPicker.INPUT_TYPES()["required"].items() if isinstance(spec[0], list)}
    assert set(inspect.signature(DanbooruTagListPicker.VALIDATE_INPUTS).parameters) == dropdowns
    assert DanbooruTagListPicker.VALIDATE_INPUTS(tag_list="改名前", tag_list_2="（不使用）", tag_list_3="（不使用）", preset="x")


def test_the_picked_lists_and_preset_are_asked_for_in_order(stub):
    server = stub()
    node = DanbooruTagListPicker()

    assert node.fetch("（作用中清單）", "（預設選項）", server.url, tag_list_2="（不使用）", tag_list_3="（不使用）") == ("1girl", "lowres")
    assert urlparse(server.requests[0]).query == ""

    node.fetch("角色", "ComfyUI", server.url, tag_list_2="（不使用）", tag_list_3="服裝")
    assert parse_qs(urlparse(server.requests[1]).query) == {"preset": ["ComfyUI"], "list": ["角色", "服裝"]}

    with pytest.raises(RuntimeError, match="作用中清單"):
        node.fetch("（作用中清單）", "（預設選項）", server.url, tag_list_2="服裝", tag_list_3="（不使用）")
    changed = DanbooruTagListPicker.IS_CHANGED()
    assert changed != changed


def test_the_token_from_the_environment_is_sent_as_a_bearer_header(stub, monkeypatch):
    server = stub()
    monkeypatch.setenv("DANBOORU_TAG_EXPLORER_TOKEN", " secret-token ")
    fetch_prompts(server.url, "", [])
    assert server.authorizations == ["Bearer secret-token"]


def test_without_a_token_no_authorization_header_is_sent(stub, monkeypatch):
    server = stub()
    monkeypatch.delenv("DANBOORU_TAG_EXPLORER_TOKEN", raising=False)
    fetch_prompts(server.url, "", [])
    assert server.authorizations == [None]


def test_an_unpaired_refusal_says_how_to_set_the_token(stub, monkeypatch):
    server = stub(status=401, body={"detail": "此裝置尚未配對。"})
    monkeypatch.delenv("DANBOORU_TAG_EXPLORER_TOKEN", raising=False)
    with pytest.raises(RuntimeError, match="DANBOORU_TAG_EXPLORER_TOKEN"):
        fetch_prompts(server.url, "", [])
