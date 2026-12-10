"""Tag Groups: finer categories for every tag that is not a character, copyright or artist tag.

Danbooru only says "general" for most tags. This module splits them into groups such as hair,
eyes, clothing or pose with a local, deterministic rule table (ADR 0010): no network, no AI, so
the same tag always lands in the same group and grouped exports keep working offline. Tags the
rules do not recognize go to "other". It also holds the curated tags the browse panel offers.

Standard library only; the group order here is also the order of grouped Prompt String exports.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .constants import DANBOORU_CATEGORIES, SUBJECT_COUNT_TAG

# (key, Chinese label) in display and export order.
GROUPS: list[tuple[str, str]] = [
    ("subject", "人數"),
    ("character", "角色"),
    ("copyright", "作品"),
    ("artist", "畫師"),
    ("hair", "頭髮"),
    ("eyes", "眼睛"),
    ("body", "身體"),
    ("expression", "表情"),
    ("clothing", "服裝"),
    ("accessory", "飾品"),
    ("pose", "動作姿勢"),
    ("composition", "構圖視角"),
    ("background", "背景場景"),
    ("object", "物件"),
    ("other", "其他"),
    ("style", "畫風品質"),
]
GROUP_ORDER = {key: index for index, (key, _) in enumerate(GROUPS)}
GROUP_LABELS = dict(GROUPS)

# Curated common tags per group for the browse panel, (tag, short Chinese name). At most 20 each,
# because one localization request takes at most 20 tags. Listing a tag here also fixes its group.
CATALOG: dict[str, list[tuple[str, str]]] = {
    "subject": [
        ("1girl", "一個女孩"),
        ("1boy", "一個男孩"),
        ("solo", "單人"),
        ("2girls", "兩個女孩"),
        ("2boys", "兩個男孩"),
        ("3girls", "三個女孩"),
        ("multiple_girls", "多個女孩"),
        ("multiple_boys", "多個男孩"),
        ("1other", "一個其他角色"),
        ("solo_focus", "單人為主"),
        ("no_humans", "沒有人物"),
    ],
    "hair": [
        ("long_hair", "長髮"),
        ("short_hair", "短髮"),
        ("medium_hair", "中長髮"),
        ("very_long_hair", "超長髮"),
        ("blonde_hair", "金髮"),
        ("black_hair", "黑髮"),
        ("brown_hair", "棕髮"),
        ("white_hair", "白髮"),
        ("grey_hair", "灰髮"),
        ("silver_hair", "銀髮"),
        ("blue_hair", "藍髮"),
        ("pink_hair", "粉紅髮"),
        ("red_hair", "紅髮"),
        ("purple_hair", "紫髮"),
        ("twintails", "雙馬尾"),
        ("ponytail", "馬尾"),
        ("braid", "辮子"),
        ("blunt_bangs", "齊瀏海"),
        ("ahoge", "呆毛"),
        ("hair_between_eyes", "眼間瀏海"),
    ],
    "eyes": [
        ("blue_eyes", "藍眼"),
        ("red_eyes", "紅眼"),
        ("green_eyes", "綠眼"),
        ("brown_eyes", "棕眼"),
        ("purple_eyes", "紫眼"),
        ("yellow_eyes", "黃眼"),
        ("black_eyes", "黑眼"),
        ("pink_eyes", "粉紅眼"),
        ("grey_eyes", "灰眼"),
        ("aqua_eyes", "水藍眼"),
        ("orange_eyes", "橙眼"),
        ("heterochromia", "異色瞳"),
        ("glowing_eyes", "發光的眼睛"),
        ("slit_pupils", "豎瞳"),
        ("symbol-shaped_pupils", "符號形瞳孔"),
        ("long_eyelashes", "長睫毛"),
        ("tsurime", "吊眼"),
        ("tareme", "垂眼"),
    ],
    "body": [
        ("breasts", "胸部"),
        ("small_breasts", "小胸"),
        ("medium_breasts", "中等胸部"),
        ("large_breasts", "大胸"),
        ("cleavage", "乳溝"),
        ("collarbone", "鎖骨"),
        ("navel", "肚臍"),
        ("midriff", "露腰"),
        ("bare_shoulders", "露肩"),
        ("thighs", "大腿"),
        ("animal_ears", "獸耳"),
        ("cat_ears", "貓耳"),
        ("fox_ears", "狐耳"),
        ("pointy_ears", "尖耳"),
        ("tail", "尾巴"),
        ("wings", "翅膀"),
        ("horns", "角"),
        ("fang", "虎牙"),
        ("dark_skin", "深色皮膚"),
        ("muscular", "肌肉發達"),
    ],
    "expression": [
        ("smile", "微笑"),
        ("light_smile", "淺笑"),
        ("grin", "露齒笑"),
        ("smirk", "得意的笑"),
        (":d", "張嘴笑"),
        ("blush", "臉紅"),
        ("open_mouth", "張嘴"),
        ("closed_mouth", "閉嘴"),
        ("closed_eyes", "閉眼"),
        ("one_eye_closed", "單眼閉上"),
        ("tears", "眼淚"),
        ("crying", "哭泣"),
        ("angry", "生氣"),
        ("frown", "皺眉"),
        ("pout", "嘟嘴"),
        ("surprised", "驚訝"),
        ("embarrassed", "難為情"),
        ("expressionless", "面無表情"),
        ("tongue_out", "吐舌"),
        ("sweat", "流汗"),
    ],
    "clothing": [
        ("school_uniform", "學生制服"),
        ("serafuku", "水手服"),
        ("shirt", "襯衫"),
        ("white_shirt", "白襯衫"),
        ("dress", "連身裙"),
        ("skirt", "裙子"),
        ("pleated_skirt", "百褶裙"),
        ("jacket", "夾克"),
        ("hoodie", "連帽衫"),
        ("sweater", "毛衣"),
        ("kimono", "和服"),
        ("maid", "女僕裝"),
        ("swimsuit", "泳裝"),
        ("bikini", "比基尼"),
        ("thighhighs", "過膝襪"),
        ("pantyhose", "褲襪"),
        ("shorts", "短褲"),
        ("gloves", "手套"),
        ("boots", "靴子"),
        ("detached_sleeves", "分離式袖子"),
    ],
    "accessory": [
        ("hair_ornament", "髮飾"),
        ("hair_ribbon", "髮帶"),
        ("hair_bow", "髮上蝴蝶結"),
        ("hairband", "髮箍"),
        ("hairclip", "髮夾"),
        ("hair_flower", "頭上的花"),
        ("hat", "帽子"),
        ("beret", "貝雷帽"),
        ("glasses", "眼鏡"),
        ("earrings", "耳環"),
        ("necklace", "項鍊"),
        ("choker", "頸圈"),
        ("bow", "蝴蝶結"),
        ("ribbon", "緞帶"),
        ("bowtie", "領結"),
        ("necktie", "領帶"),
        ("scarf", "圍巾"),
        ("headphones", "耳機"),
        ("jewelry", "首飾"),
        ("halo", "光環"),
    ],
    "pose": [
        ("standing", "站立"),
        ("sitting", "坐著"),
        ("lying", "躺著"),
        ("kneeling", "跪著"),
        ("squatting", "蹲著"),
        ("walking", "走路"),
        ("running", "奔跑"),
        ("arms_up", "雙手舉起"),
        ("arms_behind_back", "雙手放背後"),
        ("hand_on_hip", "手扠腰"),
        ("crossed_arms", "雙手抱胸"),
        ("crossed_legs", "翹腳"),
        ("v", "比 V"),
        ("outstretched_arms", "張開雙臂"),
        ("head_tilt", "歪頭"),
        ("holding", "拿著東西"),
        ("waving", "揮手"),
        ("leaning_forward", "身體前傾"),
        ("on_back", "仰躺"),
        ("stretching", "伸懶腰"),
    ],
    "composition": [
        ("looking_at_viewer", "看向觀眾"),
        ("looking_back", "回頭看"),
        ("looking_away", "看向別處"),
        ("looking_to_the_side", "看向旁邊"),
        ("facing_viewer", "面向觀眾"),
        ("upper_body", "上半身"),
        ("full_body", "全身"),
        ("cowboy_shot", "大腿以上"),
        ("portrait", "肖像"),
        ("close-up", "特寫"),
        ("from_above", "從上方"),
        ("from_below", "從下方"),
        ("from_side", "從側面"),
        ("from_behind", "從背後"),
        ("profile", "側臉"),
        ("dutch_angle", "傾斜鏡頭"),
        ("pov", "第一人稱視角"),
    ],
    "background": [
        ("simple_background", "簡單背景"),
        ("white_background", "白色背景"),
        ("gradient_background", "漸層背景"),
        ("outdoors", "戶外"),
        ("indoors", "室內"),
        ("sky", "天空"),
        ("cloud", "雲"),
        ("day", "白天"),
        ("night", "夜晚"),
        ("sunset", "夕陽"),
        ("beach", "海灘"),
        ("ocean", "海洋"),
        ("city", "城市"),
        ("classroom", "教室"),
        ("bedroom", "臥室"),
        ("forest", "森林"),
        ("cherry_blossoms", "櫻花"),
        ("snow", "雪"),
        ("rain", "雨"),
        ("scenery", "風景"),
    ],
    "object": [
        ("flower", "花"),
        ("food", "食物"),
        ("fruit", "水果"),
        ("book", "書"),
        ("weapon", "武器"),
        ("sword", "劍"),
        ("gun", "槍"),
        ("umbrella", "雨傘"),
        ("cup", "杯子"),
        ("bottle", "瓶子"),
        ("cellphone", "手機"),
        ("bag", "包包"),
        ("instrument", "樂器"),
        ("guitar", "吉他"),
        ("stuffed_toy", "填充玩偶"),
        ("cat", "貓"),
        ("bird", "鳥"),
        ("chair", "椅子"),
        ("bed", "床"),
        ("plant", "植物"),
    ],
    "style": [
        ("highres", "高解析度"),
        ("absurdres", "超高解析度"),
        ("official_art", "官方圖"),
        ("monochrome", "單色"),
        ("greyscale", "灰階"),
        ("sketch", "草稿"),
        ("lineart", "線稿"),
        ("chibi", "Q 版"),
        ("realistic", "寫實"),
        ("traditional_media", "傳統媒材"),
        ("watercolor_(medium)", "水彩"),
        ("pixel_art", "像素畫"),
        ("anime_coloring", "動畫風上色"),
        ("blurry", "模糊"),
        ("depth_of_field", "景深"),
        ("lens_flare", "鏡頭光暈"),
        ("chromatic_aberration", "色差"),
        ("film_grain", "底片顆粒"),
        ("limited_palette", "限定色盤"),
        ("spot_color", "局部上色"),
    ],
}
BROWSABLE_GROUPS = [key for key, _ in GROUPS if key in CATALOG]
_CATALOG_GROUP = {name: group for group, entries in CATALOG.items() for name, _ in entries}


@dataclass(frozen=True)
class _Rule:
    group: str
    exact: frozenset[str] = frozenset()
    prefixes: tuple[str, ...] = ()
    suffixes: tuple[str, ...] = ()
    words: frozenset[str] = frozenset()

    def matches(self, name: str, words: set[str]) -> bool:
        return (
            name in self.exact
            or name.startswith(self.prefixes)
            or name.endswith(self.suffixes)
            or not self.words.isdisjoint(words)
        )


def _words(text: str) -> frozenset[str]:
    return frozenset(text.split())


# Checked in order; the first rule that matches wins. Earlier rules hold the exceptions of later
# ones: closed_eyes is an expression, hair_ornament an accessory, hand_in_own_hair a pose.
_RULES: list[_Rule] = [
    _Rule(
        "style",
        exact=frozenset(
            {
                "traditional_media", "pixel_art", "anime_coloring", "official_art", "depth_of_field",
                "lens_flare", "chromatic_aberration", "film_grain", "limited_palette", "spot_color",
                "jpeg_artifacts", "concept_art", "game_cg", "light_rays", "motion_blur",
            }
        ),
        suffixes=("_(medium)", "_(style)"),
        words=_words(
            "monochrome greyscale sketch lineart chibi realistic photorealistic blurry bokeh comic 4koma "
            "highres absurdres lowres watermark signature"
        ),
    ),
    _Rule(
        "composition",
        exact=frozenset(
            {
                "upper_body", "lower_body", "full_body", "cowboy_shot", "portrait", "close-up", "profile",
                "pov", "dutch_angle", "wide_shot", "straight-on", "feet_out_of_frame", "head_out_of_frame",
                "out_of_frame", "multiple_views", "split_screen",
            }
        ),
        prefixes=("looking_", "from_", "facing_"),
        suffixes=("_focus",),
    ),
    _Rule(
        "expression",
        exact=frozenset(
            {"closed_eyes", "one_eye_closed", "half-closed_eyes", "wide-eyed", "parted_lips", "jitome", "sweatdrop"}
        ),
        prefixes=(":", ";", ">", "^"),
        words=_words(
            "smile smiling blush blushing tears crying cry frown frowning grin pout angry sad happy surprised "
            "embarrassed smirk laughing expressionless shy scared nervous annoyed mouth tongue teeth sweat "
            "smug sleepy serious confused disgust wink"
        ),
    ),
    _Rule(
        "accessory",
        exact=frozenset({"hair_flower", "hair_tie", "hair_bobbles", "hair_scrunchie"}),
        words=_words(
            "hat cap beret glasses sunglasses eyewear earrings earring necklace choker bracelet jewelry "
            "scarf headphones mask crown tiara headband hairband hairclip hairpin ornament ribbon bow bowtie "
            "necktie eyepatch piercing headwear headgear headdress veil halo goggles earmuffs wristband "
            "brooch pendant scrunchie neckerchief anklet"
        ),
    ),
    _Rule(
        "pose",
        prefixes=(
            "holding", "hand_on", "hands_on", "hand_in", "hands_in", "hand_to", "hand_up", "hands_up",
            "hands_together", "arm_up", "arms_up", "arm_behind", "arms_behind", "crossed_", "spread_",
            "outstretched_", "legs_up", "leg_up",
        ),
    ),
    _Rule(
        "hair",
        exact=frozenset({"bald"}),
        suffixes=("_hair",),
        words=_words(
            "hair ponytail ponytails twintails braid braids bangs ahoge sidelocks bun drill drills hairstyle "
            "pigtails bob updo ringlets"
        ),
    ),
    _Rule(
        "eyes",
        suffixes=("_eyes", "_pupils", "_sclera", "_eyelashes"),
        words=_words("eyes eyelashes heterochromia pupils tsurime tareme eyeshadow eyeliner"),
    ),
    _Rule(
        "body",
        exact=frozenset({"bare_arms", "animal_ears"}),
        words=_words(
            "breasts breast cleavage navel thighs thigh ears tail wings horns horn skin muscular abs "
            "collarbone armpits armpit fang fangs nails fingernails feet barefoot legs ass hips waist "
            "shoulders midriff freckles mole tattoo scar petite curvy plump tan tanlines stomach biceps "
            "pectorals elf toned chest"
        ),
    ),
    _Rule(
        "pose",
        exact=frozenset(
            {
                "v", "double_v", "w", "peace_sign", "head_tilt", "on_back", "on_side", "on_stomach", "thumbs_up",
                "contrapposto", "all_fours", "arched_back", "head_rest", "legs_together",
            }
        ),
        words=_words(
            "standing sitting lying kneeling squatting walking running jumping leaning stretching sleeping "
            "dancing eating drinking reading waving salute pose posing bending crouching fighting hugging hug "
            "kiss kissing straddling seiza wariza reclining stance flying falling floating swimming bathing "
            "pointing carrying singing smoking cooking playing riding"
        ),
    ),
    _Rule(
        "clothing",
        exact=frozenset({"tank_top", "crop_top", "zettai_ryouiki", "mary_janes", "high_heels"}),
        words=_words(
            "dress shirt skirt uniform jacket coat hoodie sweater kimono yukata swimsuit bikini pantyhose "
            "thighhighs kneehighs socks shoes boots gloves pants shorts leotard bra panties underwear lingerie "
            "apron cape capelet cloak vest sleeves sleeveless serafuku armor nude naked sandals sneakers "
            "heels legwear footwear bodysuit jeans overalls cardigan blazer blouse camisole pajamas robe suit "
            "tuxedo hakama qipao maid clothes clothing outfit costume collar frills lace garter buruma "
            "bloomers loafers sarashi poncho shawl"
        ),
    ),
    _Rule(
        "background",
        suffixes=("_background",),
        words=_words(
            "indoors outdoors sky cloud clouds cloudy night day sunset sunrise dusk twilight beach ocean sea "
            "water city cityscape street road classroom bedroom room forest tree trees grass field scenery "
            "landscape rain snow snowing window building buildings moon sun stars mountain park garden school "
            "underwater nature river lake sunlight shrine temple castle ruins alley rooftop bridge space "
            "fireworks lightning fog horizon blossoms petals bathroom kitchen library cafe train "
            "station desert cave pool onsen"
        ),
    ),
    _Rule(
        "object",
        exact=frozenset({"stuffed_toy", "stuffed_animal"}),
        words=_words(
            "weapon sword katana gun rifle handgun knife dagger staff wand shield spear polearm book books food "
            "cup mug umbrella phone cellphone smartphone flower flowers rose animal cat dog bird fish rabbit "
            "instrument guitar piano microphone chair bed table desk bottle plant toy doll fruit cake candy "
            "drink teacup camera card ball balloon candle lantern fan pillow blanket car bicycle motorcycle "
            "vehicle computer laptop bag backpack handbag box gift letter pen pencil paper tray plate bowl "
            "chopsticks spoon fork sign flag bouquet leaf leaves"
        ),
    ),
]


def normalize_category(value: Any) -> str | None:
    """Danbooru's category as a name ("general", "character", ...), or None when it is not known."""
    if isinstance(value, int) and not isinstance(value, bool):
        return DANBOORU_CATEGORIES.get(value)
    if isinstance(value, str) and value.lower() in DANBOORU_CATEGORIES.values():
        return value.lower()
    return None


def classify(name: str, category: Any = None) -> str:
    """The group a tag belongs to; category is Danbooru's (number or name), or None if unknown.

    A tag whose category is unknown is classified by its name as if it were a general tag.
    """
    normalized = normalize_category(category)
    if normalized in ("character", "copyright", "artist"):
        return normalized
    if normalized == "meta":
        return "style"
    if name in _CATALOG_GROUP:
        return _CATALOG_GROUP[name]
    if SUBJECT_COUNT_TAG.match(name):
        return "subject"
    words = set(name.split("_"))
    for rule in _RULES:
        if rule.matches(name, words):
            return rule.group
    return "other"
