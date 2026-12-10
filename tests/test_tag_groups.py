from backend.app.tag_groups import BROWSABLE_GROUPS, CATALOG, GROUP_ORDER, GROUPS, classify


def test_danbooru_categories_other_than_general_keep_their_own_group():
    assert classify("ganyu_(genshin_impact)", 4) == "character"
    assert classify("genshin_impact", "copyright") == "copyright"
    assert classify("wlop", 1) == "artist"
    assert classify("highres", 5) == "style"


def test_subject_count_tags_come_first_whatever_the_category():
    for tag in ("1girl", "2boys", "6+girls", "solo", "no_humans", "multiple_girls"):
        assert classify(tag, 0) == "subject"
    assert GROUP_ORDER["subject"] == 0


def test_general_tags_are_split_by_what_they_describe():
    expected = {
        "blue_hair": "hair",
        "twintails": "hair",
        "side_ponytail": "hair",
        "hair_between_eyes": "hair",
        "hair_ornament": "accessory",
        "hair_flower": "accessory",
        "witch_hat": "accessory",
        "blue_eyes": "eyes",
        "heterochromia": "eyes",
        "closed_eyes": "expression",
        "open_mouth": "expression",
        ":d": "expression",
        "smile": "expression",
        "large_breasts": "body",
        "cat_ears": "body",
        "bare_shoulders": "body",
        "school_uniform": "clothing",
        "thighhighs": "clothing",
        "pleated_skirt": "clothing",
        "standing": "pose",
        "holding_sword": "pose",
        "hand_on_hip": "pose",
        "v": "pose",
        "looking_at_viewer": "composition",
        "from_behind": "composition",
        "upper_body": "composition",
        "white_background": "background",
        "outdoors": "background",
        "flower_field": "background",
        "sword": "object",
        "cat": "object",
        "monochrome": "style",
        "watercolor_(medium)": "style",
    }
    assert {tag: classify(tag, "general") for tag in expected} == expected


def test_tags_without_a_known_category_are_classified_by_name():
    assert classify("long_hair", None) == "hair"
    assert classify("mystery_tag", None) == "other"


def test_unknown_general_tags_fall_into_other():
    assert classify("absolutely_unheard_of", 0) == "other"


def test_catalog_tags_are_classified_into_the_group_they_are_listed_under():
    for group, entries in CATALOG.items():
        assert group in BROWSABLE_GROUPS
        assert len(entries) <= 20, "localization handles at most 20 tags per request"
        for name, chinese in entries:
            assert chinese
            assert classify(name, "general") == group, name


def test_every_group_has_a_label_and_a_unique_position():
    keys = [key for key, _ in GROUPS]
    assert len(keys) == len(set(keys)) == len(GROUP_ORDER)
    assert keys[-1] == "style"
    assert keys.index("other") < keys.index("style")
    assert {"character", "copyright", "artist"}.isdisjoint(BROWSABLE_GROUPS)
