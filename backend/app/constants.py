"""Limits and lookup tables shared by the API modules."""

import re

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
DEFAULT_TAG_LIST_NAME = "預設"

# Danbooru's numeric tag categories, as returned by /tags.json.
DANBOORU_CATEGORIES = {0: "general", 1: "artist", 3: "copyright", 4: "character", 5: "meta"}
# Order used by "group" exports; subject-count tags (1girl, solo, ...) always come first.
CATEGORY_GROUP_RANK = {"character": 1, "copyright": 2, "artist": 3, "general": 4, "meta": 5}
SUBJECT_COUNT_TAG = re.compile(r"^(?:\d+\+?(?:girl|boy|other)s?|solo|no_humans|multiple_(?:girls|boys|others))$")
