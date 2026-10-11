from backend.app.prompt_rules import find_conflicts


def tag_sets(tags: list[str]) -> list[set[str]]:
    return [set(conflict["tags"]) for conflict in find_conflicts(tags)]


def test_no_conflicts_for_a_normal_single_character_prompt():
    assert find_conflicts(["1girl", "solo", "blue_hair", "long_hair", "school_uniform", "standing"]) == []


def test_different_numbers_of_girls_or_boys_conflict():
    assert tag_sets(["1girl", "2girls"]) == [{"1girl", "2girls"}]
    assert tag_sets(["1boy", "3boys", "1girl"]) == [{"1boy", "3boys"}]
    assert tag_sets(["1girl", "multiple_girls"]) == [{"1girl", "multiple_girls"}]
    assert tag_sets(["6+girls", "2girls"]) == [{"6+girls", "2girls"}]


def test_a_girl_and_a_boy_together_are_fine():
    assert find_conflicts(["1girl", "1boy"]) == []


def test_solo_conflicts_with_more_than_one_character():
    assert tag_sets(["solo", "2girls"]) == [{"solo", "2girls"}]
    assert tag_sets(["solo", "1girl", "1boy"]) == [{"solo", "1girl", "1boy"}]
    assert tag_sets(["solo", "multiple_boys"]) == [{"solo", "multiple_boys"}]
    assert find_conflicts(["solo", "1girl"]) == []


def test_no_humans_conflicts_with_people_but_not_with_solo():
    assert tag_sets(["no_humans", "1girl"]) == [{"no_humans", "1girl"}]
    assert find_conflicts(["no_humans", "solo", "cat"]) == []


def test_mutually_exclusive_groups_are_reported_once_each_with_the_involved_tags():
    conflicts = find_conflicts(["long_hair", "short_hair", "open_mouth", "closed_mouth", "flat_chest", "large_breasts"])

    assert [set(item["tags"]) for item in conflicts] == [
        {"long_hair", "short_hair"},
        {"flat_chest", "large_breasts"},
        {"open_mouth", "closed_mouth"},
    ]
    assert all(item["reason"] for item in conflicts)


def test_hair_colors_are_never_flagged():
    assert find_conflicts(["blue_hair", "pink_hair"]) == []


def test_conflict_reasons_are_traditional_chinese_hints():
    (conflict,) = find_conflicts(["1girl", "2girls"])

    assert "人數" in conflict["reason"]
