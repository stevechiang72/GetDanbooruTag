from fastapi.testclient import TestClient

from backend.app.main import create_app
from tests.test_prompt_weights_api import EmptyGateway, NoopAiProvider


def make_client() -> TestClient:
    return TestClient(create_app(danbooru_gateway=EmptyGateway(), ai_provider=NoopAiProvider()))


def test_presets_can_be_saved_overwritten_listed_and_deleted():
    client = make_client()
    assert client.get("/api/prompt-presets").json() == {"presets": []}

    saved = client.put("/api/prompt-presets/ComfyUI", json={"prefix": "masterpiece", "negative_prefix": "lowres"})
    client.put("/api/prompt-presets/ComfyUI", json={"prefix": "best quality", "spaces": True})

    assert saved.status_code == 200
    listing = client.get("/api/prompt-presets").json()["presets"]
    assert [item["name"] for item in listing] == ["ComfyUI"]
    assert listing[0]["options"] == {
        "escape_parentheses": True,
        "spaces": True,
        "group": False,
        "group_weight": None,
        "prefix": "best quality",
        "suffix": "",
        "negative_prefix": "",
        "negative_suffix": "",
    }
    assert client.delete("/api/prompt-presets/ComfyUI").json() == {"presets": []}
    assert client.delete("/api/prompt-presets/ComfyUI").status_code == 404


def test_preset_names_and_options_are_validated():
    client = make_client()

    assert client.put("/api/prompt-presets/" + "x" * 61, json={}).status_code == 422
    assert client.put("/api/prompt-presets/ok", json={"group_weight": 5}).status_code == 422
    assert client.put("/api/prompt-presets/ok", json={"prefix": "x" * 2001}).status_code == 422


def seed(client: TestClient) -> None:
    client.put("/api/tag-list", json={"tags": ["1girl", "ganyu_(genshin_impact)"]})
    client.put("/api/tag-list/negative", json={"tags": ["lowres"]})


def test_prompts_endpoint_builds_positive_and_negative_text_from_a_preset():
    client = make_client()
    seed(client)
    client.put(
        "/api/prompt-presets/comfy",
        json={"prefix": "masterpiece", "negative_prefix": "bad hands", "negative_suffix": "text"},
    )

    response = client.get("/api/prompts", params={"preset": "comfy"})

    assert response.json() == {
        "positive": r"masterpiece, 1girl, ganyu_\(genshin_impact\)",
        "negative": "bad hands, lowres, text",
    }


def test_prompts_endpoint_without_a_preset_uses_defaults():
    client = make_client()
    seed(client)

    assert client.get("/api/prompts").json() == {
        "positive": r"1girl, ganyu_\(genshin_impact\)",
        "negative": "lowres",
    }


def test_prompts_endpoint_can_target_and_merge_named_lists_and_rejects_unknown_names():
    client = make_client()
    seed(client)
    client.post("/api/tag-lists", json={"name": "服裝"})
    client.put("/api/tag-list", json={"tags": ["school_uniform", "1girl"]})
    client.put("/api/tag-list/negative", json={"tags": ["worst_quality"]})

    one = client.get("/api/prompts", params={"list": "預設"}).json()
    merged = client.get("/api/prompts", params=[("list", "預設"), ("list", "服裝")]).json()
    active = client.get("/api/prompts").json()

    assert one["positive"] == r"1girl, ganyu_\(genshin_impact\)"
    assert merged == {
        "positive": r"1girl, ganyu_\(genshin_impact\), school_uniform",
        "negative": "lowres, worst_quality",
    }
    assert active == {"positive": "school_uniform, 1girl", "negative": "worst_quality"}
    assert client.get("/api/prompts", params={"list": "沒有這個"}).status_code == 404
    assert client.get("/api/prompts", params={"preset": "missing"}).status_code == 404
