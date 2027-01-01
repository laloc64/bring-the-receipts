"""Proves, before a case is saved, that each text of a PDF can be seen and read.

A PDF can have a text that nobody sees: covered, on top of another, outside the page or white on
white. Finding it in the file is not enough, so this looks at where each text is, in the PDF itself.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from itertools import combinations

import pypdfium2
import pypdfium2.raw as pdfium
from PIL import Image

Box = tuple[float, float, float, float]  # Left, bottom, right and top, in points
MARGIN = 18  # Printers and scanners lose the edge of the page
GAP = 0.6  # Between two texts
MIN_CONTRAST = 75  # Of 255
CHECK_DPI = 144


class Unreadable(Exception):
    """A document has a datum that the player could not read."""


@dataclass(frozen=True)
class Page:
    width: float
    height: float
    texts: tuple[tuple[str, Box], ...]  # In the order in which they were drawn


def touch(a: Box, b: Box, gap: float = 0) -> bool:
    return a[0] < b[2] + gap and b[0] < a[2] + gap and a[1] < b[3] + gap and b[1] < a[3] + gap


def _contains(outside: Box, inside: Box) -> bool:
    return (
        outside[0] <= inside[0]
        and outside[1] <= inside[1]
        and outside[2] >= inside[2]
        and outside[3] >= inside[3]
    )


def render(pdf: bytes, number: int, dpi: int) -> Image.Image:
    with pypdfium2.PdfDocument(pdf) as document:
        return document[number].render(scale=dpi / 72).to_pil().convert("RGB")


def _check_contrast(image: Image.Image, page: Page) -> None:
    grey = image.convert("L")
    scale = grey.width / page.width
    for text, (left, bottom, right, top) in page.texts:
        area = (
            int(left * scale),
            int((page.height - top) * scale),
            int(right * scale) + 1,
            int((page.height - bottom) * scale) + 1,
        )
        darkest, lightest = grey.crop(area).getextrema()
        if lightest - darkest < MIN_CONTRAST:
            raise Unreadable(f"{text!r} cannot be told from its background")


def _read_page(source: pypdfium2.PdfPage) -> Page:
    width, height = source.get_size()
    texts: list[tuple[str, Box]] = []
    shapes: list[tuple[int, Box]] = []  # With how many texts there were before each one
    for item in source.get_objects(textpage=source.get_textpage()):
        box = tuple(item.get_bounds())
        if item.type == pdfium.FPDF_PAGEOBJ_TEXT:
            texts.append((item.extract().strip(), box))
        else:
            shapes.append((len(texts), box))

    for text, box in texts:
        if not text:
            raise Unreadable("there is a text without letters")
        if not _contains((MARGIN, MARGIN, width - MARGIN, height - MARGIN), box):
            raise Unreadable(f"{text!r} is outside the page")
    for (one, box), (other, other_box) in combinations(texts, 2):
        if touch(box, other_box, GAP):
            raise Unreadable(f"{one!r} touches {other!r}")
    # A drawing can be the background of a text, but it cannot cross it or come after it.
    for before, shape in shapes:
        for i, (text, box) in enumerate(texts):
            if touch(box, shape) and (i < before or not _contains(shape, box)):
                raise Unreadable(f"a drawing touches {text!r}")
    return Page(width, height, tuple(texts))


def check_pdf(pdf: bytes, expected: Iterable[Sequence[str]]) -> list[Page]:
    """Check that everything can be seen, and that the PDF has each group of texts of ``expected``.

    A group is a label with its value, or the cells of a row. Its texts must be drawn one after
    the other, so a right value with the label of another one is not enough.
    """
    with pypdfium2.PdfDocument(pdf) as document:
        pages = [_read_page(page) for page in document]
    for number, page in enumerate(pages):
        _check_contrast(render(pdf, number, CHECK_DPI), page)
    for group in expected:
        size = len(group)
        if not any(
            tuple(text for text, _ in page.texts[i : i + size]) == tuple(group)
            for page in pages
            for i in range(len(page.texts) - size + 1)
        ):
            raise Unreadable(f"{' '.join(group)!r} is missing")
    return pages
