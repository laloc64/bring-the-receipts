"""Turns a PDF page into an image that looks scanned. Nothing ever covers a text."""

from __future__ import annotations

import io
import math
from collections.abc import Callable

from PIL import Image, ImageChops, ImageDraw, ImageFilter
from reportlab.lib.colors import HexColor
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

from bring_the_receipts.pdf_check import MARGIN, Box, Page, Unreadable, render, touch
from bring_the_receipts.rng import Rng

DPI = 200
MAX_BYTES = 400_000  # Of each scanned page: they go to Git and to the web
CLEAR = 8  # Points between a text and a stamp or a stain
STAMP_SIZE, STAIN_SIZE = (168, 76), (124, 124)
STEP = 12
NewCanvas = Callable[[io.BytesIO], Canvas]


def _stamp(rng: Rng, new_canvas: NewCanvas, text: str) -> Image.Image:
    """Without a date: another one could be confused with the ones of the invoice."""
    buffer = io.BytesIO()
    canvas = new_canvas(buffer)
    width, height = STAMP_SIZE
    canvas.setPageSize(STAMP_SIZE)
    color = HexColor(rng.choice(["#b3261e", "#1e4fa3", "#5b3a8c"]))
    canvas.setStrokeColor(color)
    canvas.setFillColor(color)
    canvas.translate(width / 2, height / 2)
    canvas.rotate(rng.integer(4, 11) * rng.choice([-1, 1]))
    canvas.setLineWidth(2.4)
    canvas.roundRect(-70, -19, 140, 38, 5)
    canvas.setLineWidth(0.8)
    canvas.roundRect(-66, -15, 132, 30, 3)
    canvas.setFont("Helvetica-Bold", 21)
    canvas.drawCentredString(0, -7.5, text)
    canvas.save()
    image = render(buffer.getvalue(), 0, DPI)
    # The ink is lighter in some places.
    small = Image.frombytes("L", (28, 13), rng.bytes(28 * 13)).point(lambda v: v // 3)
    worn = small.resize(image.size, Image.Resampling.BICUBIC).convert("RGB")
    return ImageChops.lighter(image, ImageChops.screen(image, worn))


def _stain(rng: Rng) -> Image.Image:
    """The ring that a cup of coffee leaves."""
    side = round(STAIN_SIZE[0] * DPI / 72)
    ink = Image.new("L", (side, side), 0)
    draw = ImageDraw.Draw(ink)
    edge = round(side * 0.07)
    for grow, strength in ((0, 70), (5, 120), (9, 60)):
        draw.ellipse((edge + grow, edge + grow, side - edge - grow, side - edge - grow),
                     outline=strength, width=5)  # fmt: skip
    draw.ellipse((edge + 14, edge + 14, side - edge - 14, side - edge - 14), fill=14)
    for _ in range(3):
        x, y, radius = (rng.integer(side // 4, 3 * side // 4) for _ in range(3))
        radius = radius // 30
        draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=70)
    patches = Image.frombytes("L", (6, 6), rng.bytes(36)).point(lambda v: 90 + v * 165 // 255)
    ink = ImageChops.multiply(ink, patches.resize(ink.size, Image.Resampling.BICUBIC))
    ink = ink.filter(ImageFilter.GaussianBlur(1.6))
    paper = Image.new("RGB", ink.size, "white")
    paper.paste(Image.new("RGB", ink.size, "#6f4320"), mask=ink)
    return paper


def _find_place(size: tuple[int, int], taken: list[Box], page: Page, rng: Rng) -> Box | None:
    width, height = size
    places = []
    for x in range(MARGIN, int(page.width) - MARGIN - width, STEP):
        for y in range(MARGIN, int(page.height) - MARGIN - height, STEP):
            box = (x, y, x + width, y + height)
            if not any(touch(box, other, CLEAR) for other in taken):
                places.append(box)
    return rng.choice(places) if places else None


def add_marks(image: Image.Image, marks: list[tuple[Image.Image, Box]], page: Page) -> Image.Image:
    """Put each mark in its place, and prove that its ink does not touch any text."""
    scale = image.width / page.width
    layer = Image.new("RGB", image.size, "white")
    for mark, (left, _, _, top) in marks:
        sheet = Image.new("RGB", image.size, "white")
        sheet.paste(mark, (round(left * scale), round((page.height - top) * scale)))
        layer = ImageChops.multiply(layer, sheet)
    ink = ImageChops.invert(layer.convert("L"))
    for text, (left, bottom, right, top) in page.texts:
        area = (
            math.floor(left * scale),
            math.floor((page.height - top) * scale),
            math.ceil(right * scale),
            math.ceil((page.height - bottom) * scale),
        )
        if ink.crop(area).getbbox():
            raise Unreadable(f"a mark touches {text!r}")
    return ImageChops.multiply(image, layer)


def _check_turn(page: Page, degrees: float) -> None:
    """The corners of every text must still be in the page when it is turned."""
    turn = math.radians(degrees)
    middle_x, middle_y = page.width / 2, page.height / 2
    for text, (left, bottom, right, top) in page.texts:
        for x, y in ((left, bottom), (left, top), (right, bottom), (right, top)):
            dx, dy = x - middle_x, y - middle_y
            new_x = middle_x + dx * math.cos(turn) - dy * math.sin(turn)
            new_y = middle_y + dx * math.sin(turn) + dy * math.cos(turn)
            if not (0 < new_x < page.width and 0 < new_y < page.height):
                raise Unreadable(f"{text!r} is cut by the scanner")


def _to_jpeg(image: Image.Image, limit: int) -> bytes:
    for quality in range(72, 24, -6):
        jpeg = io.BytesIO()
        image.save(jpeg, "JPEG", quality=quality, optimize=True)
        if len(jpeg.getvalue()) <= limit:
            return jpeg.getvalue()
    raise Unreadable("a scanned page is too big")


def scan(pdf: bytes, page: Page, rng: Rng, new_canvas: NewCanvas, stamp: str = "RECEIVED") -> bytes:
    """Tilted, with noise, and sometimes with a stamp or a coffee stain where there is no text."""
    image = render(pdf, 0, DPI)
    taken = [box for _, box in page.texts]
    marks = []
    for percent, size, draw in (
        (50, STAMP_SIZE, lambda: _stamp(rng, new_canvas, stamp)),
        (35, STAIN_SIZE, lambda: _stain(rng)),
    ):
        if rng.chance(percent) and (place := _find_place(size, taken, page, rng)):
            marks.append((draw(), place))
            taken.append(place)
    image = add_marks(image, marks, page)
    degrees = rng.integer(4, 15) * rng.choice([-1, 1]) / 10
    _check_turn(page, degrees)
    paper = (250, 248, 243)
    image = ImageChops.multiply(image, Image.new("RGB", image.size, paper))
    image = image.rotate(degrees, Image.Resampling.BICUBIC, fillcolor=(226, 224, 219))
    image = image.filter(ImageFilter.GaussianBlur(0.6))
    grain = Image.frombytes("L", image.size, rng.bytes(image.width * image.height))
    image = ImageChops.subtract(image, grain.point(lambda v: v // 16).convert("RGB"))
    jpeg = _to_jpeg(image, MAX_BYTES - 5_000)  # The rest is for the PDF itself
    buffer = io.BytesIO()
    canvas = new_canvas(buffer)
    canvas.drawImage(ImageReader(io.BytesIO(jpeg)), 0, 0, page.width, page.height)
    canvas.save()
    if len(buffer.getvalue()) >= MAX_BYTES:
        raise Unreadable("a scanned page is too big")
    return buffer.getvalue()
