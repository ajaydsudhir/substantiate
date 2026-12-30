"""JSON, JSONL, YAML and XML parsers. Each element's path must resolve to its value."""

import xml.etree.ElementTree as ET
from typing import Any

import pytest

from substantiate.ingestion.parsers import structured
from substantiate.ingestion.parsers.base import ParseError
from substantiate.ingestion.parsers.registry import ParserRegistry
from substantiate.ingestion.parsers.structured import StructuredParser


def _pointer_value(document: Any, pointer: str) -> Any:
    """Resolve an RFC 6901 pointer. "" is the whole document."""
    node = document
    if pointer == "":
        return node
    for segment in pointer.lstrip("/").split("/"):
        segment = segment.replace("~1", "/").replace("~0", "~")
        node = node[int(segment)] if isinstance(node, list) else node[segment]
    return node


def _split(element_text: str) -> tuple[str, str]:
    address, _, value = element_text.partition(" = ")
    return address, value


def test_json_values_carry_pointers_that_resolve() -> None:
    data = b'{"items": [{"price": 12.5, "name": "pen"}], "ok": true, "note": null}'
    elements = StructuredParser().parse(data, "order.json")
    document = {"items": [{"price": 12.5, "name": "pen"}], "ok": True, "note": None}

    assert [_split(e.text) for e in elements] == [
        ("/items/0/price", "12.5"),
        ("/items/0/name", "pen"),
        ("/ok", "true"),
    ]
    for element in elements:
        address, value = _split(element.text)
        assert str(_pointer_value(document, address)).lower() == value.lower()


def test_pointer_escapes_slash_and_tilde_in_keys() -> None:
    elements = StructuredParser().parse(b'{"a/b": {"c~d": "x"}}', "keys.json")

    assert [e.text for e in elements] == ["/a~1b/c~0d = x"]
    assert _pointer_value({"a/b": {"c~d": "x"}}, "/a~1b/c~0d") == "x"


def test_jsonl_lines_are_an_array_of_records() -> None:
    data = b'{"id": 1}\n\n{"id": 2, "tags": ["a"]}\n'
    elements = StructuredParser().parse(data, "events.jsonl")

    assert [_split(e.text) for e in elements] == [
        ("/0/id", "1"),
        ("/1/id", "2"),
        ("/1/tags/0", "a"),
    ]


def test_yaml_single_document_and_multi_document_pointers() -> None:
    single = StructuredParser().parse(b"name: site\nports: [80, 443]\n", "app.yaml")
    assert [e.text for e in single] == [
        "/name = site",
        "/ports/0 = 80",
        "/ports/1 = 443",
    ]

    multi = StructuredParser().parse(b"a: 1\n---\na: 2\n", "two.yml")
    assert [e.text for e in multi] == ["/0/a = 1", "/1/a = 2"]


def test_xml_paths_use_positions_and_resolve() -> None:
    data = (
        b'<catalog><book id="b1"><title>Dune</title></book>'
        b'<book id="b2"><title>Emma</title></book></catalog>'
    )
    elements = StructuredParser().parse(data, "catalog.xml")

    assert [e.text for e in elements] == [
        "/catalog/book[1]/@id = b1",
        "/catalog/book[1]/title[1] = Dune",
        "/catalog/book[2]/@id = b2",
        "/catalog/book[2]/title[1] = Emma",
    ]
    root = ET.fromstring(data)
    for element in elements:
        address, value = _split(element.text)
        assert _resolve_xml(root, address) == value


def _resolve_xml(root: ET.Element, address: str) -> str:
    """Resolve a path the parser wrote: "/root/tag[n]/child" or ".../@attr"."""
    parts = address.lstrip("/").split("/")
    attribute = parts.pop()[1:] if parts[-1].startswith("@") else None
    assert parts[0] == root.tag
    node = root
    for segment in parts[1:]:
        name, _, index = segment.partition("[")
        position = int(index.rstrip("]")) if index else 1
        node = [child for child in node if child.tag == name][position - 1]
    return node.attrib[attribute] if attribute else (node.text or "").strip()


def test_xml_with_a_doctype_is_refused() -> None:
    bomb = (
        b'<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol">]>'
        b"<lolz>&lol;&lol;</lolz>"
    )
    with pytest.raises(ParseError):
        StructuredParser().parse(bomb, "bomb.xml")


def test_invalid_json_gives_parse_error_without_content() -> None:
    with pytest.raises(ParseError, match="line 1") as info:
        StructuredParser().parse(b'{"secret": ', "bad.json")
    assert "secret" not in str(info.value)


def test_invalid_yaml_gives_parse_error() -> None:
    with pytest.raises(ParseError, match="not valid YAML"):
        StructuredParser().parse(b"a: [1, 2\n", "bad.yaml")


def test_too_many_values_are_refused(monkeypatch) -> None:
    monkeypatch.setattr(structured, "MAX_ELEMENTS", 2)

    with pytest.raises(ParseError, match="more than 2 values"):
        StructuredParser().parse(b"[1, 2, 3]", "many.json")


def test_registry_routes_structured_extensions() -> None:
    registry = ParserRegistry([StructuredParser()])

    assert registry.parse("text", b'{"a": 1}', "x.json")[0].text == "/a = 1"
    assert registry.parse("text", b"a: 2", "x.yaml")[0].text == "/a = 2"
