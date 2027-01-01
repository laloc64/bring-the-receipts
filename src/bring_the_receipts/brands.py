"""The look of each invented supplier: its colour, its layout, its address and its logo.

A supplier has the same brand in every case. The logos are drawings, one for each trade, and never
have letters: the name of the supplier is always a text that can be read letter by letter.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from reportlab.lib.colors import Color, HexColor, white
from reportlab.pdfgen.canvas import Canvas

from bring_the_receipts.names import SUPPLIERS
from bring_the_receipts.reviewer import name_distance


@dataclass(frozen=True)
class Brand:
    colour: str
    layout: str
    badge: str
    address: str
    trade: str


# Each colour is dark enough for a white text on it.
_LOOKS = {
    "Quillfeather Paper": ("#1d4e89", "classic", "round", "12 Imaginary Lane, Fableham"),
    "Dunmarrow Stationers": ("#7a3b2e", "letterhead", "square", "4 Pretend Street, Mockford"),
    "Papyrella Supplies": ("#0f766e", "band", "round", "81 Invented Avenue, Sampleton"),
    "Brightmoss Cleaning": ("#2f6b3a", "sidebar", "round", "7 Madeup Road, Fableham"),
    "Sudsworth Services": ("#0369a1", "modern", "square", "30 Nowhere Street, Mockford"),
    "Glimmerdale Hygiene": ("#6d28a8", "form", "round", "19 Fictional Way, Sampleton"),
    "Cobaltree Software": ("#1e40af", "modern", "round", "5 Imaginary Lane, Sampleton"),
    "Nimblefox Systems": ("#b0410e", "band", "square", "62 Pretend Street, Fableham"),
    "Hexaloom Digital": ("#4338ca", "sidebar", "square", "9 Invented Avenue, Mockford"),
    "Saffronbury Catering": ("#a14a06", "letterhead", "round", "23 Madeup Road, Mockford"),
    "Crumbleford Foods": ("#9f1239", "classic", "square", "16 Nowhere Street, Fableham"),
    "Juniperhill Kitchen": ("#3f6212", "band", "round", "2 Fictional Way, Fableham"),
    "Swiftheron Couriers": ("#b91c1c", "band", "square", "77 Imaginary Lane, Mockford"),
    "Wagonmere Freight": ("#374151", "form", "square", "40 Pretend Street, Sampleton"),
    "Parcelwick Express": ("#92400e", "sidebar", "round", "11 Invented Avenue, Fableham"),
    "Ironthistle Hardware": ("#5b2a86", "form", "round", "58 Madeup Road, Sampleton"),
    "Boltonbrook Tools": ("#9a3412", "classic", "round", "3 Nowhere Street, Sampleton"),
    "Hammersedge Trade": ("#1f2937", "modern", "square", "26 Fictional Way, Mockford"),
    "Inkwhistle Printing": ("#a21caf", "modern", "round", "14 Imaginary Lane, Fableham"),
    "Presslington Graphics": ("#155e75", "sidebar", "square", "90 Pretend Street, Mockford"),
    "Vellumgate Press": ("#713f12", "letterhead", "round", "8 Invented Avenue, Sampleton"),
    "Oakenfjord Furniture": ("#6b3f1d", "sidebar", "round", "35 Madeup Road, Fableham"),
    "Chairwright Contract": ("#166534", "form", "square", "21 Nowhere Street, Mockford"),
    "Larchmantle Interiors": ("#9d174d", "letterhead", "square", "6 Fictional Way, Sampleton"),
    "Copperglen Maintenance": ("#9c4221", "classic", "square", "48 Imaginary Lane, Mockford"),
    "Valvestone Plumbing": ("#075985", "letterhead", "round", "17 Pretend Street, Fableham"),
    "Amperidge Electric": ("#854d0e", "form", "round", "53 Invented Avenue, Mockford"),
    "Fixwell Harrow Repairs": ("#3730a3", "classic", "round", "29 Madeup Road, Sampleton"),
}
BRANDS = {
    name: Brand(colour, layout, badge, address, trade)
    for name, trade in SUPPLIERS
    for colour, layout, badge, address in [_LOOKS[name]]
}


def brand_of(name: str) -> Brand:
    """The brand of a supplier. One with almost the same name copies the brand of the real one."""
    near = min(BRANDS, key=lambda real: (name_distance(real.casefold(), name.casefold()), real))
    return BRANDS[near]


# The logos. Each one is drawn in a square of 100 by 100, with the origin at the bottom left.


class Sketch:
    def __init__(self, canvas: Canvas, ink: Color, paper: Color) -> None:
        self.canvas, self.ink, self.paper = canvas, ink, paper

    def shape(self, *points: tuple[float, float], hole: bool = False) -> None:
        path = self.canvas.beginPath()
        path.moveTo(*points[0])
        for point in points[1:]:
            path.lineTo(*point)
        path.close()
        self.canvas.setFillColor(self.paper if hole else self.ink)
        self.canvas.drawPath(path, stroke=0, fill=1)

    def box(self, x, y, width, height, radius=0, hole=False) -> None:
        self.canvas.setFillColor(self.paper if hole else self.ink)
        self.canvas.roundRect(x, y, width, height, radius, stroke=0, fill=1)

    def disc(self, x, y, radius, hole=False) -> None:
        self.canvas.setFillColor(self.paper if hole else self.ink)
        self.canvas.circle(x, y, radius, stroke=0, fill=1)

    def stroke(self, *points: tuple[float, float], width=5, hole=False) -> None:
        self.canvas.setStrokeColor(self.paper if hole else self.ink)
        self.canvas.setLineWidth(width)
        self.canvas.setLineCap(1)
        self.canvas.setLineJoin(1)
        path = self.canvas.beginPath()
        path.moveTo(*points[0])
        for point in points[1:]:
            path.lineTo(*point)
        self.canvas.drawPath(path, stroke=1, fill=0)


def _paper(pen: Sketch) -> None:
    """Two sheets, the front one with a folded corner."""
    pen.shape((36, 24), (82, 24), (82, 84), (36, 84))
    pen.shape((16, 12), (70, 12), (70, 58), (54, 76), (16, 76), hole=True)
    pen.shape((20, 16), (66, 16), (66, 56), (50, 72), (20, 72))
    pen.shape((50, 72), (50, 56), (66, 56), hole=True)
    for y in (46, 36, 26):
        pen.stroke((28, y), (57 if y > 30 else 46, y), width=4, hole=True)


def _cleaning(pen: Sketch) -> None:
    """Three bubbles and two sparkles."""
    for x, y, radius in ((40, 40, 28), (74, 66, 15), (76, 28, 9)):
        pen.disc(x, y, radius)
        pen.disc(x, y, radius - 5, hole=True)
    pen.disc(31, 51, 5)
    for x, y, size in ((32, 84, 13), (89, 89, 8)):
        thin = size / 4
        corners = [(0, 1), (1, 1), (1, 0), (1, -1), (0, -1), (-1, -1), (-1, 0), (-1, 1)]
        pen.shape(
            *(
                (x + dx * (thin if dx * dy else size), y + dy * (thin if dx * dy else size))
                for dx, dy in corners
            )
        )


def _software(pen: Sketch) -> None:
    """A cube with its three sides apart."""
    pen.shape((50, 92), (84, 73), (50, 54), (16, 73))
    pen.shape((13, 66), (46, 47), (46, 9), (13, 28))
    pen.shape((87, 66), (54, 47), (54, 9), (87, 28))
    pen.disc(50, 73, 7, hole=True)


def _catering(pen: Sketch) -> None:
    """A covered dish with steam."""
    pen.disc(50, 32, 34)
    pen.box(10, -4, 80, 36, hole=True)
    pen.box(10, 20, 80, 8, 4)
    pen.disc(50, 70, 6)
    pen.stroke((31, 42), (38, 51), (48, 55), width=4, hole=True)
    for x in (30, 70):
        pen.stroke((x, 74), (x + 4, 80), (x - 2, 86), (x + 2, 92), width=4)


def _courier(pen: Sketch) -> None:
    """A parcel in a hurry."""
    pen.box(38, 22, 54, 54, 5)
    pen.box(60, 50, 10, 26, hole=True)
    pen.stroke((38, 50), (92, 50), width=3, hole=True)
    for y, x in ((66, 14), (49, 6), (32, 18)):
        pen.stroke((x, y), (29, y), width=6)


def _hardware(pen: Sketch) -> None:
    """A hammer over a nut."""
    pen.shape((62, 44), (80, 34), (80, 16), (62, 6), (44, 16), (44, 34))
    pen.disc(62, 25, 9, hole=True)
    pen.stroke((16, 18), (54, 66), width=10)
    pen.shape((34, 76), (62, 54), (72, 66), (66, 84), (52, 92))


def _printing(pen: Sketch) -> None:
    """A sheet that comes out of two rollers."""
    pen.box(30, 8, 40, 84, 2)
    pen.box(10, 48, 80, 22, 11, hole=True)
    pen.box(12, 50, 76, 18, 9)
    pen.box(10, 72, 80, 4, hole=True)
    pen.box(18, 76, 64, 10, 5)
    for y in (36, 26, 16):
        pen.stroke((38, y), (62 if y > 20 else 52, y), width=4, hole=True)


def _furniture(pen: Sketch) -> None:
    """An armchair."""
    pen.box(24, 36, 52, 52, 12)
    pen.box(30, 30, 40, 22, hole=True)
    pen.box(10, 24, 18, 38, 9)
    pen.box(72, 24, 18, 38, 9)
    pen.box(31, 24, 38, 22, 5)
    for x in (18, 76):
        pen.box(x, 10, 6, 16)


def _maintenance(pen: Sketch) -> None:
    """A wrench inside a wheel."""
    pen.disc(50, 50, 43)
    pen.disc(50, 50, 35, hole=True)
    pen.stroke((32, 32), (60, 60), width=11)
    pen.disc(64, 64, 15)
    pen.shape((62, 66), (70, 58), (90, 78), (82, 86), hole=True)
    pen.disc(32, 32, 4, hole=True)


LOGOS: dict[str, Callable[[Sketch], None]] = {
    "paper": _paper,
    "cleaning": _cleaning,
    "software": _software,
    "catering": _catering,
    "courier": _courier,
    "hardware": _hardware,
    "printing": _printing,
    "furniture": _furniture,
    "maintenance": _maintenance,
}


def draw_logo(canvas: Canvas, brand: Brand, x: float, y: float, size: float, on_colour=False):
    """Draw the logo on its badge. ``on_colour``: in white, over the colour of the brand."""
    badge, ink = HexColor(brand.colour), white
    if on_colour:
        badge, ink = ink, badge
    canvas.saveState()
    canvas.translate(x, y)
    canvas.scale(size / 100, size / 100)
    canvas.setFillColor(badge)
    if brand.badge == "round":
        canvas.circle(50, 50, 50, stroke=0, fill=1)
    else:
        canvas.roundRect(0, 0, 100, 100, 18, stroke=0, fill=1)
    canvas.translate(17, 17)
    canvas.scale(0.66, 0.66)
    LOGOS[brand.trade](Sketch(canvas, ink, badge))
    canvas.restoreState()
