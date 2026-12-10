import httpx
import pytest

from backend.app.danbooru import DanbooruDownloader
from backend.app.errors import DanbooruUnavailable


def downloader(handler, sleeps: list[float] | None = None, page_size: int = 2) -> DanbooruDownloader:
    client = httpx.Client(transport=httpx.MockTransport(handler))
    result = DanbooruDownloader(client, sleep=(sleeps.append if sleeps is not None else lambda _: None))
    result.page_size = page_size
    return result


def test_tag_pages_follow_the_id_cursor_until_a_short_page():
    pages = {
        "b999999999": [{"id": 9, "name": "a", "category": 0, "post_count": 5}, {"id": 7, "name": "b", "category": 0, "post_count": 3}],
        "b7": [{"id": 4, "name": "c", "category": 5, "post_count": 1}],
    }
    seen: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(dict(request.url.params))
        return httpx.Response(200, json=pages[request.url.params["page"]])

    result = list(downloader(handler).tag_pages("0,5", 1))

    assert [[tag["name"] for tag in page] for page in result] == [["a", "b"], ["c"]]
    assert seen[0]["search[category]"] == "0,5"
    assert seen[0]["search[post_count]"] == ">=1"
    assert [params["page"] for params in seen] == ["b999999999", "b7"]


def test_rate_limiting_is_waited_out():
    answers = iter([httpx.Response(429), httpx.Response(200, json=[{"id": 1, "antecedent_name": "x", "consequent_name": "y"}])])
    sleeps: list[float] = []

    result = list(downloader(lambda request: next(answers), sleeps).alias_pages("0,5"))

    assert result == [[("x", "y")]]
    assert sleeps == [5]


def test_a_persistent_failure_raises_danbooru_unavailable():
    with pytest.raises(DanbooruUnavailable):
        list(downloader(lambda request: httpx.Response(503)).other_name_pages("0,5", 1))
