"""XBRL facts from SEC filings: one element per fact, with concept, period, unit, value.

Two forms are read:
- an XBRL instance (`.xml`, root `xbrl`), called from StructuredParser;
- inline XBRL (`.htm`, `ix:nonFraction` tags), called from TextParser, which also gives
  the filing's prose and tables.

A fact's filing URL is its Source row's origin, set at ingestion. The file itself does
not hold the URL, so the parser cannot add it to the element text.
Values are scaled and signed as the filing says: `scale="3"` means thousands, and
`sign="-"` means negative. A non-numeric value (such as a dash for nil) is kept as
printed, without scaling.
"""

import re
import xml.etree.ElementTree as ET
from decimal import Decimal, InvalidOperation

from defusedxml import DefusedXmlException
from defusedxml import ElementTree as SafeElementTree

from substantiate.domain.enums import Modality
from substantiate.ingestion.elements import Element
from substantiate.ingestion.parsers.base import ParseError

XBRLI = "http://www.xbrl.org/2003/instance"
XBRLDI = "http://xbrl.org/2006/xbrldi"
IX = "http://www.xbrl.org/2013/inlineXBRL"
# Instance children that describe the document rather than a fact.
_NON_FACT = {"context", "unit", "schemaRef", "linkbaseRef", "roleRef", "arcroleRef"}


def is_xbrl_instance(root: ET.Element) -> bool:
    return root.tag == f"{{{XBRLI}}}xbrl"


def xbrl_fact_elements(root: ET.Element) -> list[Element]:
    contexts = _contexts(root)
    units = _units(root)
    elements: list[Element] = []
    for child in root:
        tag = child.tag
        if not tag.startswith("{"):
            continue
        if tag.startswith(f"{{{XBRLI}}}") and _local(tag) in _NON_FACT:
            continue
        context_ref = child.attrib.get("contextRef", "")
        value = (child.text or "").strip()
        if not context_ref or not value:
            continue
        concept = _local(tag)
        namespace = tag[1:].split("}", 1)[0]
        elements.append(
            _fact(
                concept=f"{concept} [{namespace}]",
                value=value,
                unit=units.get(child.attrib.get("unitRef", ""), ""),
                context=contexts.get(context_ref),
            )
        )
    return elements


def ixbrl_fact_elements(root: ET.Element) -> list[Element]:
    """Inline XBRL: every ix:nonFraction in the document, in order."""
    contexts = _contexts(root)
    units = _units(root)
    elements: list[Element] = []
    for node in root.iter(f"{{{IX}}}nonFraction"):
        name = node.attrib.get("name")
        context_ref = node.attrib.get("contextRef", "")
        if not name or not context_ref:
            continue
        shown = "".join(node.itertext()).strip()
        if not shown:
            continue
        value = _scaled(
            shown,
            scale=node.attrib.get("scale"),
            sign=node.attrib.get("sign"),
        )
        elements.append(
            _fact(
                concept=name,
                value=value,
                unit=units.get(node.attrib.get("unitRef", ""), ""),
                context=contexts.get(context_ref),
            )
        )
    return elements


def _fact(
    *,
    concept: str,
    value: str,
    unit: str,
    context: tuple[str, str] | None,
) -> Element:
    period, segment = context if context is not None else ("period unknown", "")
    unit_part = f" {unit}" if unit else ""
    segment_part = f"; segment {segment}" if segment else ""
    return Element(
        text=f"{concept} = {value}{unit_part}; {period}{segment_part}",
        modality=Modality.FILING_FACT,
    )


def _contexts(root: ET.Element) -> dict[str, tuple[str, str]]:
    """Context id -> (period text, segment members), for the facts that cite it."""
    found: dict[str, tuple[str, str]] = {}
    for context in root.iter(f"{{{XBRLI}}}context"):
        context_id = context.attrib.get("id", "")
        instant = context.find(f"{{{XBRLI}}}period/{{{XBRLI}}}instant")
        start = context.find(f"{{{XBRLI}}}period/{{{XBRLI}}}startDate")
        end = context.find(f"{{{XBRLI}}}period/{{{XBRLI}}}endDate")
        if instant is not None and instant.text:
            period = f"as of {instant.text.strip()}"
        elif start is not None and end is not None and start.text and end.text:
            period = f"from {start.text.strip()} to {end.text.strip()}"
        else:
            period = "period unknown"
        members = [
            (member.text or "").strip()
            for member in context.iter(f"{{{XBRLDI}}}explicitMember")
        ]
        found[context_id] = (period, ", ".join(m for m in members if m))
    return found


def _units(root: ET.Element) -> dict[str, str]:
    found: dict[str, str] = {}
    for unit in root.iter(f"{{{XBRLI}}}unit"):
        measures = [
            (measure.text or "").strip() for measure in unit.iter(f"{{{XBRLI}}}measure")
        ]
        found[unit.attrib.get("id", "")] = " / ".join(m for m in measures if m)
    return found


def _scaled(shown: str, *, scale: str | None, sign: str | None) -> str:
    digits = shown.replace(",", "").strip()
    try:
        number = Decimal(digits)
    except InvalidOperation:
        return shown
    if scale:
        try:
            number = number.scaleb(int(scale))
        except ValueError:
            return shown
    if sign == "-":
        number = -number
    return format(number.normalize(), "f")


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


_DOCTYPE = re.compile(r"<!DOCTYPE[^>]*>", re.IGNORECASE)


def has_inline_xbrl(text: str) -> bool:
    return "nonFraction" in text


def inline_xbrl_fact_elements(text: str) -> list[Element]:
    """Facts of an inline XBRL HTML document.

    The document is XHTML, so it is read as XML after two changes that do not alter
    any fact: the DOCTYPE is dropped (it names an external DTD, which is never fetched),
    and the HTML name for a non-breaking space becomes its numeric form. A document
    that still fails to parse raises ParseError rather than losing its facts quietly.
    """
    prepared = _DOCTYPE.sub("", text).replace("&nbsp;", "&#160;")
    try:
        root = SafeElementTree.fromstring(prepared.encode("utf-8"), forbid_dtd=True)
    except (SyntaxError, DefusedXmlException) as error:
        raise ParseError(
            "inline XBRL is not well-formed XML; facts not read"
        ) from error
    return ixbrl_fact_elements(root)
