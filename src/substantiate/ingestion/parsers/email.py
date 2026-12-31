"""EML and MBOX to elements: a header element per message, then its body elements.

A header element holds From, To, Cc, Date and Subject. Each body element names that
header as its parent, so an answer can cite the sender and date with the text. A
plain-text body is split into paragraphs; an HTML-only body goes through the HTML
parser. Attachments are not read here; they are a later task.
"""

import dataclasses
import email
from email import policy
from email.message import EmailMessage

from substantiate.domain.enums import Modality
from substantiate.ingestion.elements import Element
from substantiate.ingestion.html_parser import parse_html
from substantiate.ingestion.parsers.base import ParseError
from substantiate.ingestion.parsers.text import parse_plain

HEADER_FIELDS = ("From", "To", "Cc", "Date", "Subject")
# A mailbox with more messages than this is refused rather than read in full.
MAX_MESSAGES = 50_000


class EmailParser:
    kinds = frozenset({"text"})
    extensions = frozenset({".eml", ".mbox"})

    def parse(self, data: bytes, filename: str) -> list[Element]:
        if filename.lower().endswith(".mbox"):
            raw_messages = _split_mbox(data)
        else:
            raw_messages = [data]
        elements: list[Element] = []
        for raw in raw_messages:
            message = email.message_from_bytes(raw, policy=policy.default)
            elements.extend(_message_elements(message, base=len(elements)))
        return elements


def _split_mbox(data: bytes) -> list[bytes]:
    """Messages start at a line that begins with "From ". Escaped ">From " lines in a
    body do not start with "From " and stay inside their message."""
    messages: list[list[bytes]] = []
    for line in data.splitlines(keepends=True):
        if line.startswith(b"From "):
            if len(messages) >= MAX_MESSAGES:
                raise ParseError(f"mailbox has more than {MAX_MESSAGES} messages")
            messages.append([])
        elif messages:
            messages[-1].append(line)
    if not messages:
        raise ParseError("mbox has no message separator line")
    return [b"".join(lines) for lines in messages]


def _message_elements(message: EmailMessage, base: int) -> list[Element]:
    """Header, then body elements. `base` is the list index of the first element."""
    subject = _header(message, "Subject") or None
    header_lines = [
        f"{name}: {value}"
        for name in HEADER_FIELDS
        if (value := _header(message, name))
    ]
    elements: list[Element] = []
    header_index: int | None = None
    if header_lines:
        elements.append(
            Element(
                text="\n".join(header_lines),
                modality=Modality.EMAIL,
                section=subject,
            )
        )
        header_index = base

    body = message.get_body(preferencelist=("plain", "html"))
    if body is None:
        return elements
    # Mail uses CRLF; evidence text uses LF, as every other parser does.
    content = body.get_content().replace("\r\n", "\n")
    if not content.strip():
        return elements
    if body.get_content_type() == "text/html":
        children = parse_html(content.encode("utf-8"), charset="utf-8")
    else:
        children = parse_plain(content)
    for child in children:
        elements.append(
            dataclasses.replace(
                child,
                section=child.section or subject,
                parent=header_index,
            )
        )
    return elements


def _header(message: EmailMessage, name: str) -> str:
    value = message.get(name)
    return str(value).strip() if value is not None else ""
