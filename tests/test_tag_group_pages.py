from backend.app.tag_group_pages import link_to_tag, parse_tag_group_page, section_heading

FACE_TAGS = """[expand=Table of Contents]
* 1. "Main":#dtext-main
[/expand]

h4#emotions. Emotions

* [[angry]]
** [[anger vein]]
** [[glaring]]
* [[annoyed]]
* [[blush]]
** [[blush stickers]]

h4#smile. [[Smile|Smiles]]

* [[smile]]
* [[annoyed]]
* [[Evil smile|evil]] - a sinister smile

h4. See Also

* [[tag group:face tags]]
* [[grin]]
"""


def test_sections_and_bullet_clusters_are_read_from_headings_and_indentation():
    members = parse_tag_group_page(FACE_TAGS)

    by_tag = {(m.tag, section_heading(m.section)): m.cluster for m in members}
    assert by_tag[("anger_vein", "Emotions")] == by_tag[("angry", "Emotions")]
    assert by_tag[("glaring", "Emotions")] == by_tag[("angry", "Emotions")]
    assert by_tag[("annoyed", "Emotions")] != by_tag[("angry", "Emotions")]
    assert by_tag[("blush_stickers", "Emotions")] == by_tag[("blush", "Emotions")]
    # A tag may be listed in two sections; a link label is not the tag; "See Also" and the TOC are skipped.
    assert ("annoyed", "Smiles") in by_tag
    assert ("evil_smile", "Smiles") in by_tag
    assert all(tag != "grin" for tag, _ in by_tag)
    assert all(section_heading(m.section) in {"Emotions", "Smiles"} for m in members)


def test_links_to_other_wiki_pages_are_not_tags():
    assert link_to_tag("Long Hair") == "long_hair"
    assert link_to_tag("tag group:hair") is None
    assert link_to_tag("howto:tag") is None


def test_prose_lines_are_ignored():
    assert parse_tag_group_page("[See [[tag groups]].]\nExisting tags such as [[long hair]].") == []
