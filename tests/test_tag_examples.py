import httpx
from fastapi.testclient import TestClient

from backend.app.errors import DanbooruUnavailable
from backend.app.main import create_app
from backend.app.tag_examples import TagExamples, searchable, thumbnail_urls
from tests.fakes import EmptyGateway, NoopAiProvider


def post(post_id, rating="g", host="cdn.donmai.us", **extra):
    url = f"https://{host}/360x360/aa/bb/{post_id}.jpg"
    return {"id": post_id, "rating": rating, "media_asset": {"variants": [{"type": "360x360", "url": url}]}, **extra}


def test_only_all_ages_posts_from_danbooru_cdn_are_used():
    posts = [
        post(1),
        post(2, rating="s"),
        post(3, is_banned=True),
        post(4, host="evil.example"),
        {"id": 5, "rating": "g", "media_asset": {"variants": [{"type": "180x180", "url": "https://cdn.donmai.us/180x180/5.jpg"}]}},
        post(6),
        post(7),
    ]

    assert thumbnail_urls(posts) == [
        "https://cdn.donmai.us/360x360/aa/bb/1.jpg",
        "https://cdn.donmai.us/180x180/5.jpg",
        "https://cdn.donmai.us/360x360/aa/bb/6.jpg",
    ]
    assert thumbnail_urls({"success": False}) == []


def test_names_danbooru_would_read_as_operators_are_not_searched():
    assert searchable("twin_braids") and searchable("re:zero")
    assert not searchable("-_-") and not searchable("~x") and not searchable("a*") and not searchable("")


class Danbooru:
    def __init__(self, posts, *, image_type="image/jpeg", fail=False, too_heavy=0):
        self.calls: list[str] = []
        self.searches: list[str] = []
        self.posts, self.image_type, self.fail, self.too_heavy = posts, image_type, fail, too_heavy

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(str(request.url))
        if self.fail:
            raise httpx.ConnectError("down")
        if request.url.path == "/posts.json":
            self.searches.append(request.url.params["tags"])
            if len(self.searches) <= self.too_heavy:
                return httpx.Response(500, json={"success": False})
            return httpx.Response(200, json=self.posts)
        return httpx.Response(200, content=b"picture", headers={"content-type": self.image_type})


def examples(handler) -> TagExamples:
    return TagExamples(httpx.Client(transport=httpx.MockTransport(handler)))


def test_lists_and_images_are_cached_after_the_first_request():
    danbooru = Danbooru([post(1), post(2)])
    found = examples(danbooru)

    assert found.count("twin_braids") == 2
    assert found.image("twin_braids", 1) == (b"picture", "image/jpeg")
    assert found.image("twin_braids", 1) == (b"picture", "image/jpeg")
    assert found.count("twin_braids") == 2
    assert len(danbooru.calls) == 2  # one search, one picture


def test_a_search_too_heavy_for_danbooru_falls_back_to_lighter_ones():
    danbooru = Danbooru([post(1)], too_heavy=2)
    assert examples(danbooru).count("1girl") == 1
    assert danbooru.searches == [
        "1girl rating:g order:score",
        "1girl rating:g order:score age:<1w",
        "1girl rating:g",
    ]

    always = Danbooru([post(1)], too_heavy=3)
    try:
        examples(always).count("1girl")
    except DanbooruUnavailable:
        pass
    else:
        raise AssertionError("expected DanbooruUnavailable")


def test_failures_and_unexpected_files_are_errors_not_pictures():
    for handler in (Danbooru([], fail=True), Danbooru([post(1)], image_type="text/html")):
        found = examples(handler)
        try:
            found.image("twin_braids", 0)
        except DanbooruUnavailable:
            pass
        else:
            raise AssertionError("expected DanbooruUnavailable")


def test_the_routes_serve_examples_and_say_when_there_are_none():
    danbooru = Danbooru([post(1)])
    client = TestClient(
        create_app(danbooru_gateway=EmptyGateway(), ai_provider=NoopAiProvider(), example_images=examples(danbooru))
    )

    assert client.get("/api/tag-examples", params={"tag": "twin_braids"}).json() == {"count": 1}
    picture = client.get("/api/tag-examples/image", params={"tag": "twin_braids", "index": 0})
    assert picture.status_code == 200 and picture.content == b"picture"
    assert picture.headers["content-type"] == "image/jpeg"
    assert client.get("/api/tag-examples/image", params={"tag": "twin_braids", "index": 3}).status_code == 404
    # Tag names may contain slashes (:/, \m/), which a URL path could not carry.
    assert client.get("/api/tag-examples", params={"tag": "/\\/\\/\\"}).json() == {"count": 1}
    assert danbooru.searches[-1].startswith("/\\/\\/\\ rating:g")

    down = TestClient(
        create_app(danbooru_gateway=EmptyGateway(), ai_provider=NoopAiProvider(), example_images=examples(Danbooru([], fail=True)))
    )
    assert down.get("/api/tag-examples", params={"tag": "twin_braids"}).status_code == 502


def test_no_examples_without_a_source_or_in_the_standalone_edition():
    source = examples(Danbooru([post(1)]))
    for app in (
        create_app(danbooru_gateway=EmptyGateway(), ai_provider=NoopAiProvider()),
        create_app(danbooru_gateway=EmptyGateway(), ai_provider=NoopAiProvider(), example_images=source, standalone=True),
    ):
        assert TestClient(app).get("/api/tag-examples", params={"tag": "twin_braids"}).status_code == 409
