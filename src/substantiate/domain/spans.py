"""Where a piece of evidence sits in its source, one type per kind of source.

A span is what a claim cites: the characters, cells, pointer, path, lines, page region
or time range that a quote came from. Spans are validated on construction, so a
malformed reference cannot be stored. In JSON they are discriminated by `kind`.
"""

import re
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

_CELL = r"[A-Z]{1,3}[1-9][0-9]{0,6}"
_CELL_RANGE = re.compile(rf"^{_CELL}(:{_CELL})?$")
# RFC 6901: "~" is only ever written as "~0" or "~1".
_JSON_POINTER = re.compile(r"^(?:/(?:[^~/]|~[01])*)*$")
# Element names, 1-based sibling positions, and one optional trailing attribute.
_XPATH = re.compile(
    r"^(?:/[A-Za-z_][\w.\-]*(?:\[[1-9][0-9]*\])?)+(?:/@[A-Za-z_][\w.\-]*)?$"
)


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class BoundingBox(_Frozen):
    """Page region in PDF points, origin at the top-left corner."""

    x0: float = Field(ge=0)
    y0: float = Field(ge=0)
    x1: float = Field(ge=0)
    y1: float = Field(ge=0)

    @model_validator(mode="after")
    def check_corners(self) -> Self:
        if self.x0 >= self.x1 or self.y0 >= self.y1:
            raise ValueError("bbox needs x0 < x1 and y0 < y1")
        return self


class CharSpan(_Frozen):
    """Characters [start, end) of a text source, counted in Python str indices."""

    kind: Literal["char"] = "char"
    start: int = Field(ge=0)
    end: int = Field(gt=0)

    @model_validator(mode="after")
    def check_order(self) -> Self:
        if self.end <= self.start:
            raise ValueError("char span needs end > start")
        return self


class CellSpan(_Frozen):
    """A cell or a rectangular block of cells, in A1 notation: "B7" or "A2:C2"."""

    kind: Literal["cells"] = "cells"
    ref: str

    @model_validator(mode="after")
    def check_ref(self) -> Self:
        if not _CELL_RANGE.match(self.ref):
            raise ValueError("cell ref must be A1 notation, for example B7 or A2:C2")
        return self


class JsonPointerSpan(_Frozen):
    """A value in a JSON or YAML document, by RFC 6901 pointer; "" is the whole."""

    kind: Literal["json_pointer"] = "json_pointer"
    pointer: str

    @model_validator(mode="after")
    def check_pointer(self) -> Self:
        if not _JSON_POINTER.match(self.pointer):
            raise ValueError("JSON pointer must be empty or start with / and escape ~")
        return self


class XPathSpan(_Frozen):
    """An XML element or attribute: "/catalog/book[2]/@id"; positions start at 1."""

    kind: Literal["xpath"] = "xpath"
    path: str

    @model_validator(mode="after")
    def check_path(self) -> Self:
        if not _XPATH.match(self.path):
            raise ValueError("XPath must be /name[n]/... with an optional /@attribute")
        return self


class LineSpan(_Frozen):
    """Lines start to end, inclusive, counted from 1."""

    kind: Literal["lines"] = "lines"
    start: int = Field(ge=1)
    end: int = Field(ge=1)

    @model_validator(mode="after")
    def check_order(self) -> Self:
        if self.end < self.start:
            raise ValueError("line span needs end >= start")
        return self


class PageBBoxSpan(_Frozen):
    """A region of one PDF page, in points with the origin at the top-left corner."""

    kind: Literal["page_bbox"] = "page_bbox"
    page: int = Field(ge=1)
    bbox: BoundingBox


class TimeSpan(_Frozen):
    """A stretch of audio or video, in seconds from the start."""

    kind: Literal["time"] = "time"
    start: float = Field(ge=0)
    end: float = Field(ge=0)

    @model_validator(mode="after")
    def check_order(self) -> Self:
        if self.end <= self.start:
            raise ValueError("time span needs end > start")
        return self


Span = Annotated[
    CharSpan
    | CellSpan
    | JsonPointerSpan
    | XPathSpan
    | LineSpan
    | PageBBoxSpan
    | TimeSpan,
    Field(discriminator="kind"),
]
