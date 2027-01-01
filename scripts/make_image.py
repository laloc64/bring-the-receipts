"""Create docs/invoices.jpg: six invoices of a practice case, one of each layout.

Run ``python scripts/make_image.py``. The case is only in memory: it saves nothing else.
"""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

from bring_the_receipts.brands import brand_of
from bring_the_receipts.documents import invoice_pdf
from bring_the_receipts.generator import generate
from bring_the_receipts.models import Size
from bring_the_receipts.pdf import LAYOUTS, draw_case
from bring_the_receipts.pdf_check import render
from bring_the_receipts.rng import Rng

SEED = "readme"
# The invoices of that case, one of each layout. The third and the fourth are scanned.
CHOSEN = (27, 19, 34, 4, 43, 11)
WIDTH, HEIGHT, GAP = 595, 842, 36


def main() -> None:
    case = generate(SEED, Size.LARGE, "large-0").case
    files = draw_case(case, Rng("pdf", SEED))
    layouts = {brand_of(case.invoices[i - 1].supplier_name).layout for i in CHOSEN}
    assert layouts == set(LAYOUTS), "choose one invoice of each layout"
    size = (3 * WIDTH + 4 * GAP, 2 * HEIGHT + 3 * GAP)
    board = Image.new("RGB", size, "#dfe4ea")
    shadow = Image.new("L", size, 0)
    places = [
        (GAP + i % 3 * (WIDTH + GAP), GAP + i // 3 * (HEIGHT + GAP)) for i in range(len(CHOSEN))
    ]
    for x, y in places:
        ImageDraw.Draw(shadow).rectangle((x + 2, y + 6, x + WIDTH + 2, y + HEIGHT + 6), fill=90)
    board.paste("#4a5568", mask=shadow.filter(ImageFilter.GaussianBlur(9)))
    for place, number in zip(places, CHOSEN, strict=True):
        page = render(files[invoice_pdf(number)], 0, 144)
        board.paste(page.resize((WIDTH, HEIGHT), Image.Resampling.LANCZOS), place)
    path = Path(__file__).parents[1] / "docs" / "invoices.jpg"
    path.parent.mkdir(exist_ok=True)
    board.save(path, quality=88, subsampling=0, optimize=True)
    print(f"{path.name}: {path.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
