"""The Tag Browser: Danbooru's ``tag_group:`` wiki pages arranged on shelves for click-to-pick browsing (ADR 0014).

The local Tag Database already stores every tag group page's sections (ADR 0013). This module only says how
to present them: which shelf each page sits on, its Chinese label, and which pages are left out because
they list copyrights, games or companies rather than tags anyone would put in a prompt. A page Danbooru
adds later stays hidden until it is placed here, so nothing unexpected appears on a shelf.

Standard library only.
"""

from __future__ import annotations

from dataclasses import dataclass

# Only general and meta tags are browsed; the pages also link characters and copyrights.
BROWSE_CATEGORIES = (0, 5)
# Tags below this were never translated (TRANSLATION_MIN_POSTS) and rarely mean much to a model.
BROWSE_MIN_POSTS = 100
PAGE_PREFIX = "tag_group:"


@dataclass(frozen=True)
class Shelf:
    key: str
    label: str
    # The Tag Group that colors the shelf, and the curated groups offered as its 「常用」 page.
    group: str
    curated: tuple[str, ...]
    # (page id without the tag_group: prefix, Chinese label), in display order.
    pages: tuple[tuple[str, str], ...]


SHELVES: tuple[Shelf, ...] = (
    Shelf("people", "人物", "subject", ("subject",), (
        ("character_count", "人數"),
        ("people", "人物類型"),
        ("jobs", "職業"),
        ("family_relationships", "家人關係"),
        ("groups", "團體"),
        ("gender_nonconformity", "性別表現"),
        ("transgender", "跨性別"),
    )),
    Shelf("hair", "頭髮", "hair", ("hair",), (
        ("hair_color", "髮色"),
        ("hair_styles", "髮型"),
        ("hair", "頭髮其他"),
    )),
    Shelf("face", "臉與表情", "expression", ("eyes", "expression"), (
        ("eyes_tags", "眼睛"),
        ("face_tags", "臉部表情"),
        ("ears_tags", "耳朵"),
        ("makeup", "化妝"),
    )),
    Shelf("body", "身體", "body", ("body",), (
        ("body_parts", "身體部位"),
        ("skin_color", "膚色"),
        ("breasts_tags", "胸部"),
        ("ass", "臀部"),
        ("shoulders", "肩膀"),
        ("hands", "手"),
        ("feet", "腳"),
        ("wings", "翅膀"),
    )),
    Shelf("clothing", "服裝", "clothing", ("clothing",), (
        ("attire", "服裝"),
        ("headwear", "帽子頭飾"),
        ("neck_and_neckwear", "頸部與領飾"),
        ("sleeves", "袖子"),
        ("handwear", "手套"),
        ("legwear", "襪子與腿部"),
        ("cultural_clothing", "傳統服飾"),
        ("fashion_style", "時尚風格"),
        ("prints", "印花"),
        ("patterns", "花紋"),
    )),
    Shelf("accessory", "飾品", "accessory", ("accessory",), (
        ("accessories", "飾品"),
        ("eyewear", "眼鏡"),
    )),
    Shelf("pose", "動作姿勢", "pose", ("pose",), (
        ("posture", "姿勢"),
        ("gestures", "手勢"),
        ("holding_tags", "拿著東西"),
        ("verbs_and_gerunds", "動作"),
        ("covering", "遮住"),
        ("dances", "舞蹈"),
    )),
    Shelf("composition", "構圖與畫風", "composition", ("composition", "style"), (
        ("image_composition", "構圖"),
        ("focus_tags", "焦點"),
        ("lighting", "光線"),
        ("colors", "顏色"),
        ("visual_aesthetic", "視覺風格"),
        ("artistic_license", "改編設定"),
        ("text", "文字"),
        ("censorship", "遮蔽"),
        ("theme", "主題"),
        ("subjective", "主觀印象"),
    )),
    Shelf("background", "背景場景", "background", ("background",), (
        ("backgrounds", "背景"),
        ("locations", "地點"),
        ("real_world_locations", "真實地點"),
        ("water", "水"),
        ("fire", "火"),
        ("doors_and_gates", "門"),
        ("holidays_and_celebrations", "節日"),
        ("history", "歷史"),
    )),
    Shelf("object", "物件", "object", ("object",), (
        ("food_tags", "食物"),
        ("flowers", "花"),
        ("technology", "科技產品"),
        ("audio_tags", "音樂與音響"),
        ("symbols", "符號"),
        ("sports", "運動"),
        ("cards", "卡牌"),
        ("board_games", "桌遊"),
    )),
    Shelf("creatures", "動物與生物", "object", (), (
        ("cats", "貓"),
        ("dogs", "狗"),
        ("birds", "鳥"),
        ("legendary_creatures", "傳說生物"),
    )),
    Shelf("adult", "成人", "other", (), (
        ("nudity", "裸露"),
        ("sexual_attire", "情趣服裝"),
        ("sex_acts", "性行為"),
        ("sexual_positions", "體位"),
        ("sex_objects", "情趣用品"),
        ("bdsm_and_torture", "BDSM"),
        ("pussy", "私處"),
        ("simulated_sex_acts", "模擬性行為"),
    )),
    Shelf("meta", "其他", "other", (), (
        ("metatags", "中繼 Tag"),
        ("phrases", "台詞片語"),
        ("fine_art_parody", "名畫惡搞"),
    )),
)

# Pages deliberately left off the shelves: lists of copyrights, games, companies or software, or tags that
# describe the post rather than the picture.
EXCLUDED_PAGES = frozenset({
    "companies_and_brand_names",
    "drawing_software",
    "fighting_games",
    "platform_games",
    "role-playing_games",
    "shooter_games",
    "video_game",
    "visual_novel_games",
    "pixiv_projects",
    "japanese_dialects",
    "year_tags",
})

PAGE_LABELS = {page: label for shelf in SHELVES for page, label in shelf.pages}


def page_title(page: str) -> str:
    """The stored page title (tag_group:hair_styles) of a page id (hair_styles)."""
    return f"{PAGE_PREFIX}{page}"


def section_order(section: str) -> int:
    """Stored sections are "<index>:<heading>"; the index keeps the wiki page's order."""
    index = section.split(":", 1)[0]
    return int(index) if index.isdigit() else 0
