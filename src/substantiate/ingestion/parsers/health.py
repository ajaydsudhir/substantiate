"""Health records: HL7 v2 messages and DICOM header metadata.

Both are off by default (O3, docs/security/sensitive-data.md). `health_parsers(enabled)`
returns neither when the switch is off, so the registry has no parser for these uploads
and refuses them. FHIR JSON is gated in StructuredParser.

Error messages never repeat record content: a parse error reaches the UI and the trace,
so it must not carry a patient's values. For the same reason a DICOM read error is
raised without its cause chained, since the cause can quote a value.
"""

import io
import re

from pydicom import dcmread

from substantiate.domain.enums import Modality
from substantiate.ingestion.elements import Element
from substantiate.ingestion.parsers.base import ParseError, Parser

# A message with more segments than this is refused rather than read in full.
MAX_SEGMENTS = 10_000
_SEGMENT_END = re.compile(r"\r\n|\r|\n")


class Hl7Parser:
    """HL7 v2: one element per non-empty field, addressed as "PID-5 = Doe^John"."""

    kinds = frozenset({"text"})
    extensions = frozenset({".hl7"})

    def parse(self, data: bytes, filename: str) -> list[Element]:
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            raise ParseError("HL7 message is not valid UTF-8") from None
        segments = [s for s in _SEGMENT_END.split(text) if s.strip()]
        if not segments or not segments[0].startswith("MSH|"):
            raise ParseError("not an HL7 v2 message: first segment must be MSH")
        if len(segments) > MAX_SEGMENTS:
            raise ParseError(f"HL7 message has more than {MAX_SEGMENTS} segments")
        elements: list[Element] = []
        for segment in segments:
            name = segment[:3]
            fields = segment.split("|")
            if name == "MSH":
                # MSH-1 is the field separator itself, which split() removed.
                fields = [name, "|", *fields[1:]]
            for number, value in enumerate(fields[1:], start=1):
                if value:
                    elements.append(
                        Element(
                            text=f"{name}-{number} = {value}",
                            modality=Modality.HEALTH_RECORD,
                            section=name,
                        )
                    )
        return elements


class DicomParser:
    """DICOM header: one element per top-level value, addressed by tag and keyword.

    Pixel data is never read (`stop_before_pixels`). Private tags, sequences and raw
    byte values are skipped.
    """

    kinds = frozenset({"dicom"})
    extensions = frozenset({".dcm"})

    def parse(self, data: bytes, filename: str) -> list[Element]:
        try:
            dataset = dcmread(io.BytesIO(data), stop_before_pixels=True)
        except Exception:  # pydicom raises several types on damaged input
            raise ParseError("not a readable DICOM file") from None
        elements: list[Element] = []
        for item in dataset:
            if item.is_private or item.VR == "SQ" or isinstance(item.value, bytes):
                continue
            value = str(item.value).strip()
            if not value:
                continue
            tag = f"({item.tag.group:04X},{item.tag.element:04X})"
            keyword = item.keyword or "UnknownTag"
            elements.append(
                Element(
                    text=f"{tag} {keyword} = {value}", modality=Modality.HEALTH_RECORD
                )
            )
        # pydicom warns on damaged input and returns what it managed to read. An empty
        # result is a failed read, not a file with no metadata.
        if not elements:
            raise ParseError("DICOM file has no readable header values")
        return elements


def health_parsers(enabled: bool) -> list[Parser]:
    """The HL7 and DICOM parsers when the switch is on, otherwise none."""
    return [Hl7Parser(), DicomParser()] if enabled else []
