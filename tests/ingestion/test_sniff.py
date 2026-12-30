"""Upload type check: the declared type (file extension) must match the bytes."""

import io
import zipfile

import pytest

from substantiate.ingestion.sniff import UnsupportedUpload, check_upload, sniff

PDF = b"%PDF-1.7\n%\xe2\xe3\n1 0 obj\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 16
GIF = b"GIF89a" + b"\x00" * 16
WEBP = b"RIFF\x24\x00\x00\x00WEBPVP8 " + b"\x00" * 16


def _zip(names: list[str]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name in names:
            archive.writestr(name, "x")
    return buffer.getvalue()


@pytest.mark.parametrize(
    ("data", "kind"),
    [
        (PDF, "pdf"),
        (PNG, "png"),
        (JPEG, "jpeg"),
        (GIF, "gif"),
        (WEBP, "webp"),
        (_zip(["[Content_Types].xml", "word/document.xml"]), "ooxml"),
        (b"plain text\nsecond line\n", "text"),
    ],
)
def test_sniff_recognises_each_kind(data: bytes, kind: str) -> None:
    assert sniff(data) == kind


@pytest.mark.parametrize(
    ("filename", "data"),
    [
        ("paper.pdf", PDF),
        ("figure.png", PNG),
        ("photo.jpg", JPEG),
        ("photo.jpeg", JPEG),
        ("chart.gif", GIF),
        ("chart.webp", WEBP),
        ("report.docx", _zip(["[Content_Types].xml"])),
        ("deck.pptx", _zip(["[Content_Types].xml"])),
        ("book.xlsx", _zip(["[Content_Types].xml"])),
        ("notes.txt", b"hello\n"),
        ("notes.md", b"# Title\n"),
        ("rows.csv", b"a,b\n1,2\n"),
        ("rows.tsv", b"a\tb\n1\t2\n"),
        ("data.json", b'{"a": 1}'),
        ("page.html", b"<html></html>"),
    ],
)
def test_a_matching_upload_is_accepted(filename: str, data: bytes) -> None:
    check_upload(filename, data)  # no exception


def test_a_pdf_name_with_png_bytes_is_refused() -> None:
    with pytest.raises(UnsupportedUpload, match="declared pdf, found png"):
        check_upload("paper.pdf", PNG)


def test_an_unknown_extension_is_refused() -> None:
    with pytest.raises(UnsupportedUpload, match="not supported"):
        check_upload("program.exe", b"MZ\x90\x00" + b"\x00" * 20)


def test_unknown_bytes_with_a_known_extension_are_refused() -> None:
    with pytest.raises(UnsupportedUpload):
        check_upload("notes.txt", b"\x7fELF\x02\x01\x01\x00" + b"\x00" * 16)


def test_text_with_a_nul_byte_is_not_text() -> None:
    with pytest.raises(UnsupportedUpload):
        check_upload("notes.txt", b"abc\x00def")


def test_text_that_is_not_utf8_is_refused() -> None:
    with pytest.raises(UnsupportedUpload):
        check_upload("notes.txt", b"caf\xe9 without utf-8")


def test_a_zip_without_office_parts_is_not_a_docx() -> None:
    with pytest.raises(UnsupportedUpload, match="declared ooxml, found zip"):
        check_upload("report.docx", _zip(["readme.txt"]))


def test_a_broken_zip_is_refused_as_unknown() -> None:
    with pytest.raises(UnsupportedUpload):
        check_upload("report.docx", b"PK\x03\x04 truncated")


def test_an_empty_filename_is_refused() -> None:
    with pytest.raises(UnsupportedUpload, match="filename"):
        check_upload("", b"hello")
