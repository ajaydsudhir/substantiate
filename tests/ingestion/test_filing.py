# ruff: noqa: E501  (XBRL and iXBRL fixtures are single data lines)
"""SEC filings: XBRL instance facts and inline XBRL facts, read through their parsers."""

import pytest

from substantiate.ingestion.parsers.base import ParseError
from substantiate.ingestion.parsers.structured import StructuredParser
from substantiate.ingestion.parsers.text import TextParser

XBRL_INSTANCE = b"""<?xml version="1.0" encoding="utf-8"?>
<xbrli:xbrl xmlns:xbrli="http://www.xbrl.org/2003/instance"
    xmlns:xbrldi="http://xbrl.org/2006/xbrldi"
    xmlns:us-gaap="http://fasb.org/us-gaap/2024"
    xmlns:link="http://www.xbrl.org/2003/linkbase">
  <link:schemaRef xlink:href="x.xsd" xmlns:xlink="http://www.w3.org/1999/xlink"/>
  <xbrli:context id="c-2024">
    <xbrli:entity><xbrli:identifier scheme="http://www.sec.gov/CIK">0000320193</xbrli:identifier></xbrli:entity>
    <xbrli:period><xbrli:instant>2024-09-28</xbrli:instant></xbrli:period>
  </xbrli:context>
  <xbrli:context id="c-fy">
    <xbrli:entity><xbrli:identifier scheme="http://www.sec.gov/CIK">0000320193</xbrli:identifier>
      <xbrli:segment><xbrldi:explicitMember dimension="us-gaap:StatementBusinessSegmentsAxis">us-gaap:Products</xbrldi:explicitMember></xbrli:segment>
    </xbrli:entity>
    <xbrli:period><xbrli:startDate>2023-10-01</xbrli:startDate><xbrli:endDate>2024-09-28</xbrli:endDate></xbrli:period>
  </xbrli:context>
  <xbrli:unit id="usd"><xbrli:measure>iso4217:USD</xbrli:measure></xbrli:unit>
  <us-gaap:Assets contextRef="c-2024" unitRef="usd" decimals="-6">364980000000</us-gaap:Assets>
  <us-gaap:Revenues contextRef="c-fy" unitRef="usd" decimals="-6">391035000000</us-gaap:Revenues>
  <us-gaap:Note contextRef="c-2024">no unit, text value</us-gaap:Note>
</xbrli:xbrl>
"""

IXBRL_HTML = b"""<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Strict//EN" "http://www.w3.org/TR/xhtml1/DTD/xhtml1-strict.dtd">
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:ix="http://www.xbrl.org/2013/inlineXBRL"
      xmlns:xbrli="http://www.xbrl.org/2003/instance" xmlns:us-gaap="http://fasb.org/us-gaap/2024">
<head><title>10-K</title></head>
<body>
<h1>Item 8. Financial Statements</h1>
<p>Net sales were <ix:nonFraction name="us-gaap:Revenues" contextRef="c-fy" unitRef="usd"
   decimals="-6" scale="6" format="ixt:num-dot-decimal">391,035</ix:nonFraction> million.</p>
<p>Net loss was <ix:nonFraction name="us-gaap:NetIncomeLoss" contextRef="c-fy" unitRef="usd"
   decimals="-6" scale="6" sign="-">1,234</ix:nonFraction>.</p>
<p>Nil item <ix:nonFraction name="us-gaap:Goodwill" contextRef="c-fy" unitRef="usd" xsi:nil="true"
   xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"></ix:nonFraction>.</p>
<ix:resources>
<xbrli:context id="c-fy"><xbrli:entity><xbrli:identifier scheme="http://www.sec.gov/CIK">0000320193</xbrli:identifier></xbrli:entity>
<xbrli:period><xbrli:startDate>2023-10-01</xbrli:startDate><xbrli:endDate>2024-09-28</xbrli:endDate></xbrli:period></xbrli:context>
<xbrli:unit id="usd"><xbrli:measure>iso4217:USD</xbrli:measure></xbrli:unit>
</ix:resources>
</body>
</html>
"""


def _texts(elements):
    return [e.text for e in elements]


def test_xbrl_instance_facts_have_concept_period_unit_and_value():
    elements = StructuredParser().parse(XBRL_INSTANCE, "filing.xml")
    assert _texts(elements) == [
        "Assets [http://fasb.org/us-gaap/2024] = 364980000000 iso4217:USD; as of 2024-09-28",
        "Revenues [http://fasb.org/us-gaap/2024] = 391035000000 iso4217:USD; "
        "from 2023-10-01 to 2024-09-28; segment us-gaap:Products",
        "Note [http://fasb.org/us-gaap/2024] = no unit, text value; as of 2024-09-28",
    ]


def test_xbrl_instance_context_or_unit_missing_still_reads_the_fact():
    data = XBRL_INSTANCE.replace(
        b'contextRef="c-2024" unitRef="usd"', b'contextRef="gone"'
    )
    first = StructuredParser().parse(data, "filing.xml")[0]
    assert first.text.endswith("= 364980000000; period unknown")


def test_inline_xbrl_scale_and_sign_applied_to_fact_values():
    elements = TextParser().parse(IXBRL_HTML, "10k.htm")
    facts = [e.text for e in elements if e.text.startswith("us-gaap:")]
    assert facts == [
        "us-gaap:Revenues = 391035000000 iso4217:USD; from 2023-10-01 to 2024-09-28",
        "us-gaap:NetIncomeLoss = -1234000000 iso4217:USD; from 2023-10-01 to 2024-09-28",
    ]


def test_inline_xbrl_prose_and_heading_still_read():
    elements = TextParser().parse(IXBRL_HTML, "10k.htm")
    prose = [e for e in elements if e.text.startswith("Net sales were")]
    assert len(prose) == 1, _texts(elements)
    assert prose[0].section == "Item 8. Financial Statements"


def test_inline_xbrl_nil_fact_without_text_is_skipped():
    facts = [
        e.text
        for e in TextParser().parse(IXBRL_HTML, "10k.htm")
        if "Goodwill" in e.text
    ]
    assert facts == []


def test_html_without_xbrl_gets_no_fact_elements():
    html = b"<html><body><p>Plain filing text.</p></body></html>"
    texts = _texts(TextParser().parse(html, "plain.htm"))
    assert texts and not any("us-gaap" in t for t in texts)


def test_malformed_inline_xbrl_raises_parse_error_not_silent_loss():
    broken = IXBRL_HTML.replace(b"</ix:nonFraction>.</p>", b"</p>", 1)
    with pytest.raises(ParseError, match="inline XBRL"):
        TextParser().parse(broken, "10k.htm")


def test_xbrl_instance_with_dtd_is_refused():
    evil = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY e "boom">]><xbrli:xbrl xmlns:xbrli="http://www.xbrl.org/2003/instance">&e;</xbrli:xbrl>'
    with pytest.raises(ParseError):
        StructuredParser().parse(evil, "filing.xml")
