"""Each error can be proved, and each trap explained, with documents written here by hand."""

from dataclasses import replace
from datetime import date
from decimal import Decimal as D

import pytest

from bring_the_receipts.documents import read_case, write_case
from bring_the_receipts.models import (
    Case,
    CreditNote,
    Error,
    ErrorType,
    Invoice,
    Line,
    Movement,
    NoInvoiceNeeded,
    Ref,
    Size,
    Supplier,
    Trap,
    TrapType,
)
from bring_the_receipts.reviewer import has_swapped_digits, name_distance, review

PAPER = Supplier("S01", "Acorn Paper", "FAKE-TAX-1", "FAKE-0000-0001", "a@acorn.example")
TOOLS = Supplier("S02", "Birchwood Tools", "FAKE-TAX-2", "FAKE-0000-0002", "b@birch.example")
SHOP, STAFF = "FAKE-0000-0008", "FAKE-0000-0009"
UNKNOWN = "FAKE-0000-0666"


def day(text):
    return date.fromisoformat(f"2026-{text}")


def invoice(number, issued="03-05", due="03-20", supplier=PAPER, **changes):
    """1,200.00 plus 10% of tax: a total of 1,320.00."""
    made = Invoice(
        number=number,
        order_number=f"PO-{number}",
        supplier_name=supplier.name,
        supplier_tax_id=supplier.tax_id,
        issue_date=day(issued),
        due_date=day(due),
        bank_account=supplier.bank_account,
        lines=(Line("Paper", 100, D("12.00"), D("1200.00")),),
        subtotal=D("1200.00"),
        tax_rate_pct=D("10"),
        tax=D("120.00"),
        total=D("1320.00"),
    )
    return replace(made, **changes)


def moved(when, text, amount, account=PAPER.bank_account):
    """``check`` gives it an operation number."""
    return Movement("", day(when), text, account, D(amount), D("0.00"))


def case_of(invoices, bank, credit_notes=()):
    """A case of March 2026 whose bank statement ends on April 20."""
    case = Case(
        id="small-00000000",
        generator_version=1,
        size=Size.SMALL,
        sealed=True,
        seed=None,
        company="Test Ltd",
        company_account="FAKE-0000-0000",
        currency="USD",
        first_day=day("03-01"),
        last_day=day("03-31"),
        statement_end=day("04-20"),
        opening_balance=D("9000.00"),
        no_invoice_needed=(
            NoInvoiceNeeded("CARD SALES", SHOP, "Sales"),
            NoInvoiceNeeded("PAYROLL", STAFF, "Wages"),
        ),
        suppliers=(PAPER, TOOLS),
        invoices=tuple(invoices),
        credit_notes=tuple(credit_notes),
        # From OP-101, so that citing the row by mistake is noticed.
        bank=tuple(replace(m, operation_number=f"OP-{i}") for i, m in enumerate(bank, 101)),
    )
    # Through the files, as the player gets them.
    return read_case(write_case(case))


def check(*documents):
    findings = review(case_of(*documents))
    return set(findings.errors), set(findings.traps)


def refs(*texts):
    """Turn "bank:OP-101" into a reference to the first movement of the bank."""
    return frozenset(Ref(*text.split(":")) for text in texts)


def error(kind, proof, point_at, amount):
    return Error(kind, refs(*proof), refs(*point_at), D(amount))


def test_a_case_without_errors():
    bank = [
        moved("03-02", "CARD SALES 1234", "5000.00", SHOP),
        moved("03-10", "TRF ACORN PAPER", "-1320.00"),
        moved("03-31", "PAYROLL 2026-03", "-3000.00", STAFF),
    ]
    assert check([invoice("AP-1")], bank) == (set(), set())


# Errors


@pytest.mark.parametrize("texts", [("TRF INV AP-1", "ONLINE PMT 1"), ("ONLINE PMT 1", "TRF ACORN")])
def test_duplicate_payment(texts):
    bank = [moved("03-10", texts[0], "-1320.00"), moved("04-02", texts[1], "-1320.00")]
    proof = ["invoice:AP-1", "bank:OP-101", "bank:OP-102"]
    expected = error(ErrorType.DUPLICATE_PAYMENT, proof, proof, "1320.00")
    assert check([invoice("AP-1")], bank) == ({expected}, set())
    assert expected.also_accepted == (ErrorType.PAYMENT_WITHOUT_INVOICE,)


def two_equal_invoices(first_order, second_order):
    return [
        invoice("AP-1", order_number=first_order),
        invoice("AP-2", order_number=second_order, issued="03-09", due="03-24"),
    ]


def two_equal_payments(first_text="ONLINE PMT 1", second_text="ONLINE PMT 2"):
    return [moved("03-12", first_text, "-1320.00"), moved("03-13", second_text, "-1320.00")]


@pytest.mark.parametrize(
    "texts", [("ONLINE PMT 1", "ONLINE PMT 2"), ("TRF INV AP-2", "TRF ACORN PAPER")]
)
def test_duplicate_invoice(texts):
    proof = ["invoice:AP-1", "invoice:AP-2", "bank:OP-101", "bank:OP-102"]
    expected = error(ErrorType.DUPLICATE_INVOICE, proof, proof, "1320.00")
    found = check(two_equal_invoices("PO-7", "PO-7"), two_equal_payments(*texts))
    assert found == ({expected}, set())
    assert expected.also_accepted == (ErrorType.DUPLICATE_PAYMENT,)


@pytest.mark.parametrize(("paid", "difference"), [("-1400.00", "80.00"), ("-1250.50", "69.50")])
def test_wrong_amount(paid, difference):
    both = ["invoice:AP-1", "bank:OP-101"]
    found = check([invoice("AP-1")], [moved("03-10", "TRF INV AP-1", paid)])
    assert found == ({error(ErrorType.WRONG_AMOUNT, both, both, difference)}, set())


def test_swapped_digits():
    both = ["invoice:AP-1", "bank:OP-101"]
    expected = error(ErrorType.SWAPPED_DIGITS, both, both, "90.00")
    found = check([invoice("AP-1")], [moved("03-10", "TRF INV AP-1", "-1230.00")])
    assert found == ({expected}, set())
    assert expected.also_accepted == (ErrorType.WRONG_AMOUNT,)


@pytest.mark.parametrize(
    ("text", "account"),
    [("TRF ACORN PAPER", PAPER.bank_account), ("TRF GREY ADVISORY", UNKNOWN)],
)
def test_payment_without_invoice(text, account):
    bank = [moved("03-10", "TRF ACORN PAPER", "-1320.00"), moved("03-12", text, "-777.00", account)]
    expected = error(ErrorType.PAYMENT_WITHOUT_INVOICE, ["bank:OP-102"], ["bank:OP-102"], "777.00")
    assert check([invoice("AP-1")], bank) == ({expected}, set())


@pytest.mark.parametrize(("text", "account"), [("PAYROLL 2026-03", UNKNOWN), ("CONSULTING", STAFF)])
def test_wages_need_both_the_text_and_the_account(text, account):
    errors, _ = check([], [moved("03-31", text, "-3000.00", account)])
    assert {found.type for found in errors} == {ErrorType.PAYMENT_WITHOUT_INVOICE}


def test_unpaid_invoice():
    expected = error(ErrorType.UNPAID_INVOICE, ["invoice:AP-1"], ["invoice:AP-1"], "1320.00")
    assert check([invoice("AP-1", due="04-20")], []) == ({expected}, set())


@pytest.mark.parametrize("printed", [PAPER.bank_account, UNKNOWN])
@pytest.mark.parametrize("text", ["TRF INV AP-1", "TRF ACORN PAPER"])
def test_different_bank_account(printed, text):
    found = check(
        [invoice("AP-1", bank_account=printed)], [moved("03-10", text, "-1320.00", UNKNOWN)]
    )
    proof = ["invoice:AP-1", "bank:OP-101", "supplier:S01"]
    expected = error(ErrorType.DIFFERENT_BANK_ACCOUNT, proof, proof[:2], "1320.00")
    assert found == ({expected}, set())


def test_lookalike_supplier():
    false = invoice(
        "AP-1", supplier_name="Acron Paper", supplier_tax_id="FAKE-TAX-9", bank_account=UNKNOWN
    )
    proof = ["invoice:AP-1", "bank:OP-101", "supplier:S01"]
    expected = error(ErrorType.LOOKALIKE_SUPPLIER, proof, proof[:2], "1320.00")
    found = check([false], [moved("03-10", "TRF ACRON PAPER", "-1320.00", UNKNOWN)])
    assert found == ({expected}, set())
    assert expected.also_accepted == (ErrorType.DIFFERENT_BANK_ACCOUNT,)


def test_wrong_tax():
    wrong = invoice("AP-1", tax=D("96.00"), total=D("1296.00"))
    expected = error(ErrorType.WRONG_TAX, ["invoice:AP-1"], ["invoice:AP-1"], "24.00")
    assert check([wrong], [moved("03-10", "TRF ACORN PAPER", "-1296.00")]) == ({expected}, set())


def test_half_a_cent_of_tax_goes_up():
    lines = (Line("Paper", 1, D("0.25"), D("0.25")),)
    small = {"lines": lines, "subtotal": D("0.25")}
    right = invoice("AP-1", tax=D("0.03"), total=D("0.28"), **small)
    assert check([right], [moved("03-10", "TRF INV AP-1", "-0.28")]) == (set(), set())
    # Half to even, which is how Python rounds if nobody says otherwise.
    wrong = invoice("AP-1", tax=D("0.02"), total=D("0.27"), **small)
    errors, _ = check([wrong], [moved("03-10", "TRF INV AP-1", "-0.27")])
    assert {found.type for found in errors} == {ErrorType.WRONG_TAX}


# Traps


def test_twin_purchases():
    proof = refs("invoice:AP-1", "invoice:AP-2", "bank:OP-101", "bank:OP-102")
    twins, bank = two_equal_invoices("PO-7", "PO-8"), two_equal_payments()
    assert check(twins, bank) == (set(), {Trap(TrapType.TWIN_PURCHASES, proof)})
    # The two orders are the proof. With the same order, or without an invoice, it is an error.
    errors, traps = check(two_equal_invoices("PO-7", "PO-7"), bank)
    assert {found.type for found in errors} == {ErrorType.DUPLICATE_INVOICE} and not traps
    errors, traps = check(twins[:1], bank)
    assert {found.type for found in errors} == {ErrorType.DUPLICATE_PAYMENT} and not traps


@pytest.mark.parametrize("text", ["TRF INV AP-1", "TRF ACORN PAPER"])
@pytest.mark.parametrize("parts", [("-660.00", "-660.00"), ("-396.00", "-924.00")])
def test_split_payment(text, parts):
    bank = [moved("03-10", text, parts[0]), moved("03-18", "ONLINE PMT 2", parts[1])]
    trap = Trap(TrapType.SPLIT_PAYMENT, refs("invoice:AP-1", "bank:OP-101", "bank:OP-102"))
    assert check([invoice("AP-1")], bank) == (set(), {trap})
    # Without the second part, it is an error.
    assert check([invoice("AP-1")], bank[:1])[0]


def test_refund():
    note = CreditNote(
        "CN-001",
        PAPER.name,
        "AP-1",
        day("03-14"),
        "Part of the order was cancelled",
        D("120.00"),
        D("12.00"),
        D("132.00"),
    )
    bank = [
        moved("03-10", "TRF ACORN PAPER", "-1320.00"),
        moved("03-18", "TRF IN ACORN PAPER", "132.00"),
    ]
    proof = refs("invoice:AP-1", "bank:OP-101", "credit_note:CN-001", "bank:OP-102")
    assert check([invoice("AP-1")], bank, [note]) == (set(), {Trap(TrapType.REFUND, proof)})
    # Without the credit note, nothing explains the money.
    assert check([invoice("AP-1")], bank) == (set(), set())


def test_next_month_payment():
    trap = Trap(TrapType.NEXT_MONTH_PAYMENT, refs("invoice:AP-1", "bank:OP-101"))
    bank = [moved("04-14", "TRF ACORN PAPER", "-1320.00")]
    assert check([invoice("AP-1", issued="03-16", due="04-15")], bank) == (set(), {trap})


def test_not_due_yet():
    """The statement ends on April 20: one day decides if it is a trap or an error."""
    part = [moved("03-10", "TRF INV AP-1", "-1250.50")]
    for bank, proof, kind in (
        ([], ["invoice:AP-1"], ErrorType.UNPAID_INVOICE),
        (part, ["invoice:AP-1", "bank:OP-101"], ErrorType.WRONG_AMOUNT),
    ):
        trap = Trap(TrapType.NOT_DUE_YET, refs(*proof))
        assert check([invoice("AP-1", due="04-21")], bank) == (set(), {trap})
        errors, traps = check([invoice("AP-1", due="04-20")], bank)
        assert {found.type for found in errors} == {kind} and not traps


def test_paying_too_much_is_an_error_even_before_the_due_date():
    bank = [moved("03-10", "TRF INV AP-1", "-1400.00")]
    errors, traps = check([invoice("AP-1", due="04-21")], bank)
    assert {found.type for found in errors} == {ErrorType.WRONG_AMOUNT} and not traps


@pytest.mark.parametrize("when", ["03-08", "03-25", "04-14"])
def test_the_day_of_a_payment_is_never_an_error(when):
    """On a Sunday, after the due date, and in the next month after the due date."""
    bank = [moved(when, "TRF ACORN PAPER", "-1320.00")]
    assert check([invoice("AP-1")], bank) == (set(), set())


# Parts


def test_swapped_digits_are_two_neighbours():
    assert has_swapped_digits(D("1230.00"), D("1320.00"))
    assert has_swapped_digits(D("1302.00"), D("1320.00"))
    assert has_swapped_digits(D("1023.00"), D("1320.00")) is False
    assert has_swapped_digits(D("1320.00"), D("1320.00")) is False
    assert has_swapped_digits(D("320.00"), D("1320.00")) is False


def test_name_distance():
    assert name_distance("acorn", "acorn") == 0
    assert name_distance("acorn", "acornn") == 1
    assert name_distance("acorn", "acron") == 2
    assert name_distance("", "abc") == 3
