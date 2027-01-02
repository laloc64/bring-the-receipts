"""Each PDF file: everything in it can be seen and read."""

import io
import re
import shutil
import subprocess
from collections import Counter
from dataclasses import replace
from datetime import date
from decimal import Decimal as D

import pytest

from bring_the_receipts import spanish
from bring_the_receipts.generator import generate
from bring_the_receipts.models import CreditNote, Invoice, Line, Size
from bring_the_receipts.names import CATALOGS, COMPANIES, SUPPLIERS
from bring_the_receipts.rng import Rng

pytest.importorskip("reportlab")
pytest.importorskip("pypdfium2")
Image = pytest.importorskip("PIL.Image")

import pypdfium2  # noqa: E402
from reportlab.lib.colors import white  # noqa: E402

from bring_the_receipts import pdf, scan  # noqa: E402
from bring_the_receipts.brands import BRANDS, LOGOS, brand_of, draw_logo  # noqa: E402
from bring_the_receipts.pdf_check import Page, Unreadable, check_pdf, render  # noqa: E402

LAYOUTS = list(pdf.STYLES)


def brand_with(layout):
    return next(brand for brand in BRANDS.values() if brand.layout == layout)


def invoice(**changes):
    made = Invoice(
        number="AP-1207",
        order_number="PO-4518",
        supplier_name="Quillfeather Paper",
        supplier_tax_id="FAKE-TAX-1111",
        issue_date=date(2026, 3, 4),
        due_date=date(2026, 5, 3),
        bank_account="FAKE-0000-2222",
        lines=(Line("Flyers, 1,000 copies", 10, D("120.00"), D("1200.00")),),
        subtotal=D("1200.00"),
        tax_rate_pct=D("7.5"),
        tax=D("90.00"),
        total=D("1290.00"),
    )
    return replace(made, **changes)


def longest_invoice(say=str):
    """The longest supplier, with one more letter as a false one could have, and three lines."""
    texts = [text for lines in CATALOGS.values() for text, _, _ in lines]
    longest = sorted(texts, key=lambda text: len(say(text)))[-3:]
    lines = [Line(text, 12, D("284.00"), D("3408.00")) for text in longest]
    name = max((name for name, _ in SUPPLIERS), key=len)
    return invoice(
        number="WWW-9999",
        supplier_name=name[:3] + "w" + name[3:],
        issue_date=date(2026, 9, 24),
        due_date=date(2026, 11, 23),
        lines=tuple(lines),
        subtotal=D("10224.00"),
        tax=D("766.80"),
        total=D("10990.80"),
    )


def draw(document, layout, company="Marrowby Kitchens Ltd", language="en"):
    sheet = pdf.sheet_of(document, company, pdf.STYLES[layout], language)
    return pdf.draw_sheet(sheet, brand_with(layout))


def texts_of(content):
    with pypdfium2.PdfDocument(content) as document:
        return [page.get_textpage().get_text_range() for page in document]


# What the documents say


@pytest.mark.parametrize(
    ("layout", "pairs"),
    [
        (
            "classic",
            "Invoice no.|AP-1207 PO|PO-4518 Invoice date|4 March 2026 Due date|3 May 2026 "
            "Bill to|Marrowby Kitchens Ltd Tax ID|FAKE-TAX-1111 Bank account|FAKE-0000-2222 "
            "Subtotal|$1,200.00 Tax (7.5%)|$90.00 Total (USD)|$1,290.00",
        ),
        (
            "band",
            "Invoice number|AP-1207 Your order|PO-4518 Issued|March 4, 2026 Pay by|May 3, 2026 "
            "Invoice to|Marrowby Kitchens Ltd Tax reg.|FAKE-TAX-1111 "
            "Pay into account|FAKE-0000-2222 Net amount|$1,200.00 Sales tax (7.5%)|$90.00 "
            "Total due (USD)|$1,290.00",
        ),
        (
            "sidebar",
            "Bill no.|AP-1207 Order ref.|PO-4518 Bill date|4 Mar 2026 Payment due|3 May 2026 "
            "Billed to|Marrowby Kitchens Ltd Tax number|FAKE-TAX-1111 "
            "Account to pay|FAKE-0000-2222 Sum of items|1,200.00 Tax (7.5%)|90.00 "
            "Amount to pay (USD)|1,290.00",
        ),
        (
            "letterhead",
            "Invoice No.|AP-1207 Purchase order|PO-4518 Date of issue|4 March 2026 "
            "Due on|3 May 2026 Charged to|Marrowby Kitchens Ltd Tax registration|FAKE-TAX-1111 "
            "Payable to account|FAKE-0000-2222 Subtotal|1,200.00 Sales tax (7.5%)|90.00 "
            "Total, US dollars|1,290.00",
        ),
        (
            "form",
            "Bill no.|AP-1207 Customer PO|PO-4518 Bill date|2026-03-04 Pay by|2026-05-03 "
            "Customer|Marrowby Kitchens Ltd Supplier tax no.|FAKE-TAX-1111 "
            "Remit to account|FAKE-0000-2222 Net|1,200.00 Tax (7.5%)|90.00 Total USD|1,290.00",
        ),
        (
            "modern",
            "Invoice #|AP-1207 PO number|PO-4518 Issued on|March 4, 2026 Due by|May 3, 2026 "
            "For|Marrowby Kitchens Ltd Tax ID|FAKE-TAX-1111 Send payment to|FAKE-0000-2222 "
            "Items|$1,200.00 Tax (7.5%)|$90.00 Total in USD|$1,290.00",
        ),
    ],
)
def test_each_value_is_next_to_its_label(layout, pairs):
    content, page = draw(invoice(), layout)
    words = [text for text, _ in page.texts]
    together = [f"{a}|{b}" for a, b in zip(words, words[1:], strict=False)]
    for pair in together:
        pairs = pairs.replace(pair, "")
    assert not pairs.strip()
    row = words.index("Flyers, 1,000 copies")
    assert [word.strip("$") for word in words[row + 1 : row + 4]] == ["10", "120.00", "1,200.00"]
    assert "Quillfeather Paper" in words
    assert words[-1] == "Fictional document"


def test_the_six_layouts_are_different():
    assert len(LAYOUTS) == 6 and set(LAYOUTS) == set(pdf.LAYOUTS)
    for name in ("number", "order", "due", "total"):
        assert len({getattr(style, name) for style in pdf.STYLES.values()}) >= 4


def test_no_date_or_amount_can_be_read_in_two_ways():
    month = "|".join(pdf.MONTHS) + "|" + "|".join(name[:3] for name in pdf.MONTHS)
    clear = rf"\d{{1,2}} ({month}) \d{{4}}|({month}) \d{{1,2}}, \d{{4}}|\d{{4}}-\d\d-\d\d"
    for style in pdf.STYLES.values():
        days = {style.date(date(2026, m, d)) for m in range(1, 13) for d in range(1, 29)}
        assert len(days) == 12 * 28
        assert all(re.fullmatch(clear, day) for day in days)
        amounts = [style.money(D(text)) for text in ("0.05", "75.00", "1234.50", "1234567.89")]
        assert [a.strip("$") for a in amounts] == ["0.05", "75.00", "1,234.50", "1,234,567.89"]
    assert [pdf.signed(D(a)) for a in ("-1320.00", "45.10")] == ["-1,320.00", "+45.10"]


# Everything can be seen


LONGEST_NOTE = CreditNote(
    "CN-001", longest_invoice().supplier_name, "WWW-9999", date(2026, 9, 28),
    "Part of the order was cancelled", D("10224.00"), D("766.80"), D("10990.80"),
)  # fmt: skip


@pytest.mark.parametrize("layout", LAYOUTS)
def test_the_longest_texts_fit(layout):
    company = max(COMPANIES, key=len)
    content, page = draw(longest_invoice(), layout, company)
    assert len(page.texts) > 30
    draw(LONGEST_NOTE, layout, company)
    for seed in range(4):
        scanned = scan.scan(content, page, Rng(layout, seed), pdf.new_canvas)
        assert len(scanned) < 400_000
        assert not "".join(texts_of(scanned)).strip()


def drawn(paint):
    buffer = io.BytesIO()
    canvas = pdf.new_canvas(buffer)
    pen = pdf.Pen(canvas)
    paint(pen)
    canvas.save()
    return buffer.getvalue()


@pytest.mark.parametrize(
    ("paint", "message"),
    [
        (lambda p: p.text(104, 101, "other"), "touches"),
        (lambda p: p.text(100, 100, "$1,320.00"), "touches|without letters"),
        (lambda p: p.text(-200, 300, "outside"), "outside the page"),
        (lambda p: p.text(560, 300, "half outside"), "outside the page"),
        (lambda p: p.text(300, 838, "at the edge"), "outside the page"),
        (lambda p: p.text(100, 300, "white", color=white), "background"),
        (lambda p: p.box(90, 80, 200, 40, white), "a drawing touches"),
        (lambda p: p.box(140, 80, 200, 40, white), "a drawing touches"),
        (lambda p: p.rule(90, 300, 97), "a drawing touches"),
    ],
)
def test_a_text_that_cannot_be_seen_is_noticed(paint, message):
    def whole(pen):
        pen.text(100, 100, "$1,320.00")
        paint(pen)

    good = drawn(lambda pen: pen.text(100, 100, "$1,320.00"))
    check_pdf(good, [("$1,320.00",)])
    bad = drawn(whole)
    assert "$1,320.00" in texts_of(bad)[0]  # Reading the file finds it anyway
    with pytest.raises(Unreadable, match=message):
        check_pdf(bad, [("$1,320.00",)])


def test_a_value_with_the_wrong_label_is_noticed():
    def paint(pen):
        for i, text in enumerate(("Issued", "2026-03-04", "Pay by", "2026-05-03")):
            pen.text(100, 100 + 20 * i, text)

    content = drawn(paint)
    check_pdf(content, [("Issued", "2026-03-04"), ("Pay by", "2026-05-03")])
    for wrong in (("Pay by", "2026-03-04"), ("2026-05-04",)):
        with pytest.raises(Unreadable, match="missing"):
            check_pdf(content, [wrong])


@pytest.mark.parametrize("layout", LAYOUTS)
def test_the_marks_never_touch_a_text(layout):
    _, page = draw(longest_invoice(), layout)
    taken = [box for _, box in page.texts]
    blank = Image.new("RGB", (1654, 2339), "white")
    black = {size: Image.new("RGB", [round(s * 200 / 72) for s in size]) for size in
             (scan.STAMP_SIZE, scan.STAIN_SIZE)}  # fmt: skip
    for seed in range(10):
        for size, mark in black.items():
            place = scan._find_place(size, taken, page, Rng(seed))
            assert place, "there is no room"
            scan.add_marks(blank, [(mark, place)], page)
    left, _, _, top = taken[0]
    with pytest.raises(Unreadable, match="a mark touches"):
        scan.add_marks(blank, [(black[scan.STAMP_SIZE], (left - 20, 0, 0, top + 10))], page)


def test_the_scanner_does_not_cut_a_text():
    page = Page(595, 842, (("corner", (20, 20, 60, 30)),))
    scan._check_turn(page, 1.5)
    with pytest.raises(Unreadable, match="cut"):
        scan._check_turn(page, 8)


def test_a_scan_that_is_too_big_is_noticed():
    noise = Image.frombytes("RGB", (600, 600), Rng(1).bytes(600 * 600 * 3))
    with pytest.raises(Unreadable, match="too big"):
        scan._to_jpeg(noise, 20_000)


@pytest.mark.skipif(not shutil.which("tesseract"), reason="Tesseract is not installed")
@pytest.mark.parametrize("layout", LAYOUTS)
def test_ocr_reads_the_scanned_invoices(tmp_path, layout):
    content, page = draw(replace(longest_invoice(), number="FHR-4827"), layout)
    scanned = scan.scan(content, page, Rng("ocr", layout), pdf.new_canvas)
    render(scanned, 0, 300).save(tmp_path / "page.png")
    command = ["tesseract", "page.png", "-", "--psm", "11"]
    text = subprocess.run(command, cwd=tmp_path, capture_output=True, check=True).stdout.decode()
    assert "FHR-4827" in text
    assert "10,990.80" in text


# In Spanish


@pytest.mark.parametrize("layout", LAYOUTS)
def test_the_same_invoice_in_spanish(layout):
    """Every label and item changes, the dates are short, and the data is the same."""
    made, style = invoice(), pdf.STYLES[layout]
    english, other = (pdf.sheet_of(made, "Us Ltd", style, language) for language in ("en", "es"))
    dates = {style.date(day): spanish.short_date(day) for day in (made.issue_date, made.due_date)}
    pairs = zip(english.groups()[3:], other.groups()[3:], strict=True)
    for (label, *values), (translated, *same) in pairs:
        assert translated == spanish.say(label)
        assert same in (
            [dates.get(value, value) for value in values],
            [spanish.say(value) for value in values if value in spanish.TEXTS],
        )
    assert (other.title, other.footer) == (spanish.say(english.title), "Documento ficticio")
    assert dates[style.date(made.due_date)] == "3 may 2026"


@pytest.mark.parametrize("layout", LAYOUTS)
def test_the_longest_texts_fit_in_spanish(layout):
    company = max(COMPANIES, key=len)
    for document in (longest_invoice(spanish.say), LONGEST_NOTE):
        _, page = draw(document, layout, company, "es")
        assert len(page.texts) > 15


def test_everything_has_its_text_in_spanish():
    for lines in CATALOGS.values():
        for text, _, _ in lines:
            assert spanish.say(text) != text
    assert spanish.say("Sales tax (7.5%)") == "Impuesto (7.5 %)"
    with pytest.raises(KeyError):
        spanish.say("Something new")
    for seed in range(40):
        for movement in generate(str(seed), Size.SMALL, "small-0").case.bank:
            assert spanish.movement(movement.description) != movement.description


# The brands


def test_every_supplier_has_its_brand():
    assert set(BRANDS) == {name for name, _ in SUPPLIERS}
    assert set(LOGOS) == set(CATALOGS)
    assert set(Counter(brand.layout for brand in BRANDS.values())) == set(LAYOUTS)
    assert len({brand.colour for brand in BRANDS.values()}) == len(BRANDS)
    for name, brand in BRANDS.items():
        red, green, blue = (int(brand.colour[i : i + 2], 16) for i in (1, 3, 5))
        assert 299 * red + 587 * green + 114 * blue < 130_000, name  # White can be read on it


def test_a_logo_is_only_a_drawing():
    for brand in BRANDS.values():
        content = drawn(lambda pen, b=brand: draw_logo(pen.canvas, b, 100, 100, 80))
        assert texts_of(content) == [""]
        assert render(content, 0, 72).convert("L").getextrema()[0] < 130


def test_a_false_supplier_copies_the_brand_of_the_real_one():
    found = 0
    for seed in range(40):
        made = generate(str(seed), Size.SMALL, "small-0")
        names = {supplier.id: supplier.name for supplier in made.case.suppliers}
        invoices = {i.number: i for i in made.case.invoices}
        for error in made.answers.errors:
            if error.type == "lookalike_supplier":
                ids = {ref.kind: ref.id for ref in error.proof}
                false = invoices[ids["invoice"]].supplier_name
                assert false not in BRANDS
                assert brand_of(false) is BRANDS[names[ids["supplier"]]]
                found += 1
    assert found > 5
