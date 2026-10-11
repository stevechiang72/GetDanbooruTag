from fastapi.testclient import TestClient

from backend.app.main import create_app
from tests.png_helpers import comfy_prompt, make_png
from tests.test_prompt_weights_api import NoopAiProvider
from tests.test_tag_list_analysis_api import CountingGateway

KNOWN = {name: (0, 1000) for name in ["1girl", "blue_hair", "solo", "lowres", "bad_hands", "smile"]}


def make_client() -> TestClient:
    return TestClient(create_app(danbooru_gateway=CountingGateway(KNOWN), ai_provider=NoopAiProvider()))


def post_png(client: TestClient, data: bytes):
    return client.post("/api/tag-list/import-image", content=data, headers={"Content-Type": "image/png"})


def test_comfyui_image_fills_both_sections_with_weights_and_reports_unknown_words():
    client = make_client()
    png = make_png({"prompt": comfy_prompt("1girl, (blue hair:1.3), masterpiece", "lowres, (bad hands:0.8)")})

    response = post_png(client, png)

    assert response.status_code == 200
    assert response.json() == {
        "source": "comfyui",
        "added": {"positive": ["1girl", "blue_hair"], "negative": ["lowres", "bad_hands"]},
        "weights": {"blue_hair": 1.3, "bad_hands": 0.8},
        "skipped": ["masterpiece"],
        "tags": ["1girl", "blue_hair"],
        "negative_tags": ["lowres", "bad_hands"],
    }
    assert client.get("/api/tag-list").json() == {"tags": ["1girl", "blue_hair"]}
    assert client.get("/api/tag-list/weights").json() == {"weights": {"blue_hair": 1.3, "bad_hands": 0.8}}


def test_a1111_image_is_merged_into_the_existing_list_without_touching_existing_weights():
    client = make_client()
    client.put("/api/tag-list", json={"tags": ["solo", "blue_hair"]})
    client.put("/api/tag-list/weights", json={"weights": {"blue_hair": 1.5}})
    png = make_png({"parameters": "solo, (blue hair:1.1), smile\nNegative prompt: lowres\nSteps: 20, Sampler: Euler"}, "iTXt")

    response = post_png(client, png).json()

    assert response["source"] == "a1111"
    assert response["added"] == {"positive": ["smile"], "negative": ["lowres"]}
    assert response["tags"] == ["solo", "blue_hair", "smile"]
    assert client.get("/api/tag-list/weights").json() == {"weights": {"blue_hair": 1.5}}


def test_a_tag_in_both_prompts_stays_positive():
    client = make_client()
    png = make_png({"prompt": comfy_prompt("1girl, smile", "smile, lowres")})

    response = post_png(client, png).json()

    assert response["tags"] == ["1girl", "smile"]
    assert response["negative_tags"] == ["lowres"]


def test_invalid_images_are_rejected_with_a_readable_message():
    client = make_client()

    not_png = post_png(client, b"definitely not a png")
    no_prompt = post_png(client, make_png({"Software": "paint"}))
    empty = post_png(client, b"")

    assert [not_png.status_code, no_prompt.status_code, empty.status_code] == [422, 422, 422]
    assert "PNG" in not_png.json()["detail"]
    assert "ComfyUI" in no_prompt.json()["detail"]


def test_a_prompt_with_no_known_danbooru_tags_adds_nothing_and_lists_everything_as_skipped():
    client = make_client()

    response = post_png(client, make_png({"prompt": comfy_prompt("best quality, highres", "")})).json()

    assert response["added"] == {"positive": [], "negative": []}
    assert response["skipped"] == ["best_quality", "highres"]
    assert client.get("/api/tag-list").json() == {"tags": []}


def test_import_only_adds_it_never_moves_a_tag_the_list_already_has():
    client = make_client()
    client.put("/api/tag-list", json={"tags": ["solo", "smile"]})
    client.put("/api/tag-list/negative", json={"tags": ["lowres"]})
    # The image uses lowres as a positive tag and smile as a negative one, and adds new tags on both sides.
    png = make_png({"prompt": comfy_prompt("1girl, lowres", "smile, bad_hands")})

    response = post_png(client, png).json()

    assert response["added"] == {"positive": ["1girl"], "negative": ["bad_hands"]}
    assert client.get("/api/tag-list").json() == {"tags": ["solo", "smile", "1girl"]}
    assert client.get("/api/tag-list/negative").json() == {"tags": ["lowres", "bad_hands"]}


def test_importing_a_positive_tag_that_is_already_negative_does_not_flip_it_when_negatives_are_also_added():
    client = make_client()
    client.put("/api/tag-list/negative", json={"tags": ["lowres"]})

    response = post_png(client, make_png({"prompt": comfy_prompt("lowres, 1girl", "bad_hands")})).json()

    assert response["tags"] == ["1girl"]
    assert response["negative_tags"] == ["lowres", "bad_hands"]
