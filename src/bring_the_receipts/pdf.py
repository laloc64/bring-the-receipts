"""Draws the documents of a case as PDF files: invoices, credit notes and the bank statement.

It gets a ``Case``, which has nothing that the player cannot see, and random choices of its own, so
the look of a document cannot say anything about the errors.

The documents of a case are in English. The page of the game also shows them in Spanish, with the
same data and the same look: that is only another picture, and it is never sealed.
"""

from __future__ import annotations

import io
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from typing import NamedTuple

from reportlab import rl_config
from reportlab.lib.colors import Color, HexColor, white
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen.canvas import Canvas

from bring_the_receipts import spanish
from bring_the_receipts.brands import Brand, brand_of, draw_logo
from bring_the_receipts.documents import BANK_PDF, credit_note_pdf, invoice_pdf
from bring_the_receipts.models import Case, CreditNote, Invoice, Movement
from bring_the_receipts.pdf_check import Page, Unreadable, check_pdf
from bring_the_receipts.rng import Rng
from bring_the_receipts.scan import scan

rl_config.useA85 = 0  # As text, the scanned pages would be a quarter bigger

FOOTER = "Fictional document"
BANK = "Wrenhollow Bank"
WIDTH, HEIGHT = A4
LEFT, RIGHT = 48, 547
INK, GREY, RULE = HexColor("#1f2933"), HexColor("#52606d"), HexColor("#cbd2d9")
PALE = HexColor("#f1f4f7")
MONTHS = (
    "January February March April May June July August September October November December"
).split()
FONTS = {
    "Helvetica": ("Helvetica", "Helvetica-Bold"),
    "Times": ("Times-Roman", "Times-Bold"),
    "Courier": ("Courier", "Courier-Bold"),
}


# The month is always in letters, or the date is in ISO format. Never depends on the locale.


def long_date(day: date) -> str:
    return f"{day.day} {MONTHS[day.month - 1]} {day.year}"


def us_date(day: date) -> str:
    return f"{MONTHS[day.month - 1]} {day.day}, {day.year}"


def short_date(day: date) -> str:
    return f"{day.day} {MONTHS[day.month - 1][:3]} {day.year}"


def iso_date(day: date) -> str:
    return day.isoformat()


class Words(NamedTuple):
    """How a language writes what is not in the data."""

    say: Callable[[str], str]
    movement: Callable[[str], str]
    short_date: Callable[[date], str]
    long_date: Callable[[date], str]


WORDS = {
    "en": Words(str, str, short_date, long_date),
    "es": Words(spanish.say, spanish.movement, spanish.short_date, spanish.short_date),
}


# Always with two decimals, a point before them and commas in the thousands.


def dollars(amount: Decimal) -> str:
    return f"${amount:,.2f}"


def plain(amount: Decimal) -> str:
    return f"{amount:,.2f}"


def signed(amount: Decimal) -> str:
    return f"{amount:+,.2f}"


@dataclass(frozen=True)
class Style:
    """How a layout calls each thing and writes dates and amounts."""

    title: str
    number: str
    order: str
    issued: str
    due: str
    customer: str
    tax_id: str
    account: str
    subtotal: str
    tax: str
    total: str
    headers: tuple[str, str, str, str]
    date: Callable[[date], str]
    money: Callable[[Decimal], str]
    thanks: str


STYLES = {
    "classic": Style(
        "INVOICE", "Invoice no.", "PO", "Invoice date", "Due date", "Bill to", "Tax ID",
        "Bank account", "Subtotal", "Tax", "Total (USD)",
        ("Description", "Qty", "Unit price", "Amount"), long_date, dollars,
        "Thank you for your business.",
    ),
    "band": Style(
        "INVOICE", "Invoice number", "Your order", "Issued", "Pay by", "Invoice to", "Tax reg.",
        "Pay into account", "Net amount", "Sales tax", "Total due (USD)",
        ("Item", "Quantity", "Price each", "Line total"), us_date, dollars,
        "Questions about this invoice? We are happy to help.",
    ),
    "sidebar": Style(
        "Bill", "Bill no.", "Order ref.", "Bill date", "Payment due", "Billed to", "Tax number",
        "Account to pay", "Sum of items", "Tax", "Amount to pay (USD)",
        ("What", "Units", "Each", "Amount"), short_date, plain,
        "It was a pleasure to work with you.",
    ),
    "letterhead": Style(
        "Invoice", "Invoice No.", "Purchase order", "Date of issue", "Due on", "Charged to",
        "Tax registration", "Payable to account", "Subtotal", "Sales tax", "Total, US dollars",
        ("Particulars", "Quantity", "Unit price", "Amount"), long_date, plain,
        "With our compliments.",
    ),
    "form": Style(
        "BILL", "Bill no.", "Customer PO", "Bill date", "Pay by", "Customer", "Supplier tax no.",
        "Remit to account", "Net", "Tax", "Total USD",
        ("Item", "Qty", "Price", "Amount"), iso_date, plain,
        "Keep this copy for your records.",
    ),
    "modern": Style(
        "Invoice", "Invoice #", "PO number", "Issued on", "Due by", "For", "Tax ID",
        "Send payment to", "Items", "Tax", "Total in USD",
        ("Description", "Quantity", "Rate", "Amount"), us_date, dollars,
        "Made with care.",
    ),
}  # fmt: skip

Pair = tuple[str, str]


@dataclass(frozen=True)
class Sheet:
    """The texts of an invoice or a credit note, ready to draw."""

    title: str
    supplier: str
    tax_id: Pair | None
    customer: Pair
    details: tuple[Pair, ...]
    headers: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]
    totals: tuple[Pair, ...]  # The last one is the total
    account: Pair | None
    note: str
    footer: str = FOOTER

    def groups(self) -> list[tuple[str, ...]]:
        """What the PDF must have: each value next to its own label."""
        pairs = [self.customer, *self.details, *self.totals]
        pairs += [pair for pair in (self.tax_id, self.account) if pair]
        return [(self.title,), (self.supplier,), (self.footer,), self.headers, *pairs, *self.rows]


def invoice_sheet(invoice: Invoice, company: str, style: Style) -> Sheet:
    money, day = style.money, style.date
    return Sheet(
        style.title,
        invoice.supplier_name,
        (style.tax_id, invoice.supplier_tax_id),
        (style.customer, company),
        (
            (style.number, invoice.number),
            (style.order, invoice.order_number),
            (style.issued, day(invoice.issue_date)),
            (style.due, day(invoice.due_date)),
        ),
        style.headers,
        tuple(
            (line.description, str(line.quantity), money(line.unit_price), money(line.amount))
            for line in invoice.lines
        ),
        (
            (style.subtotal, money(invoice.subtotal)),
            (f"{style.tax} ({invoice.tax_rate_pct}%)", money(invoice.tax)),
            (style.total, money(invoice.total)),
        ),
        (style.account, invoice.bank_account),
        style.thanks,
    )


def credit_note_sheet(note: CreditNote, company: str, style: Style) -> Sheet:
    money = style.money
    return Sheet(
        "CREDIT NOTE" if style.title.isupper() else "Credit note",
        note.supplier_name,
        None,
        (style.customer, company),
        (
            ("Credit note no.", note.number),
            (style.number, note.invoice_number),
            ("Credit date", style.date(note.issue_date)),
        ),
        ("Reason", style.headers[-1]),
        ((note.reason, money(note.subtotal)),),
        (
            (style.subtotal, money(note.subtotal)),
            (style.tax, money(note.tax)),
            ("Total credit (USD)", money(note.total)),
        ),
        None,
        "We will return this amount to your bank account.",
    )


def sheet_of(
    document: Invoice | CreditNote, company: str, style: Style, language: str = "en"
) -> Sheet:
    make = invoice_sheet if isinstance(document, Invoice) else credit_note_sheet
    if language == "en":
        return make(document, company, style)
    say, _, short_day, _ = WORDS[language]
    sheet = make(document, company, replace(style, date=short_day))

    def pair(found: Pair | None) -> Pair | None:
        return found and (say(found[0]), found[1])

    return replace(
        sheet,
        title=say(sheet.title),
        tax_id=pair(sheet.tax_id),
        customer=pair(sheet.customer),
        details=tuple(map(pair, sheet.details)),
        headers=tuple(map(say, sheet.headers)),
        rows=tuple((say(text), *numbers) for text, *numbers in sheet.rows),
        totals=tuple(map(pair, sheet.totals)),
        account=pair(sheet.account),
        note=say(sheet.note),
        footer=say(sheet.footer),
    )


class Pen:
    """Draws with the vertical position measured from the top of the page."""

    def __init__(self, canvas: Canvas, family: str = "Helvetica") -> None:
        self.canvas = canvas
        self.fonts = FONTS[family]

    def width(self, text: str, size: float, bold: bool = False) -> float:
        return stringWidth(text, self.fonts[bold], size)

    def text(self, x, y, text, size=9.5, bold=False, color: Color = INK, align="left") -> None:
        self.canvas.setFont(self.fonts[bold], size)
        self.canvas.setFillColor(color)
        draw = {
            "left": self.canvas.drawString,
            "right": self.canvas.drawRightString,
            "center": self.canvas.drawCentredString,
        }[align]
        draw(x, HEIGHT - y, text)

    def inline(self, x, y, pair: Pair, size=9, label=GREY, value=INK, center=False) -> None:
        """A label and its value in the same line."""
        label_width = self.width(pair[0], size) + 6
        if center:
            x -= (label_width + self.width(pair[1], size, True)) / 2
        self.text(x, y, pair[0], size, color=label)
        self.text(x + label_width, y, pair[1], size, True, value)

    def stacked(self, x, y, pair: Pair, size=10, label=GREY, value=INK) -> None:
        """A label with its value below."""
        self.text(x, y, pair[0], 8, color=label)
        self.text(x, y + 15, pair[1], size, True, value)

    def rule(self, x0, x1, y, color=RULE, width=0.8) -> None:
        self.canvas.setStrokeColor(color)
        self.canvas.setLineWidth(width)
        self.canvas.line(x0, HEIGHT - y, x1, HEIGHT - y)

    def box(self, x, y, width, height, fill=None, stroke=None, radius=0, line=0.8) -> None:
        if fill:
            self.canvas.setFillColor(fill)
        if stroke:
            self.canvas.setStrokeColor(stroke)
            self.canvas.setLineWidth(line)
        self.canvas.roundRect(
            x, HEIGHT - y - height, width, height, radius, stroke=bool(stroke), fill=bool(fill)
        )

    def logo(self, brand: Brand, x, y, size, on_colour=False) -> None:
        draw_logo(self.canvas, brand, x, HEIGHT - y - size, size, on_colour)

    def footer(self, text: str, x=WIDTH / 2) -> None:
        self.text(x, HEIGHT - 28, text, 7.5, color=GREY, align="center")

    def row(self, x0, x1, y, cells: Sequence[str], size=9.5, bold=False, color=INK) -> None:
        """Two columns, or four: the text and its numbers."""
        spots = (1,) if len(cells) == 2 else (0.6, 0.8, 1)
        self.text(x0, y, cells[0], size, bold, color)
        for spot, cell in zip(spots, cells[1:], strict=True):
            self.text(x0 + (x1 - x0) * spot, y, cell, size, bold, color, "right")


# The layouts of the invoices


def draw_classic(pen: Pen, brand: Brand, sheet: Sheet) -> None:
    color = HexColor(brand.colour)
    pen.logo(brand, LEFT, 42, 58)
    pen.text(120, 62, sheet.supplier, 17, True, color)
    pen.text(120, 79, brand.address, 9, color=GREY)
    if sheet.tax_id:
        pen.inline(120, 95, sheet.tax_id)
    pen.text(RIGHT, 64, sheet.title, 20, True, align="right")
    pen.rule(LEFT, RIGHT, 120, color, 1.6)
    pen.text(LEFT, 148, sheet.customer[0], 8.5, True, color)
    pen.text(LEFT, 165, sheet.customer[1], 11, True)
    for i, (label, value) in enumerate(sheet.details):
        pen.text(352, 148 + 18 * i, label, color=GREY)
        pen.text(RIGHT, 148 + 18 * i, value, 11.5 if i == 0 else 9.5, i == 0, align="right")
    y = 252
    pen.row(LEFT, RIGHT, y, sheet.headers, 8.5, True, color)
    pen.rule(LEFT, RIGHT, y + 8, color, 1.2)
    for row in sheet.rows:
        y += 26
        pen.row(LEFT, RIGHT, y, row)
        pen.rule(LEFT, RIGHT, y + 10)
    y += 38
    for label, value in sheet.totals[:-1]:
        pen.text(352, y, label, color=GREY)
        pen.text(RIGHT, y, value, align="right")
        y += 19
    pen.rule(352, RIGHT, y - 7, color, 1.2)
    label, value = sheet.totals[-1]
    pen.text(352, y + 13, label, 12, True)
    pen.text(RIGHT, y + 13, value, 12, True, align="right")
    if sheet.account:
        pen.box(LEFT, y + 48, 250, 50, PALE, radius=4)
        pen.stacked(LEFT + 14, y + 66, sheet.account, 12)
    pen.text(LEFT, 772, sheet.note, 9, color=GREY)


def draw_band(pen: Pen, brand: Brand, sheet: Sheet) -> None:
    color = HexColor(brand.colour)
    pen.box(0, 0, WIDTH, 132, color)
    pen.logo(brand, LEFT, 36, 62, on_colour=True)
    pen.text(126, 60, sheet.supplier, 18, True, white)
    pen.text(126, 78, brand.address, 9, color=white)
    if sheet.tax_id:
        pen.inline(126, 94, sheet.tax_id, label=white, value=white)
    pen.text(RIGHT, 61, sheet.title, 15 if len(sheet.title) > 8 else 21, True, white, "right")
    for i, pair in enumerate(sheet.details):
        pen.stacked(LEFT + 128 * i, 162, pair)
    pen.rule(LEFT, RIGHT, 194)
    pen.stacked(LEFT, 216, sheet.customer, 11)
    pen.box(LEFT, 262, RIGHT - LEFT, 24, color)
    y = 278
    pen.row(LEFT + 10, RIGHT - 10, y, sheet.headers, 9, True, white)
    for i, row in enumerate(sheet.rows):
        y += 26
        if i % 2 == 0:
            pen.box(LEFT, y - 18, RIGHT - LEFT, 26, PALE)
        pen.row(LEFT + 10, RIGHT - 10, y, row)
    y += 40
    for label, value in sheet.totals[:-1]:
        pen.text(340, y, label, color=GREY)
        pen.text(RIGHT - 10, y, value, align="right")
        y += 20
    # Dark on light: white on colour is harder to read in a scan.
    pen.rule(328, RIGHT, y - 5, color, 2.4)
    label, value = sheet.totals[-1]
    pen.text(340, y + 16, label, 11, True, color)
    pen.text(RIGHT - 10, y + 16, value, 15, True, color, "right")
    if sheet.account:
        pen.stacked(LEFT, y + 2, sheet.account, 12)
    pen.text(WIDTH / 2, 780, sheet.note, 9, color=GREY, align="center")


def draw_sidebar(pen: Pen, brand: Brand, sheet: Sheet) -> None:
    color, side, x = HexColor(brand.colour), 178, 206
    pen.box(0, 0, side, HEIGHT, color)
    pen.logo(brand, 30, 42, 74, on_colour=True)
    for i, pair in enumerate((*sheet.details, sheet.customer)):
        size = 13 if i == 0 else 10
        pen.stacked(30, 158 + 44 * i, pair, size, label=white, value=white)
    if sheet.account:
        pen.rule(30, side - 30, 392, white)
        pen.stacked(30, 416, sheet.account, 12, white, white)
    pen.text(x, 62, sheet.supplier, 18, True, color)
    pen.text(x, 79, brand.address, 9, color=GREY)
    if sheet.tax_id:
        pen.inline(x, 95, sheet.tax_id)
    pen.text(x, 166, sheet.title, 30, True)
    y = 212
    pen.row(x, RIGHT, y, sheet.headers, 8.5, color=GREY)
    pen.rule(x, RIGHT, y + 9, INK, 1)
    for row in sheet.rows:
        y += 28
        pen.row(x, RIGHT, y, row, 9)
        pen.rule(x, RIGHT, y + 11)
    y += 40
    for label, value in sheet.totals[:-1]:
        pen.text(340, y, label, color=GREY)
        pen.text(RIGHT, y, value, align="right")
        y += 20
    label, value = sheet.totals[-1]
    pen.text(x, y + 24, label, 12, True, color)
    pen.text(RIGHT, y + 24, value, 19, True, color, "right")
    pen.text(x, 772, sheet.note, 9, color=GREY)


def draw_letterhead(pen: Pen, brand: Brand, sheet: Sheet) -> None:
    color, center = HexColor(brand.colour), WIDTH / 2
    pen.logo(brand, center - 27, 34, 54)
    pen.text(center, 114, sheet.supplier, 23, True, color, "center")
    pen.text(center, 131, brand.address, 10, color=GREY, align="center")
    if sheet.tax_id:
        pen.inline(center, 147, sheet.tax_id, 10, center=True)
    pen.rule(LEFT, RIGHT, 160, color, 1.4)
    pen.rule(LEFT, RIGHT, 163, color, 0.5)
    pen.text(center, 196, sheet.title, 20, align="center")
    for i, pair in enumerate(sheet.details):
        pen.inline(LEFT if i % 2 == 0 else 330, 230 + 20 * (i // 2), pair, 11)
    pen.inline(LEFT, 270, sheet.customer, 11)
    y = 312
    pen.rule(LEFT, RIGHT, y - 16, INK, 1)
    pen.row(LEFT + 6, RIGHT - 6, y, sheet.headers, 10.5, True)
    pen.rule(LEFT, RIGHT, y + 8, INK, 0.5)
    for row in sheet.rows:
        y += 25
        pen.row(LEFT + 6, RIGHT - 6, y, row, 10.5)
    pen.rule(LEFT, RIGHT, y + 12, INK, 1)
    y += 36
    for label, value in sheet.totals[:-1]:
        pen.text(330, y, label, 10.5)
        pen.text(RIGHT - 6, y, value, 10.5, align="right")
        y += 19
    label, value = sheet.totals[-1]
    pen.text(330, y + 8, label, 13, True, color)
    pen.text(RIGHT - 6, y + 8, value, 13, True, color, "right")
    pen.rule(330, RIGHT, y + 17, color, 0.6)
    pen.rule(330, RIGHT, y + 20, color, 0.6)
    if sheet.account:
        pen.inline(LEFT, y + 56, sheet.account, 11.5)
    pen.text(center, 770, sheet.note, 11, color=GREY, align="center")


def draw_form(pen: Pen, brand: Brand, sheet: Sheet) -> None:
    color = HexColor(brand.colour)
    pen.box(LEFT, 40, RIGHT - LEFT, 84, stroke=color, line=1.2)
    pen.text(LEFT + 12, 64, sheet.supplier, 14, True, color)
    pen.text(LEFT + 12, 82, brand.address, 9, color=GREY)
    if sheet.tax_id:
        pen.inline(LEFT + 12, 102, sheet.tax_id)
    pen.text(472, 90, sheet.title, 15 if len(sheet.title) > 6 else 24, True, align="right")
    pen.logo(brand, 482, 54, 54)
    width = (RIGHT - LEFT) / len(sheet.details)
    for i, pair in enumerate(sheet.details):
        pen.box(LEFT + width * i, 136, width, 42, stroke=color)
        pen.stacked(LEFT + width * i + 8, 151, pair, 12 if i == 0 else 10)
    pen.box(LEFT, 178, RIGHT - LEFT, 42, stroke=color)
    pen.stacked(LEFT + 8, 193, sheet.customer)
    if sheet.account:
        pen.stacked(330, 193, sheet.account)
    lines = 7
    pen.box(LEFT, 236, RIGHT - LEFT, 24, color)
    pen.box(LEFT, 236, RIGHT - LEFT, 24 * (lines + 1), stroke=color)
    pen.row(LEFT + 8, RIGHT - 8, 252, sheet.headers, 9, True, white)
    for i in range(1, lines):
        pen.rule(LEFT, RIGHT, 260 + 24 * i, RULE, 0.6)
    for i, row in enumerate(sheet.rows):
        pen.row(LEFT + 8, RIGHT - 8, 276 + 24 * i, row, 9)
    y = 236 + 24 * (lines + 1)
    for label, value in sheet.totals:
        strong = label == sheet.totals[-1][0]
        pen.text(320, y + 20, label, 11 if strong else 10, strong)
        pen.text(RIGHT - 8, y + 20, value, 13 if strong else 10, strong, align="right")
        y += 24
    pen.rule(310, RIGHT, y + 7, color, 1.2)
    pen.text(LEFT, 772, sheet.note, 8.5, color=GREY)


def draw_modern(pen: Pen, brand: Brand, sheet: Sheet) -> None:
    color = HexColor(brand.colour)
    pen.logo(brand, RIGHT - 66, 44, 66)
    pen.text(LEFT, 76, sheet.title, 32, True, color)
    pen.text(LEFT, 112, sheet.supplier, 14, True)
    pen.text(LEFT, 129, brand.address, 9, color=GREY)
    if sheet.tax_id:
        pen.inline(LEFT, 145, sheet.tax_id)
    label, value = sheet.totals[-1]
    pen.box(LEFT, 172, 232, 92, PALE, radius=10)
    pen.text(LEFT + 18, 198, label, 9.5, color=GREY)
    pen.text(LEFT + 18, 236, value, 27, True, color)
    for i, pair in enumerate(sheet.details):
        pen.stacked(318 + 122 * (i % 2), 186 + 46 * (i // 2), pair, 10.5)
    pen.stacked(LEFT, 292, sheet.customer, 11)
    if sheet.account:
        pen.stacked(318, 292, sheet.account, 11)
    y = 350
    pen.row(LEFT, RIGHT, y, sheet.headers, 8.5, color=GREY)
    for row in sheet.rows:
        y += 30
        pen.rule(LEFT, RIGHT, y - 18, RULE, 0.6)
        pen.row(LEFT, RIGHT, y, row, 10)
    pen.rule(LEFT, RIGHT, y + 13, color, 1.6)
    y += 38
    for label, value in sheet.totals:
        strong = label == sheet.totals[-1][0]
        pen.text(318, y, label, bold=strong, color=INK if strong else GREY)
        pen.text(RIGHT, y, value, bold=strong, align="right")
        y += 20
    pen.text(LEFT, 772, sheet.note, 9, color=GREY)


LAYOUTS: dict[str, tuple[str, Callable[[Pen, Brand, Sheet], None]]] = {
    "classic": ("Helvetica", draw_classic),
    "band": ("Helvetica", draw_band),
    "sidebar": ("Helvetica", draw_sidebar),
    "letterhead": ("Times", draw_letterhead),
    "form": ("Courier", draw_form),
    "modern": ("Helvetica", draw_modern),
}


# Files


def new_canvas(buffer: io.BytesIO) -> Canvas:
    """Every document has the same metadata, and its date is always January 1, 2000."""
    canvas = Canvas(buffer, pagesize=A4, pageCompression=1, invariant=True)
    canvas.setTitle(FOOTER)
    return canvas


def draw_sheet(sheet: Sheet, brand: Brand) -> tuple[bytes, Page]:
    """Draw a page and prove that each of its texts can be read."""
    buffer = io.BytesIO()
    canvas = new_canvas(buffer)
    family, draw = LAYOUTS[brand.layout]
    pen = Pen(canvas, family)
    draw(pen, brand, sheet)
    pen.footer(sheet.footer, x=362 if brand.layout == "sidebar" else WIDTH / 2)
    canvas.save()
    pdf = buffer.getvalue()
    (page,) = check_pdf(pdf, sheet.groups())
    return pdf, page


# The bank statement

FIRST_ROWS, NEXT_ROWS, ROW = 18, 24, 23
BANK_COLOUR = HexColor("#12355b")
COLUMNS = ("Operation", "Date", "Description", "Account", "Amount", "Balance")
STOPS = (40, 96, 160, 322, 478, 555)


def _bank_logo(pen: Pen, x: float, y: float, size: float) -> None:
    """A moon over the hills."""
    canvas = pen.canvas
    canvas.saveState()
    canvas.translate(x, HEIGHT - y - size)
    canvas.scale(size / 100, size / 100)
    canvas.setFillColor(white)
    canvas.roundRect(0, 0, 100, 100, 22, stroke=0, fill=1)
    canvas.setFillColor(HexColor("#d99a2b"))
    canvas.circle(64, 66, 15, stroke=0, fill=1)
    for color, points in (
        ("#5b8db8", (10, 24, 36, 62, 66, 24)),
        ("#12355b", (30, 16, 62, 48, 90, 16)),
    ):
        path = canvas.beginPath()
        path.moveTo(*points[:2])
        path.lineTo(*points[2:4])
        path.lineTo(*points[4:])
        path.close()
        canvas.setFillColor(HexColor(color))
        canvas.drawPath(path, stroke=0, fill=1)
    canvas.setFillColor(HexColor("#12355b"))
    canvas.rect(10, 16, 80, 9, stroke=0, fill=1)
    canvas.restoreState()


def _bank_cells(pen: Pen, y: float, cells: Sequence[str], bold=False, color=INK) -> None:
    for i, (x, cell) in enumerate(zip(STOPS, cells, strict=True)):
        pen.text(x, y, cell, 8.5, bold, color, "right" if i > 3 else "left")


def _movement_cells(movement: Movement, words: Words) -> tuple[str, ...]:
    return (
        movement.operation_number,
        words.short_date(movement.date),
        words.movement(movement.description),
        movement.account,
        signed(movement.amount),
        plain(movement.balance),
    )


def draw_statement(case: Case, language: str = "en") -> bytes:
    """The bank statement. The balance goes from the end of each page to the start of the next."""
    words = WORDS[language]
    say, footer = words.say, words.say(FOOTER)
    rows = list(case.bank)
    parts = [rows[:FIRST_ROWS]]
    parts += [rows[i : i + NEXT_ROWS] for i in range(FIRST_ROWS, len(rows), NEXT_ROWS)]
    closing = rows[-1].balance if rows else case.opening_balance
    period = say("{} to {}").format(*map(words.long_date, (case.first_day, case.statement_end)))
    summary = (
        (say("Account holder"), case.company),
        (say("Account number"), case.company_account),
        (say("Period"), period),
        (say("Opening balance"), plain(case.opening_balance)),
        (say("Closing balance"), plain(closing)),
    )
    buffer = io.BytesIO()
    canvas = new_canvas(buffer)
    pen = Pen(canvas)
    expected: list[tuple[str, ...]] = [(BANK,), *summary]
    balance = case.opening_balance
    for number, part in enumerate(parts, 1):
        pen.box(0, 0, WIDTH, 84, BANK_COLOUR)
        _bank_logo(pen, 40, 20, 44)
        pen.text(98, 42, BANK, 18, True, white)
        pen.text(98, 58, say("Business account"), 9, color=white)
        pen.text(555, 40, say("Account statement"), 13, True, white, "right")
        page_number = say("Page {} of {}").format(number, len(parts))
        pen.text(555, 58, page_number, 9, color=white, align="right")
        if number == 1:
            for i, pair in enumerate(summary):
                pen.stacked((40, 230, 390)[i % 3], 112 + 40 * (i // 3), pair, 9.5)
            pen.text(390, 167, say("All amounts are in US dollars (USD)"), 8.5, color=GREY)
            y = 204
        else:
            pen.text(40, 108, f"{case.company}, {case.company_account}", 8.5, color=GREY)
            pen.text(555, 108, say("US dollars (USD)"), 8.5, color=GREY, align="right")
            y = 138
        pen.box(32, y - 15, 531, 23, PALE)
        _bank_cells(pen, y, tuple(map(say, COLUMNS)), True, BANK_COLOUR)
        y += ROW
        before = say("Opening balance" if number == 1 else "Balance brought forward")
        start = (before, plain(balance))
        end = say("Closing balance" if number == len(parts) else "Balance carried forward")
        balance = part[-1].balance if part else balance
        for label, amount, gap in ((*start, 0), (end, plain(balance), ROW * (len(part) + 1))):
            pen.text(160, y + gap, label, 8.5, True)
            pen.text(555, y + gap, amount, 8.5, True, align="right")
            expected.append((label, amount))
        for movement in part:
            pen.rule(32, 563, y + 8, RULE, 0.5)
            y += ROW
            cells = _movement_cells(movement, words)
            _bank_cells(pen, y, cells)
            expected.append(cells)
        pen.rule(32, 563, y + 8, BANK_COLOUR, 1)
        pen.footer(footer)
        canvas.showPage()
    canvas.save()
    pdf = buffer.getvalue()
    pages = check_pdf(pdf, expected)
    for page in pages:
        if footer not in [text for text, _ in page.texts]:
            raise Unreadable(f"{footer!r} is missing in a page")
    return pdf


def draw_case(case: Case, rng: Rng, language: str = "en") -> dict[str, bytes]:
    """Return the PDF files of the case. About one of every four invoices is scanned."""
    stamp = WORDS[language].say("RECEIVED")
    count = len(case.invoices)
    scanned = set(rng.sample(range(count), (count + 2) // 4))
    files = {}
    for i, invoice in enumerate(case.invoices):
        brand = brand_of(invoice.supplier_name)
        pdf, page = draw_sheet(
            sheet_of(invoice, case.company, STYLES[brand.layout], language), brand
        )
        if i in scanned:
            pdf = scan(pdf, page, rng, new_canvas, stamp)
        files[invoice_pdf(i + 1)] = pdf
    for i, note in enumerate(case.credit_notes, 1):
        brand = brand_of(note.supplier_name)
        sheet = sheet_of(note, case.company, STYLES[brand.layout], language)
        files[credit_note_pdf(i)], _ = draw_sheet(sheet, brand)
    files[BANK_PDF] = draw_statement(case, language)
    return files
