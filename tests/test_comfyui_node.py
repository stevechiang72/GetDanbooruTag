import http.server
import json
import sys
import threading
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "comfyui_node"))

from danbooru_tag_explorer import NODE_CLASS_MAPPINGS, DanbooruTagListPrompt  # noqa: E402
from danbooru_tag_explorer.client import fetch_prompts  # noqa: E402


class StubServer:
    """A throwaway local server that records requests and answers /api/prompts."""

    def __init__(self, status: int = 200, body: dict | None = None):
        self.requests: list[str] = []
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                outer.requests.append(self.path)
                payload = json.dumps(body if body is not None else {"positive": "1girl", "negative": "lowres"})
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
