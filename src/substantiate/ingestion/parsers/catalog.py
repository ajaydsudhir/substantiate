"""The parsers the upload route uses. Parsers that need a model or an external tool
(image description, audio and video transcription, DICOM) are not listed: those
uploads are stored and reported as not parsed, never guessed at."""

from substantiate.ingestion.parsers.code import CodeParser
from substantiate.ingestion.parsers.email import EmailParser
from substantiate.ingestion.parsers.health import Hl7Parser
from substantiate.ingestion.parsers.office import OfficeParser
from substantiate.ingestion.parsers.registry import ParserRegistry
from substantiate.ingestion.parsers.structured import StructuredParser
from substantiate.ingestion.parsers.tabular import CsvParser, XlsxParser
from substantiate.ingestion.parsers.text import TextParser


def upload_registry(*, health_records: bool) -> ParserRegistry:
    """Health records (FHIR, HL7 v2) parse only when the owner enabled them (O3)."""
    parsers = [
        TextParser(),
        CsvParser(),
        XlsxParser(),
        StructuredParser(health_records=health_records),
        CodeParser(),
        EmailParser(),
        OfficeParser(),
    ]
    if health_records:
        parsers.append(Hl7Parser())
    return ParserRegistry(parsers)
