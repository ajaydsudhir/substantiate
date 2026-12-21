import threading
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

ROBOTS = b"User-agent: *\nDisallow: /private\n"
BIG_BODY = b"x" * 3000


class _Routes(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802 - name fixed by http.server
        routes = {
            "/page": (200, "text/html", b"<html><body><p>Hello</p></body></html>"),
            "/robots.txt": (200, "text/plain", ROBOTS),
            "/private/secret": (200, "text/html", b"<p>secret</p>"),
            "/redirect": (302, "text/plain", b"", {"Location": "/page"}),
            "/loop": (302, "text/plain", b"", {"Location": "/loop"}),
            "/image": (200, "image/png", b"\x89PNG"),
            "/big": (200, "text/plain", BIG_BODY),
            "/missing": (404, "text/plain", b"nope"),
            "/server-error": (500, "text/plain", b"boom"),
        }
        status, ctype, body, *extra = routes.get(
            self.path, (404, "text/plain", b"not found")
        )
        headers = extra[0] if extra else {}
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for name, value in headers.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        return  # keep test output quiet


@pytest.fixture
def local_server() -> Iterator[str]:
    """HTTP server on 127.0.0.1 with fixed routes. Yields its base URL."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Routes)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()


def _escape(line: str) -> str:
    return line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def build_pdf_from_streams(streams: list[str]) -> bytes:
    """A PDF with one page per content stream, in Helvetica 14 for F1.

    An empty stream gives a page with no text layer, which is how an image-only
    page looks to a text parser.
    """
    objects: list[bytes] = []
    kids = " ".join(f"{3 + 2 * i} 0 R" for i in range(len(streams)))
    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {len(streams)} >>".encode())
    font_id = 3 + 2 * len(streams)
    for i, text in enumerate(streams):
        content_id = 4 + 2 * i
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Contents {content_id} 0 R "
            f"/Resources << /Font << /F1 {font_id} 0 R >> >> >>".encode()
        )
        stream = (text or "0 0 1 rg 100 100 200 200 re f").encode()
        objects.append(
            f"<< /Length {len(stream)} >>\nstream\n".encode() + stream + b"\nendstream"
        )
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")

    out = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref}\n%%EOF\n"
    ).encode()
    return bytes(out)


def build_pdf(pages: list[list[str]]) -> bytes:
    """One page per inner list; each line is set one below the previous one."""
    streams = []
    for lines in pages:
        if not lines:
            streams.append("")
            continue
        ops = ["BT /F1 14 Tf 72 720 Td"]
        ops += [f"({_escape(line)}) Tj 0 -24 Td" for line in lines]
        ops.append("ET")
        streams.append("\n".join(ops))
    return build_pdf_from_streams(streams)


@pytest.fixture
def make_pdf() -> Callable[[list[list[str]]], bytes]:
    return build_pdf


@pytest.fixture
def make_pdf_streams() -> Callable[[list[str]], bytes]:
    return build_pdf_from_streams
