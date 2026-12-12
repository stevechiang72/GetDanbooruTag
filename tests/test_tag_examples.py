import threading

import httpx
from fastapi.testclient import TestClient

from backend.app.errors import DanbooruUnavailable
from backend.app.main import create_app
from backend.app.tag_examples import SAVED_FOR, TagExamples, searchable, thumbnail_urls
from tests.fakes import EmptyGateway, NoopAiProvider, SavedExampleLists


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


def at_once(job):
    job()


def examples(handler, **options) -> TagExamples:
    return TagExamples(httpx.Client(transport=httpx.MockTransport(handler)), **{"run_later": at_once, **options})


def test_lists_and_images_are_cached_after_the_first_request():
    danbooru = Danbooru([post(1), post(2)])
    found = examples(danbooru)

    assert found.count("twin_braids") == 2
    assert len(danbooru.calls) == 3  # one search, then both pictures fetched before the page asks
    assert found.image("twin_braids", 1) == (b"picture", "image/jpeg")
    assert found.image("twin_braids", 0) == (b"picture", "image/jpeg")
    assert found.count("twin_braids") == 2
    assert len(danbooru.calls) == 3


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


def sized(handler, sizes) -> TagExamples:
    return examples(handler, post_count=sizes.get)


def test_a_tags_size_picks_the_first_search_so_big_tags_skip_the_slow_sort():
    sizes = {"food_on_face": 29_994, "head_tilt": 178_593, "smile": 4_362_431}
    for tag, first in [
        ("food_on_face", "food_on_face rating:g order:score"),
        ("head_tilt", "head_tilt rating:g order:score age:<1month"),
        ("smile", "smile rating:g order:score age:<1w"),
        ("some_artist", "some_artist rating:g order:score"),  # not in the Tag Database
    ]:
        danbooru = Danbooru([post(1), post(2), post(3)])
        assert sized(danbooru, sizes).count(tag) == 3
        assert danbooru.searches == [first]


def test_too_few_recent_pictures_are_filled_in_by_the_newest():
    class QuietLately(Danbooru):
        def __call__(self, request: httpx.Request) -> httpx.Response:
            if "age:" in request.url.params.get("tags", ""):
                self.searches.append(request.url.params["tags"])
                return httpx.Response(200, json=[post(9)])
            return super().__call__(request)

    danbooru = QuietLately([post(1), post(2), post(3)])
    assert sized(danbooru, {"old_tag": 60_000}).count("old_tag") == 3
    assert danbooru.searches == ["old_tag rating:g order:score age:<1month", "old_tag rating:g"]

    # A small tag's all-time result is final, however short: newer searches would only find fewer.
    small = Danbooru([post(1)])
    assert sized(small, {"tiny": 40}).count("tiny") == 1
    assert small.searches == ["tiny rating:g order:score"]


def test_a_big_tag_still_steps_down_when_danbooru_gives_up_and_a_broken_size_lookup_is_ignored():
    danbooru = Danbooru([post(1)], too_heavy=1)
    assert sized(danbooru, {"smile": 4_362_431}).count("smile") == 1
    assert danbooru.searches == ["smile rating:g order:score age:<1w", "smile rating:g"]

    def broken(tag: str) -> int | None:
        raise RuntimeError("database locked")

    unknown = Danbooru([post(1)])
    assert examples(unknown, post_count=broken).count("smile") == 1
    assert unknown.searches == ["smile rating:g order:score"]


def test_lists_are_saved_so_a_restart_needs_no_new_search_for_a_week():
    saved, now = SavedExampleLists(), [1_000_000.0]
    first = Danbooru([post(1), post(2)])
    assert examples(first, saved=saved, wall_clock=lambda: now[0]).count("twin_braids") == 2

    restarted = Danbooru([post(1), post(2), post(3)])
    again = examples(restarted, saved=saved, wall_clock=lambda: now[0])
    assert again.count("twin_braids") == 2
    assert restarted.searches == []  # only the two saved pictures were fetched

    now[0] += SAVED_FOR + 1
    later = Danbooru([post(1), post(2), post(3)])
    assert examples(later, saved=saved, wall_clock=lambda: now[0]).count("twin_braids") == 3
    assert len(later.searches) == 1


def test_failed_searches_are_not_saved_and_a_broken_database_only_means_searching():
    saved = SavedExampleLists()
    try:
        examples(Danbooru([], fail=True), saved=saved).count("twin_braids")
    except DanbooruUnavailable:
        pass
    assert saved.rows == {}

    class Broken:
        def saved_example_urls(self, tag, newer_than):
            raise RuntimeError("locked")

        def save_example_urls(self, tag, urls, saved_at, older_than):
            raise RuntimeError("locked")

    assert examples(Danbooru([post(1)]), saved=Broken()).count("twin_braids") == 1


def test_a_list_cut_short_by_a_danbooru_error_is_shown_once_but_never_kept():
    class DownAfterFirst(Danbooru):
        def __call__(self, request: httpx.Request) -> httpx.Response:
            if request.url.path == "/posts.json" and "age:" not in request.url.params["tags"]:
                self.searches.append(request.url.params["tags"])
                raise httpx.ConnectError("down")
            return super().__call__(request)

    saved = SavedExampleLists()
    danbooru = DownAfterFirst([post(1)])  # the past month finds one; the newest, to fill in, fails
    found = examples(danbooru, saved=saved, post_count={"old_tag": 60_000}.get)
    assert found.count("old_tag") == 1
    assert saved.rows == {}
    assert found.count("old_tag") == 1
    assert len(danbooru.searches) == 4  # searched again: nothing was kept, in memory either


def test_the_post_count_comes_from_the_tag_database(tmp_path):
    from backend.app.sqlite_store import SqliteStore

    store = SqliteStore(tmp_path / "db.sqlite3")
    store.save_catalog_tags([{"name": "smile", "category": 0, "post_count": 4_362_431}], 1)
    assert store.catalog_post_count("smile") == 4_362_431
    assert store.catalog_post_count("some_artist") is None


def test_a_picture_asked_for_while_it_downloads_is_downloaded_once():
    started, release = threading.Event(), threading.Event()

    class Slow(Danbooru):
        def __call__(self, request: httpx.Request) -> httpx.Response:
            if request.url.path != "/posts.json":
                started.set()
                release.wait(5)
            return super().__call__(request)

    danbooru = Slow([post(1)])
    found = examples(danbooru, run_later=lambda job: threading.Thread(target=job).start())
    assert found.count("twin_braids") == 1
    assert started.wait(5)
    waiting = threading.Thread(target=lambda: found.image("twin_braids", 0))
    waiting.start()
    waiting.join(0.3)  # the page's request is now waiting on the prefetch's download
    release.set()
    waiting.join(5)
    assert found.image("twin_braids", 0) == (b"picture", "image/jpeg")
    assert len(danbooru.calls) == 2  # one search, one picture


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
