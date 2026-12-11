import threading

import pytest
from fastapi.testclient import TestClient

from backend.app.errors import DanbooruUnavailable
from backend.app.main import create_app
from backend.app.runtime import SqliteStore
from backend.app.tag_database import (
    AiGate,
    LocalTagGateway,
    SwitchingGateway,
    TagDatabaseService,
)
from tests.fakes import EmptyGateway, NoopAiProvider

GENERAL = [
    {"name": "long_hair", "category": 0, "post_count": 5000},
    {"name": "very_long_hair", "category": 0, "post_count": 1500},
    {"name": "hair_ornament", "category": 0, "post_count": 3000},
    {"name": "longcat", "category": 0, "post_count": 3},
    {"name": "school_uniform", "category": 0, "post_count": 4000},
    {"name": "highres", "category": 5, "post_count": 9000},
]
NAMED = [{"name": "hatsune_miku", "category": 4, "post_count": 800}]


class FakeDownloader:
    def __init__(self, general=GENERAL, named=NAMED, fail_at: str | None = None):
        self.general = general
        self.named = named
        self.fail_at = fail_at

    def tag_pages(self, categories: str, min_posts: int):
        if self.fail_at == "tags":
            raise DanbooruUnavailable("ConnectError")
        yield list(self.general if categories == "0,5" else self.named)

    def alias_pages(self, categories: str):
        if categories == "0,5":
            yield [("long_hairs", "long_hair"), ("seifuku", "school_uniform"), ("orphan", "missing_tag")]
        else:
            yield [("miku", "hatsune_miku")]

    def other_name_pages(self, categories: str, min_posts: int):
        if self.fail_at == "other_names":
            raise DanbooruUnavailable("ConnectError")
        if categories == "0,5":
            yield [("long_hair", ["长发", "長髮", "ロングヘア"]), ("school_uniform", ["学生服", "校服"])]
        else:
            yield [("hatsune_miku", ["初音未来", "初音ミク"])]

    def implication_pages(self, categories: str):
        yield []

    def tag_group_pages(self):
        yield []


class TranslatingAi(NoopAiProvider):
    def __init__(self, fail: bool = False, skip: tuple[str, ...] = ()):
        self.calls: list[list[str]] = []
        self.fail = fail
        self.skip = skip

    def localize_tags(self, tags: list[str]):
        self.calls.append(list(tags))
        if self.fail:
            raise RuntimeError("down")
        return [{"name": tag, "chinese_name": f"中文{tag}", "description": ""} for tag in tags if tag not in self.skip]


def make(tmp_path, downloader=None, ai=None, clock=lambda: 1000.0):
    store = SqliteStore(tmp_path / "db.sqlite3")
    service = TagDatabaseService(
        store, downloader or FakeDownloader(), ai or TranslatingAi(), AiGate(), clock=clock, retry_delay=0
    )
    return store, service


def test_a_complete_sync_makes_the_database_ready_and_keeps_only_aliases_to_known_tags(tmp_path):
    store, service = make(tmp_path)
    assert not service.is_ready()

    assert service.sync()

    assert service.is_ready()
    counts = store.catalog_counts()
    assert counts["tags"] == 7
    assert counts["aliases"] == 3  # the alias to missing_tag is dropped
    assert store.get_catalog_state()["last_synced_at"] == "1000.0"


def test_a_failed_first_sync_does_not_switch_to_offline(tmp_path):
    _, service = make(tmp_path, FakeDownloader(fail_at="other_names"))

    assert not service.sync()

    assert not service.is_ready()
    assert service.status()["sync"]["state"] == "failed"


def test_a_failed_update_keeps_the_previous_snapshot(tmp_path):
    store, service = make(tmp_path)
    service.sync()
    service._downloader = FakeDownloader(general=GENERAL[:1], fail_at="other_names")

    assert not service.sync()

    assert service.is_ready()
    assert store.catalog_counts()["tags"] == 7


def test_a_complete_update_prunes_tags_danbooru_no_longer_lists(tmp_path):
    store, service = make(tmp_path)
    service.sync()
    service._downloader = FakeDownloader(general=GENERAL[:2])

    assert service.sync()

    assert [item["name"] for item in store.lookup_catalog(["long_hair", "school_uniform", "hatsune_miku"])] == [
        "long_hair",
        "hatsune_miku",
    ]
    assert store.search_catalog("seifuku") == []


def test_local_search_ranks_exact_alias_other_names_and_prefixes(tmp_path):
    store, service = make(tmp_path)
    service.sync()
    store.save_localizations([{"name": "very_long_hair", "chinese_name": "超長髮"}], provider="strata", model="m")

    def names(query: str) -> list[str]:
        return [item["name"] for item in store.search_catalog(query)]

    assert names("long hair")[0] == "long_hair"
    assert names("long_hairs") == ["long_hair"]
    assert names("長髮") == ["long_hair", "very_long_hair"]  # other name, then a Chinese name containing it
    assert names("长发") == ["long_hair", "very_long_hair"]  # Simplified finds the Traditional names too (ADR 0019)
    assert names("初音") == ["hatsune_miku"]
    assert names("miku") == ["hatsune_miku"]
    assert names("long") == ["long_hair", "longcat", "very_long_hair"]  # name prefix by post count, then word prefix
    assert names("hair")[:2] == ["hair_ornament", "long_hair"]  # name prefix, then word prefix
    assert store.search_catalog("seifuku")[0]["source"] == "danbooru_other_name"


def test_switching_gateway_stays_online_until_ready(tmp_path):
    store, service = make(tmp_path)
    gateway = SwitchingGateway(LocalTagGateway(store), EmptyGateway(), service.is_ready)

    assert gateway.verify_tags(["artist_name"]) == [{"name": "artist_name", "category": "general", "post_count": 10}]
    service.sync()
    assert gateway.verify_tags(["artist_name", "long_hair"]) == [
        {"name": "long_hair", "category": 0, "post_count": 5000}
    ]


def test_translation_covers_popular_general_tags_without_touching_existing_chinese(tmp_path):
    ai = TranslatingAi(skip=("hair_ornament",))
    store, service = make(tmp_path, ai=ai)
    service.sync()
    store.save_localizations([{"name": "long_hair", "chinese_name": "我自己的長髮"}], provider="strata", model="m")

    while service.translate_batch():
        pass

    translated = store.get_localizations(["long_hair", "school_uniform", "very_long_hair", "longcat", "hatsune_miku"])
    assert translated["long_hair"]["chinese_name"] == "我自己的長髮"
    assert set(translated) == {"long_hair", "school_uniform", "very_long_hair"}
    # Most-used first, five at a time for the local model; a tag it keeps missing is given up after two tries.
    assert ai.calls == [
        ["school_uniform", "hair_ornament", "very_long_hair"],
        ["hair_ornament"],
    ]
    progress = service.status()["translation"]
    assert (progress["done"], progress["total"], progress["failed"]) == (3, 4, 1)


def test_remote_providers_get_bigger_batches_sent_four_at_a_time(tmp_path):
    store, service = make(tmp_path)
    service.sync()
    store.update({"inference_provider": "openrouter"})
    general = [{"name": f"tag_{index}", "category": 0, "post_count": 200 + index} for index in range(120)]
    store.save_catalog_tags(general, 1)

    service.translate_batch()

    # 4 known general tags + 120 new ones; the first round takes the 100 most used, 25 per request.
    assert sorted(len(call) for call in service._ai.calls) == [25, 25, 25, 25]
    assert service.status()["translation"]["done"] == 100


class BlockingAi(TranslatingAi):
    """Every request waits until all four have arrived, which only happens if they are sent together."""

    def __init__(self):
        super().__init__()
        self.barrier = threading.Barrier(4, timeout=5)

    def localize_tags(self, tags: list[str]):
        self.barrier.wait()
        return super().localize_tags(tags)


def test_the_four_requests_of_a_round_run_at_the_same_time(tmp_path):
    store, service = make(tmp_path, ai=BlockingAi())
    service.sync()
    store.update({"inference_provider": "gemini"})
    store.save_catalog_tags([{"name": f"tag_{i}", "category": 0, "post_count": 200 + i} for i in range(120)], 1)

    assert service.translate_batch()  # would raise BrokenBarrierError (a failed round) if sent one by one
    assert len(service._ai.calls) == 4


class FlakyAi(TranslatingAi):
    """Fails the batch containing one tag the first time it is asked."""

    def __init__(self, flaky: str):
        super().__init__()
        self.flaky = flaky
        self.failed_once = False
        self.lock = threading.Lock()

    def localize_tags(self, tags: list[str]):
        with self.lock:
            fail = self.flaky in tags and not self.failed_once
            self.failed_once = self.failed_once or fail
        if fail:
            self.calls.append(list(tags))
            raise RuntimeError("timeout")
        return super().localize_tags(tags)


def test_only_the_failed_batch_of_a_round_is_retried(tmp_path):
    ai = FlakyAi("tag_10")
    store, service = make(tmp_path, ai=ai)
    service.sync()
    store.update({"inference_provider": "openrouter"})
    store.save_catalog_tags([{"name": f"tag_{i}", "category": 0, "post_count": 200 + i} for i in range(100)], 1)

    assert service.translate_batch()

    assert len(ai.calls) == 5  # four batches, then the failed one again
    assert service.status()["translation"]["done"] == 100


def test_translation_gives_up_after_repeated_failures_and_resumes_on_request(tmp_path):
    ai = TranslatingAi(fail=True)
    store, service = make(tmp_path, ai=ai)
    service.sync()

    assert not service.translate_batch()
    assert service.status()["translation"]["state"] == "failed"
    assert len(ai.calls) == 3
    assert not service.translate_batch()

    ai.fail = False
    service.resume_translation()
    assert service.translate_batch()


def test_pausing_translation_is_remembered(tmp_path):
    store, service = make(tmp_path)
    service.sync()
    service.pause_translation()

    _, restarted = make(tmp_path)
    assert not restarted.translate_batch()
    assert restarted.status()["translation"]["state"] == "paused"


def test_an_old_snapshot_is_updated_on_the_next_pass(tmp_path):
    now = [1000.0]
    downloader = FakeDownloader()
    store, service = make(tmp_path, downloader=downloader, clock=lambda: now[0])
    service.run_once()
    assert store.get_catalog_state()["last_synced_at"] == "1000.0"

    now[0] += 8 * 24 * 3600
    service.run_once()

    assert store.get_catalog_state()["last_synced_at"] == str(now[0])


def test_background_work_waits_for_interactive_ai_calls():
    gate = AiGate()
    order: list[str] = []
    with gate.interactive():
        worker = threading.Thread(target=lambda: _background(gate, order))
        worker.start()
        worker.join(0.2)
        order.append("interactive done")
    worker.join(2)
    assert order == ["interactive done", "background"]


def _background(gate: AiGate, order: list[str]) -> None:
    with gate.background():
        order.append("background")


@pytest.fixture
def offline_client(tmp_path):
    store, service = make(tmp_path)
    service.sync()
    gateway = SwitchingGateway(LocalTagGateway(store), EmptyGateway(), service.is_ready)
    return TestClient(
        create_app(
            danbooru_gateway=gateway,
            ai_provider=NoopAiProvider(),
            localization_store=store,
            tag_database_service=service,
        )
    )


def test_search_answers_from_the_local_database(offline_client):
    candidates = offline_client.post("/api/search", json={"query": "長髮"}).json()["candidates"]

    assert candidates[0]["name"] == "long_hair"
    assert candidates[0]["group"] == "hair"


def test_related_tags_explain_they_are_unavailable_offline(offline_client):
    response = offline_client.post("/api/related-tags", json={"tag": "long_hair"})

    assert response.status_code == 409
    assert "離線" in response.json()["detail"]


def test_status_reports_readiness_and_translation_progress(offline_client):
    status = offline_client.get("/api/tag-database").json()

    assert status["ready"] is True
    assert status["counts"]["tags"] == 7
    assert status["translation"]["total"] == 4


def test_apps_without_the_service_report_it_unavailable():
    client = TestClient(create_app(danbooru_gateway=EmptyGateway(), ai_provider=NoopAiProvider()))

    assert client.get("/api/tag-database").json() == {"available": False, "ready": False, "standalone": False}


class InterruptingAi(TranslatingAi):
    """Calls back into the service while a batch is in flight, as the UI would."""

    def __init__(self, during):
        super().__init__()
        self.during = during

    def localize_tags(self, tags: list[str]):
        if len(self.calls) == 0:
            self.during()
        return super().localize_tags(tags)


def test_a_manual_update_interrupts_translation_after_the_current_batch(tmp_path):
    holder = {}
    ai = InterruptingAi(lambda: holder["service"].request_sync())
    store, service = make(tmp_path, ai=ai)
    holder["service"] = service
    service.sync()
    store.update({"inference_provider": "gemini"})
    store.save_catalog_tags([{"name": f"tag_{i}", "category": 0, "post_count": 200 + i} for i in range(160)], 1)

    service.run_once()  # finishes the round in flight (four requests), then stops for the requested update

    assert len(ai.calls) == 4
    assert service._needs_sync()


def test_pausing_during_a_batch_stops_after_it(tmp_path):
    holder = {}
    ai = InterruptingAi(lambda: holder["service"].pause_translation())
    store, service = make(tmp_path, ai=ai)
    holder["service"] = service
    service.sync()

    service.run_once()

    assert len(ai.calls) == 1
    assert service.status()["translation"]["state"] == "paused"


HAIR_STYLES = """[See [[tag groups]].]

h4#length. Length and volume

* !post #1: [[very short hair]] - hair that does not go past the jaw
* [[long hair]]
* [[Very long hair|very long]]

h6#tied. Tied hair

* [[twintails]]
** [[low twintails]]
* [[ponytail]]
* [[seifuku]] ([[side ponytail]])

h4#related. Related tag groups

* [[tag group:hair color]]
* [[hair ornament]]
"""

SIMILAR_GENERAL = GENERAL + [
    {"name": name, "category": 0, "post_count": count}
    for name, count in [
        ("very_short_hair", 800),
        ("twintails", 6000),
        ("low_twintails", 900),
        ("ponytail", 5500),
        ("side_ponytail", 1200),
        ("long_sleeves", 9000),
        ("animal_ears", 8000),
        ("cat_ears", 4000),
        ("fox_ears", 2000),
        ("rabbit_ears", 2500),
        ("cat_tail", 1500),
        ("lonely_tag", 50),
    ]
]


class SimilarDownloader(FakeDownloader):
    def __init__(self):
        super().__init__(general=SIMILAR_GENERAL)

    def implication_pages(self, categories: str):
        if categories == "0,5":
            yield [("cat_ears", "animal_ears"), ("fox_ears", "animal_ears"), ("rabbit_ears", "animal_ears")]

    def tag_group_pages(self):
        yield [("tag_group:hair_styles", HAIR_STYLES)]


def similar_names(service, tag: str) -> list[str]:
    return [item["name"] for item in service.similar_tags(tag)]


def test_similar_tags_wait_for_a_snapshot_with_similarity_data(tmp_path):
    from backend.app.errors import SimilarTagsUnavailable

    store, service = make(tmp_path, SimilarDownloader())
    with pytest.raises(SimilarTagsUnavailable):
        service.similar_tags("long_hair")

    service.sync()
    store.set_catalog_state({"format": "1"})  # a snapshot written by the previous version

    with pytest.raises(SimilarTagsUnavailable):
        service.similar_tags("long_hair")
    assert service._needs_sync()
    assert service.status()["similar_ready"] is False


def test_similar_tags_use_group_pages_implications_and_rare_shared_words(tmp_path):
    store, service = make(tmp_path, SimilarDownloader())
    service.sync()

    long_hair = service.similar_tags("long_hair")
    names = [item["name"] for item in long_hair]
    # Same section of the hair styles page first; a shared common word alone ranks low.
    assert names[:2] == ["very_long_hair", "very_short_hair"]
    assert names.index("long_sleeves") > names.index("very_short_hair")
    assert long_hair[0]["source"] == "local_similar"
    assert "hair styles" in long_hair[1]["similarity_reason"]

    # The same bullet is the strongest tie; a link to an alias (seifuku) resolves to its tag.
    assert similar_names(service, "twintails")[0] == "low_twintails"
    assert "side_ponytail" in similar_names(service, "ponytail")
    # Implication siblings and the parent, then words.
    cat = similar_names(service, "cat_ears")
    assert set(cat[:3]) == {"animal_ears", "fox_ears", "rabbit_ears"}
    assert "cat_tail" in cat


def test_similar_tags_accept_aliases_and_return_nothing_without_evidence(tmp_path):
    _, service = make(tmp_path, SimilarDownloader())
    service.sync()

    assert similar_names(service, "long_hairs")[:1] == ["very_long_hair"]
    assert similar_names(service, "lonely_tag") == []
    assert similar_names(service, "not_in_the_database") == []


def test_links_in_related_sections_and_other_wiki_pages_are_ignored(tmp_path):
    store, service = make(tmp_path, SimilarDownloader())
    service.sync()

    assert "hair_ornament" not in similar_names(service, "long_hair")[:3]
    assert store.catalog_counts()["grouped_tags"] == 8
