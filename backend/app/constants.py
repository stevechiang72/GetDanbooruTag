"""Limits and lookup tables shared by the API modules."""

import re
from typing import Literal

LOCALIZATION_REQUEST_LIMIT = 20
LOCALIZATION_BATCH_SIZE = 5
LOCALIZATION_WARNING = "中文資料暫時無法產生"
AI_UNAVAILABLE_DETAIL = "無法連線至目前選擇的 AI 服務。請查看本機錯誤報告。"
DANBOORU_UNAVAILABLE_DETAIL = "暫時無法連線至 Danbooru，請稍後再試。"
CATEGORY_LOOKUP_BATCH_SIZE = 100
# After Danbooru fails, degraded exports skip category lookups this long instead of paying the timeout again.
CATEGORY_LOOKUP_OUTAGE_PAUSE = 60
IMAGE_IMPORT_LIMIT_BYTES = 25 * 1024 * 1024
SCENE_DESCRIPTION_LIMIT = 500
RARE_TAG_POST_COUNT = 100  # fewer posts than this and Danbooru-trained models rarely know the tag
PROMPT_AFFIX_LIMIT = 2000
TAG_LIST_NAME_LIMIT = 60
RECENT_TAG_LIMIT = 40  # Recent Tags keeps only the newest this many (ADR 0016)
DEFAULT_TAG_LIST_NAME = "預設"

# Danbooru's numeric tag categories, as returned by /tags.json.
DANBOORU_CATEGORIES = {0: "general", 1: "artist", 3: "copyright", 4: "character", 5: "meta"}
# Subject-count tags (1girl, solo, ...) come first in grouped exports; see tag_groups.py for the order.
SUBJECT_COUNT_TAG = re.compile(r"^(?:\d+\+?(?:girl|boy|other)s?|solo|no_humans|multiple_(?:girls|boys|others))$")

# Local Tag Database (ADR 0011): which Danbooru tags are downloaded, and which get translated in the background.
TAG_DATABASE_GENERAL_CATEGORIES = "0,5"  # general and meta: every tag with at least one post
TAG_DATABASE_GENERAL_MIN_POSTS = 1
TAG_DATABASE_NAMED_CATEGORIES = "3,4"  # copyright and character: only well-known ones, never translated
TAG_DATABASE_NAMED_MIN_POSTS = 100
TAG_DATABASE_MAX_AGE = 7 * 24 * 3600  # seconds before an automatic update
TRANSLATION_CATEGORY = 0
TRANSLATION_MIN_POSTS = 100
TRANSLATION_MAX_ATTEMPTS = 2
# Tags per translation request in the background job and the most localize_tags accepts per provider.
TRANSLATION_BATCH_SIZES = {"strata": 5, "gemini": 25, "openrouter": 25}
# Requests the background translation sends at once: a local model runs one inference at a time, remote APIs
# answer several in parallel.
TRANSLATION_CONCURRENCY = {"strata": 1, "gemini": 4, "openrouter": 4}

# AI providers the user can select (ADR 0001, 0012) and how the UI and messages name them.
ProviderName = Literal["strata", "gemini", "openrouter"]
PROVIDER_NAMES: dict[str, str] = {"strata": "本機 Strata", "gemini": "Gemini", "openrouter": "OpenRouter"}
OPENROUTER_API = "https://openrouter.ai/api/v1"
DEFAULT_OPENROUTER_MODEL = "google/gemini-2.5-flash"
