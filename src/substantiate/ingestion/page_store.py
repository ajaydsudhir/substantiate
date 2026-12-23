"""File store for page images and figure crops. Evidence keeps only relative paths.

Layout under the root:
    <source id>/page-0007.png          a full page
    <source id>/crops/<sha256>.png     a figure crop, named by its bytes

Only PNG is accepted. Every path that leaves the store is refused when resolved,
including absolute paths, `..` segments and symlinks that point outside the root.
Writes go to a temporary file first, so a reader never sees a partial image.
"""

import hashlib
import os
from pathlib import Path
from uuid import UUID

from substantiate.domain.evidence import Location

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
# Page images are rendered at this multiple of PDF points. A bbox maps to pixels by it.
PAGE_RENDER_SCALE = 1.5


class PageStoreError(Exception):
    """A path would leave the store, or the bytes are not a PNG."""


class PageStore:
    def __init__(self, root: Path) -> None:
        self._root = root.resolve()
        self._root.mkdir(parents=True, exist_ok=True)

    @property
    def root(self) -> Path:
        return self._root

    def save_page(self, source_id: UUID, page: int, png: bytes) -> str:
        if page < 1:
            raise ValueError("page numbers start at 1")
        return self._write(f"{source_id}/page-{page:04d}.png", png)

    def save_crop(self, source_id: UUID, png: bytes) -> str:
        """Store a crop under its content hash. The same bytes give the same path."""
        digest = hashlib.sha256(png).hexdigest()
        return self._write(f"{source_id}/crops/{digest}.png", png)

    def resolve(self, relative: str) -> Path:
        """Absolute path of a stored image. Refuses anything outside the root."""
        candidate = self._inside(relative)
        if not candidate.is_file():
            raise FileNotFoundError(relative)
        return candidate

    def _inside(self, relative: str) -> Path:
        candidate = (self._root / relative).resolve()
        if not candidate.is_relative_to(self._root):
            raise PageStoreError(f"path leaves the page store: {relative!r}")
        return candidate

    def _write(self, relative: str, png: bytes) -> str:
        if not png.startswith(PNG_SIGNATURE):
            raise PageStoreError("only PNG images are stored")
        target = self._inside(relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.parent / f"{target.name}.tmp"
        temporary.write_bytes(png)
        os.replace(temporary, target)
        return relative


def image_path_for(source_id: UUID, location: Location) -> str | None:
    """Relative path of the image that shows a piece of evidence, or None.

    A figure crop names its own image. Text and table evidence on a paged document
    shows the whole page, so its image is the page image.
    """
    if location.image_path is not None:
        return location.image_path
    if location.page is not None:
        return f"{source_id}/page-{location.page:04d}.png"
    return None
