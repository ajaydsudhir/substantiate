"""JSON, JSONL, YAML and XML to elements: one element per value, each with its path.

JSON, JSONL and YAML values are addressed by JSON pointer (RFC 6901). A JSONL file is
an array of its lines, and a YAML file with several documents is an array of them, so
their pointers start with the index: "/2/price". XML values are addressed by an
XPath-like path with 1-based sibling positions: "/catalog/book[2]/@id".

Each element's text starts with its address: "/items/0/price = 12.5".
"""

import json
import xml.etree.ElementTree as ET
from typing import Any

import yaml
from defusedxml import DefusedXmlException
from defusedxml import ElementTree as SafeElementTree

from substantiate.domain.enums import Modality
from substantiate.ingestion.elements import Element
from substantiate.ingestion.parsers.base import ParseError
from substantiate.ingestion.parsers.filing import is_xbrl_instance, xbrl_fact_elements

# A structure with more scalar values than this is refused rather than read in full.
MAX_ELEMENTS = 100_000


class StructuredParser:
    kinds = frozenset({"text"})
    extensions = frozenset({".json", ".jsonl", ".yaml", ".yml", ".xml"})

    def __init__(self, *, health_records: bool = False) -> None:
        self._health_records = health_records

    def parse(self, data: bytes, filename: str) -> list[Element]:
        name = filename.lower()
        text = _decode(data)
        if name.endswith(".xml"):
            return _xml_elements(text)
        if name.endswith(".jsonl"):
            records = [_loads(line) for line in text.splitlines() if line.strip()]
            return _pointer_elements(records)
        if name.endswith((".yaml", ".yml")):
            return _pointer_elements(_yaml_root(text))
        loaded = _loads(text)
        is_fhir = isinstance(loaded, dict) and "resourceType" in loaded
        if is_fhir and not self._health_records:
            raise ParseError("FHIR health record: health records are off")
        return _pointer_elements(loaded)


def _decode(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise ParseError("structured file is not valid UTF-8") from error


def _loads(text: str) -> Any:
    try:
        return json.loads(text)
    except json.JSONDecodeError as error:
        raise ParseError(f"not valid JSON at line {error.lineno}") from error


def _yaml_root(text: str) -> Any:
    try:
        documents = list(yaml.safe_load_all(text))
    except yaml.YAMLError as error:
        raise ParseError("not valid YAML") from error
    return documents[0] if len(documents) == 1 else documents


def _pointer_elements(root: Any) -> list[Element]:
    """Walk the value in document order with an explicit stack, not recursion."""
    elements: list[Element] = []
    stack: list[tuple[str, Any]] = [("", root)]
    while stack:
        pointer, value = stack.pop()
        if isinstance(value, dict):
            children = [
                (f"{pointer}/{_escape(str(key))}", child)
                for key, child in value.items()
            ]
            stack.extend(reversed(children))
        elif isinstance(value, list):
            children = [
                (f"{pointer}/{index}", child) for index, child in enumerate(value)
            ]
            stack.extend(reversed(children))
        elif value is None or value == "":
            continue
        else:
            elements.append(_scalar_element(pointer or "(root)", _scalar(value)))
            _check_limit(elements)
    return elements


def _escape(segment: str) -> str:
    """RFC 6901: "~" becomes "~0" and "/" becomes "~1"."""
    return segment.replace("~", "~0").replace("/", "~1")


def _scalar(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return value
    return str(value)


def _scalar_element(address: str, value: str) -> Element:
    return Element(
        text=f"{address} = {value}",
        modality=Modality.STRUCTURED_RECORD,
    )


def _check_limit(elements: list[Element]) -> None:
    if len(elements) > MAX_ELEMENTS:
        raise ParseError(f"structured file has more than {MAX_ELEMENTS} values")


def _xml_elements(text: str) -> list[Element]:
    try:
        root = SafeElementTree.fromstring(text, forbid_dtd=True)
    except (ET.ParseError, DefusedXmlException) as error:
        raise ParseError("not valid or not allowed XML") from error
    if is_xbrl_instance(root):
        return xbrl_fact_elements(root)
    elements: list[Element] = []
    _walk_xml(root, f"/{_local(root.tag)}", elements)
    return elements


def _walk_xml(node: ET.Element, path: str, elements: list[Element]) -> None:
    for name, value in node.attrib.items():
        if value.strip():
            elements.append(_scalar_element(f"{path}/@{_local(name)}", value.strip()))
    body = (node.text or "").strip()
    if body:
        elements.append(_scalar_element(path, body))
    _check_limit(elements)
    seen: dict[str, int] = {}
    for child in node:
        tag = _local(child.tag)
        seen[tag] = seen.get(tag, 0) + 1
        _walk_xml(child, f"{path}/{tag}[{seen[tag]}]", elements)


def _local(tag: str) -> str:
    """Drop the namespace: "{uri}title" becomes "title"."""
    return tag.rsplit("}", 1)[-1]
