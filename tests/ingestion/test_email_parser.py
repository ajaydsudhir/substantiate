"""EML and MBOX parser: header elements, body children, HTML bodies, attachments."""

from email.message import EmailMessage

import pytest

from substantiate.domain.enums import Modality
from substantiate.ingestion.parsers.base import ParseError
from substantiate.ingestion.parsers.email import EmailParser
from substantiate.ingestion.parsers.registry import ParserRegistry

EML = (
    b"From: a@x.org\r\n"
    b"To: b@y.org\r\n"
    b"Subject: =?utf-8?q?Caf=C3=A9_plans?=\r\n"
    b"Date: Mon, 1 Jan 2024 10:00:00 +0000\r\n"
    b"Content-Type: text/plain\r\n"
    b"\r\n"
    b"First para.\r\n"
    b"\r\n"
    b"Second para.\r\n"
)


def test_eml_header_then_paragraphs_with_parent_and_decoded_subject() -> None:
    elements = EmailParser().parse(EML, "message.eml")

    assert [(e.section, e.parent, e.text) for e in elements] == [
        (
            "Café plans",
            None,
            "From: a@x.org\nTo: b@y.org\n"
            "Date: Mon, 01 Jan 2024 10:00:00 +0000\nSubject: Café plans",
        ),
        ("Café plans", 0, "First para."),
        ("Café plans", 0, "Second para."),
    ]
    assert elements[0].modality is Modality.EMAIL


def test_mbox_splits_messages_and_gives_each_its_own_header_parent() -> None:
    mbox = (
        b"From a@x Mon Jan 1 00:00:00 2024\n"
        b"Subject: One\n\n"
        b"Hi one\n"
        b"From b@x Mon Jan 1 00:00:00 2024\n"
        b"Subject: Two\n"
        b"Content-Type: text/html\n\n"
        b"<p>Hello <b>two</b></p>\n"
    )
    elements = EmailParser().parse(mbox, "box.mbox")

    assert [(e.text, e.parent) for e in elements] == [
        ("Subject: One", None),
        ("Hi one", 0),
        ("Subject: Two", None),
        ("Hello two", 2),
    ]


def test_an_escaped_from_line_in_a_body_does_not_start_a_message() -> None:
    mbox = b"From a@x Mon Jan 1 00:00:00 2024\nSubject: Quote\n\n>From the archive\n"
    elements = EmailParser().parse(mbox, "quote.mbox")

    assert [e.text for e in elements] == ["Subject: Quote", ">From the archive"]


def test_attachments_are_not_read_here() -> None:
    message = EmailMessage()
    message["Subject"] = "Report"
    message.set_content("Body text.")
    message.add_attachment(
        b"secret attachment text",
        maintype="text",
        subtype="plain",
        filename="notes.txt",
    )

    elements = EmailParser().parse(message.as_bytes(), "report.eml")

    assert "secret attachment text" not in " ".join(e.text for e in elements)
    assert any(e.text == "Body text." for e in elements)


def test_mbox_without_a_separator_is_refused() -> None:
    with pytest.raises(ParseError, match="no message separator"):
        EmailParser().parse(b"Subject: loose\n\nbody\n", "bad.mbox")


def test_registry_routes_eml_and_mbox() -> None:
    registry = ParserRegistry([EmailParser()])

    assert registry.parse("text", EML, "message.eml")[0].section == "Café plans"
