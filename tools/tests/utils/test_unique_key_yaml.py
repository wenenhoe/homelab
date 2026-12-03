"""`utils.unique_key_yaml`: a repeated mapping key is an error that names the key and the line, not a silent last-one-wins."""

from __future__ import annotations

import pytest
import yaml
from utils.unique_key_yaml import UniqueKeyLoader


def load(text: str):
    return yaml.load(text, Loader=UniqueKeyLoader)  # noqa: S506 - UniqueKeyLoader is a SafeLoader


def test_a_document_with_no_repeated_key_loads_as_safe_load_would() -> None:
    text = "a: 1\nb:\n  - c: 2\n    d: [x, y]\n"

    assert load(text) == yaml.safe_load(text) == {"a": 1, "b": [{"c": 2, "d": ["x", "y"]}]}


def test_a_repeated_top_level_key_is_refused_with_its_name_and_line() -> None:
    with pytest.raises(yaml.constructor.ConstructorError, match=r"found duplicate key 'a'") as raised:
        load("a: 1\nb: 2\na: 3\n")

    assert raised.value.problem_mark.line == 2


def test_a_repeated_key_in_a_nested_mapping_is_refused() -> None:
    with pytest.raises(yaml.constructor.ConstructorError, match=r"found duplicate key 'name'"):
        load("items:\n  - name: x\n    name: y\n")


def test_a_repeated_key_in_a_mapping_inside_an_anchor_is_refused() -> None:
    with pytest.raises(yaml.constructor.ConstructorError, match=r"found duplicate key 'k'"):
        load("base: &base\n  k: 1\n  k: 2\nuse: *base\n")


def test_the_same_key_in_two_different_mappings_is_fine() -> None:
    assert load("a: {k: 1}\nb: {k: 2}\n") == {"a": {"k": 1}, "b": {"k": 2}}
