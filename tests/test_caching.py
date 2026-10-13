import pytest

from backend.app.runtime import CachingAiProvider, CachingGateway, TtlCache


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


class CountingGateway:
    def __init__(self) -> None:
        self.verified: list[list[str]] = []
        self.searches = 0
        self.related = 0
        self.fail = False

    def search_tags(self, query: str):
        self.searches += 1
        if self.fail:
            raise RuntimeError("down")
        return [{"name": query, "source": "danbooru_direct"}]

    def related_tags(self, tag: str, order: str = "cosine"):
        self.related += 1
        return [{"name": f"{tag}_friend", "source": "danbooru_related"}]

    def verify_tags(self, names: list[str]):
        self.verified.append(list(names))
        if self.fail:
            raise RuntimeError("down")
        return [{"name": name, "category": 0, "post_count": 10} for name in names if name != "ghost"]


def test_ttl_cache_expires_entries_and_evicts_the_least_recently_used():
    clock = Clock()
    cache = TtlCache(10, max_entries=2, clock=clock)
    cache.set("a", 1)
    cache.set("b", 2)
    assert cache.get("a") == (True, 1)
    cache.set("c", 3)
    assert cache.get("b") == (False, None)
    clock.now = 11
    assert cache.get("a") == (False, None)


def test_gateway_cache_answers_repeated_searches_without_a_second_request():
    inner = CountingGateway()
    gateway = CachingGateway(inner, clock=Clock())

    first = gateway.search_tags("Blue Eyes")
    first[0]["name"] = "mutated"
    second = gateway.search_tags("blue eyes")
    gateway.related_tags("blue_eyes", "cosine")
    gateway.related_tags("blue_eyes", "cosine")

    assert second[0]["name"] == "Blue Eyes"
    assert inner.searches == 1
    assert inner.related == 1


def test_gateway_cache_verifies_each_tag_once_and_only_asks_for_the_unknown_ones():
    inner = CountingGateway()
    gateway = CachingGateway(inner, clock=Clock())

    assert [tag["name"] for tag in gateway.verify_tags(["a", "b"])] == ["a", "b"]
    assert [tag["name"] for tag in gateway.verify_tags(["b", "c", "a"])] == ["b", "c", "a"]

    assert inner.verified == [["a", "b"], ["c"]]


def test_gateway_cache_remembers_missing_tags_only_briefly():
    clock = Clock()
    inner = CountingGateway()
    gateway = CachingGateway(inner, ttl=600, missing_ttl=60, clock=clock)

    assert gateway.verify_tags(["ghost"]) == []
    assert gateway.verify_tags(["ghost"]) == []
    clock.now = 61
    gateway.verify_tags(["ghost"])

    assert inner.verified == [["ghost"], ["ghost"]]


def test_gateway_cache_never_stores_failures():
    inner = CountingGateway()
    gateway = CachingGateway(inner, clock=Clock())
    inner.fail = True

    with pytest.raises(RuntimeError):
        gateway.search_tags("blue")
    with pytest.raises(RuntimeError):
        gateway.verify_tags(["blue"])
    inner.fail = False

    assert gateway.search_tags("blue")[0]["name"] == "blue"
    assert gateway.verify_tags(["blue"])[0]["name"] == "blue"


class Settings:
    def __init__(self) -> None:
        self.values = {"inference_provider": "strata", "strata_model": "m1", "gemini_model": "g1"}

    def get(self):
        return dict(self.values)


class CountingAi:
    def __init__(self) -> None:
        self.calls: list[tuple[str, object]] = []
        self.translated: set[str] = set()
        self.fail = False

    def infer_candidates(self, query: str):
        self.calls.append(("candidates", query))
        return [{"name": "school_uniform"}] if query != "nothing" else []

    def infer_similar_tags(self, tag: str):
        self.calls.append(("similar", tag))
        return [{"name": "x"}]

    def infer_scene_tags(self, text: str):
        self.calls.append(("scene", text))
        return [{"name": "y"}]

    def localize_tags(self, tags: list[str]):
        self.calls.append(("localize", list(tags)))
        if self.fail:
            raise RuntimeError("down")
        return [{"name": tag, "chinese_name": "中"} for tag in tags if tag in self.translated]


def test_ai_cache_repeats_no_inference_but_keys_on_provider_and_model():
    settings = Settings()
    inner = CountingAi()
    ai = CachingAiProvider(inner, settings, clock=Clock())

    ai.infer_candidates("制服")
    ai.infer_candidates("制服")
    ai.infer_similar_tags("a")
    ai.infer_scene_tags("b")
    ai.infer_scene_tags("b")
    settings.values["strata_model"] = "m2"
    ai.infer_candidates("制服")

    assert [call[0] for call in inner.calls] == ["candidates", "similar", "scene", "candidates"]


def test_ai_cache_does_not_remember_empty_answers():
    inner = CountingAi()
    ai = CachingAiProvider(inner, Settings(), clock=Clock())

    ai.infer_candidates("nothing")
    ai.infer_candidates("nothing")

    assert len(inner.calls) == 2


def test_localization_misses_cool_down_but_errors_do_not():
    clock = Clock()
    inner = CountingAi()
    inner.translated = {"good"}
    ai = CachingAiProvider(inner, Settings(), miss_cooldown=600, clock=clock)

    # A batch that drops a tag does not count: the route retries it on its own.
    assert [item["name"] for item in ai.localize_tags(["good", "odd"])] == ["good"]
    assert ai.localize_tags(["odd"]) == []
    assert ai.localize_tags(["odd"]) == []
    assert inner.calls == [("localize", ["good", "odd"]), ("localize", ["odd"])]

    clock.now = 601
    ai.localize_tags(["odd"])
    assert inner.calls[-1] == ("localize", ["odd"])
    assert len(inner.calls) == 3

    inner.fail = True
    with pytest.raises(RuntimeError):
        ai.localize_tags(["new"])
    inner.fail = False
    inner.translated.add("new")
    assert [item["name"] for item in ai.localize_tags(["new"])] == ["new"]


def test_the_single_tag_retry_after_a_dropped_batch_still_reaches_the_provider():
    from fastapi.testclient import TestClient

    from backend.app.main import create_app
    from tests.fakes import EmptyGateway

    class DropsOneInABatch(CountingAi):
        def localize_tags(self, tags: list[str]):
            self.calls.append(("localize", list(tags)))
            return [
                {"name": tag, "chinese_name": "中", "description": ""}
                for tag in tags
                if tag != "stubborn" or len(tags) == 1
            ]

    inner = DropsOneInABatch()
    client = TestClient(
        create_app(danbooru_gateway=EmptyGateway(), ai_provider=CachingAiProvider(inner, Settings(), clock=Clock()))
    )

    body = client.post("/api/localizations", json={"tags": ["a", "stubborn", "b"]}).json()

    assert body["missing_tags"] == []
    assert [item["name"] for item in body["localizations"]] == ["a", "stubborn", "b"]
    assert inner.calls == [("localize", ["a", "stubborn", "b"]), ("localize", ["stubborn"])]


def test_gateway_reuses_stored_post_counts_across_restarts_until_they_go_stale(tmp_path):
    from backend.app.runtime import SqliteStore

    store = SqliteStore(tmp_path / "app.sqlite3")
    wall = Clock()
    wall.now = 1_000_000.0
    first_inner = CountingGateway()
    CachingGateway(first_inner, stats_store=store, wall_clock=wall).verify_tags(["a", "ghost"])
    assert first_inner.verified == [["a", "ghost"]]

    # A new process: empty memory cache, same database.
    wall.now += 3600
    second_inner = CountingGateway()
    second = CachingGateway(second_inner, stats_store=store, wall_clock=wall)
    assert [tag["name"] for tag in second.verify_tags(["a"])] == ["a"]
    assert second_inner.verified == []
    # Tags Danbooru did not return are not persisted, so they are asked again.
    second.verify_tags(["ghost"])
    assert second_inner.verified == [["ghost"]]

    wall.now += 25 * 3600
    third_inner = CountingGateway()
    CachingGateway(third_inner, stats_store=store, wall_clock=wall).verify_tags(["a"])
    assert third_inner.verified == [["a"]]
