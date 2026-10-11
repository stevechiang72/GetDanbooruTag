import json

import pytest

from backend.app.png_prompt import extract_prompts, parse_prompt_tags, read_png_text_chunks
from tests.png_helpers import comfy_prompt, make_png


@pytest.mark.parametrize("kind", ["tEXt", "zTXt", "iTXt"])
def test_reads_every_kind_of_png_text_chunk_including_utf8(kind):
    data = make_png({"parameters": "藍色頭髮, blue_hair", "other": "x"}, kind)

    assert read_png_text_chunks(data) == {"parameters": "藍色頭髮, blue_hair", "other": "x"}


def test_rejects_data_that_is_not_a_png():
    with pytest.raises(ValueError):
        read_png_text_chunks(b"GIF89a not a png")


def test_a_png_without_text_chunks_has_no_prompts():
    assert extract_prompts(read_png_text_chunks(make_png())) is None


def test_comfyui_prompts_follow_the_sampler_links_not_the_node_order():
    chunks = {"prompt": comfy_prompt("1girl, blue hair", "lowres, bad anatomy", negative_first=True)}

    found = extract_prompts(chunks)

    assert found is not None
    assert (found.source, found.positive, found.negative) == ("comfyui", "1girl, blue hair", "lowres, bad anatomy")


def test_comfyui_prompts_look_through_conditioning_nodes_and_skip_linked_text():
    nodes = {
        "1": {"class_type": "CLIPTextEncode", "inputs": {"text": "1girl", "clip": ["9", 0]}},
        "2": {"class_type": "CLIPTextEncode", "inputs": {"text": "solo", "clip": ["9", 0]}},
        "3": {"class_type": "ConditioningCombine", "inputs": {"conditioning_1": ["1", 0], "conditioning_2": ["2", 0]}},
        "4": {"class_type": "CLIPTextEncode", "inputs": {"text": ["8", 0], "clip": ["9", 0]}},
        "5": {"class_type": "KSampler", "inputs": {"positive": ["3", 0], "negative": ["4", 0]}},
    }

    found = extract_prompts({"prompt": json.dumps(nodes)})

    assert found is not None
    assert found.positive == "1girl, solo"
    assert found.negative == ""


def test_comfyui_data_without_a_sampler_is_not_guessed_at():
    nodes = {"1": {"class_type": "CLIPTextEncode", "inputs": {"text": "1girl"}}}

    assert extract_prompts({"prompt": json.dumps(nodes)}) is None
    assert extract_prompts({"prompt": "not json"}) is None


def test_a1111_parameters_are_split_at_negative_prompt_and_steps():
    parameters = "1girl, blue hair\nNegative prompt: lowres,\nbad anatomy\nSteps: 20, Sampler: Euler a, CFG scale: 7"

    found = extract_prompts({"parameters": parameters})

    assert found is not None
    assert (found.source, found.positive, found.negative) == ("a1111", "1girl, blue hair", "lowres,\nbad anatomy")


def test_a1111_parameters_without_a_negative_prompt():
    found = extract_prompts({"parameters": "1girl\nSteps: 20, Sampler: Euler"})

    assert found is not None
    assert (found.positive, found.negative) == ("1girl", "")


def test_parse_normalizes_plain_tags():
    assert parse_prompt_tags("1girl, Blue  Hair ,\n long_hair,, ") == [
        ("1girl", None),
        ("blue_hair", None),
        ("long_hair", None),
    ]


def test_parse_reads_weights_nesting_and_brackets():
    tags = parse_prompt_tags("(blue hair:1.3), (smile), ((glowing)), [dark], (a, b:0.5)")

    assert tags == [
        ("blue_hair", 1.3),
        ("smile", 1.1),
        ("glowing", 1.21),
        ("dark", 0.9),
        ("a", 0.5),
        ("b", 0.5),
    ]


def test_parse_keeps_escaped_parentheses_as_part_of_the_tag():
    assert parse_prompt_tags(r"ganyu \(genshin impact\), (ganyu_\(genshin_impact\):1.2)") == [
        ("ganyu_(genshin_impact)", None)
    ]


def test_parse_drops_lora_syntax_and_break_and_keeps_the_first_weight_of_a_repeat():
    tags = parse_prompt_tags("<lora:style:0.8>, masterpiece BREAK 1girl, (1girl:1.4)")

    assert tags == [("masterpiece", None), ("1girl", None)]


def test_parse_leaves_unbalanced_brackets_alone():
    assert parse_prompt_tags("smile (, solo") == [("smile_(", None), ("solo", None)]
