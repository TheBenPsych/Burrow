"""v0.92.0 batch 18 idea 6: tool calls that never break."""
import json

from burrow import toolfix

TOOLS = [{"type": "function", "function": {"name": "make_character", "parameters": {
    "type": "object", "properties": {"name": {"type": "string"}, "age": {"type": "integer"},
                                     "anime": {"type": "boolean"}, "tags": {"type": "array", "items": {"type": "string"}},
                                     "kind": {"type": "string", "enum": ["hero", "villain"]}},
    "required": ["name"]}}}]


def test_repairs_common_slips():
    assert toolfix.parse_args('{"a": 1,}') == {"a": 1}
    assert toolfix.parse_args("{'a': 'b'}") == {"a": "b"}
    assert toolfix.parse_args('{"a": True, "b": None}') == {"a": True, "b": None}
    assert toolfix.parse_args('```json\n{"a": [1, 2]}\n```') == {"a": [1, 2]}
    assert toolfix.parse_args('{"a": "cut off') == {"a": "cut off"}
    assert toolfix.parse_args('{"a": {"b": [1, 2') == {"a": {"b": [1, 2]}}
    assert toolfix.parse_args(json.dumps('{"x": 2}')) == {"x": 2}
    assert toolfix.parse_args("") == {}
    assert toolfix.parse_args("no json here") is None


def test_apostrophes_in_text_stay():
    assert toolfix.parse_args('{"say": "it\'s fine"}') == {"say": "it's fine"}


def test_names_are_matched():
    known = ["make_character", "search_web"]
    assert toolfix.fix_name("functions.make_character", known) == "make_character"
    assert toolfix.fix_name("Make-Character", known) == "make_character"
    assert toolfix.fix_name("make_charactr", known) == "make_character"
    assert toolfix.fix_name("draw", known) == "draw"


def test_types_are_fixed_and_problems_listed():
    [c] = toolfix.fix_calls([{"id": "1", "name": "Make_Character",
                              "arguments": '{"Name": "Mira", "age": "19", "anime": "yes", "tags": "red hair",'
                                           ' "kind": "Hero",}'}], TOOLS)
    assert c["name"] == "make_character" and c["fixed"] and c["problems"] == []
    assert json.loads(c["arguments"]) == {"name": "Mira", "age": 19, "anime": True, "tags": ["red hair"],
                                          "kind": "hero"}
    [bad] = toolfix.fix_calls([{"id": "2", "name": "make_character", "arguments": '{"age": "old"}'}], TOOLS)
    assert any("name" in p for p in bad["problems"]) and any("age" in p for p in bad["problems"])
    assert "Not run" in toolfix.retry_note(bad)
    [unknown] = toolfix.fix_calls([{"id": "3", "name": "fly", "arguments": "{}"}], TOOLS)
    assert unknown["problems"] and "make_character" in unknown["problems"][0]
    [ok] = toolfix.fix_calls([{"id": "4", "name": "make_character", "arguments": '{"name": "Kade"}'}], TOOLS)
    assert ok["problems"] == [] and not ok["fixed"]


def test_parse_error_text():
    assert toolfix.is_parse_error("Failed to parse tool call arguments as JSON")
    assert not toolfix.is_parse_error("out of memory")
