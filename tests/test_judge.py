"""The judge proves only what is in the answers, and its other replies are not clues."""

from string import Formatter

import pytest
from test_reviewer import PAPER, SHOP, TOOLS, UNKNOWN, D, case_of, day, invoice, moved

from bring_the_receipts.documents import read_case, write_case
from bring_the_receipts.generator import generate
from bring_the_receipts.judge import Judge, Result, phrase
from bring_the_receipts.models import (
    Accusation,
    CreditNote,
    DocumentKind,
    ErrorType,
    Findings,
    Size,
    TrapType,
)
from bring_the_receipts.phrases import LABELS, LANGUAGES, NAMES, PHRASES, say

NOT_TOGETHER = (phrase("not_together"),)


def decide(judge, kind, *documents):
    return judge.decide(Accusation(ErrorType(kind), documents))


def sentences(verdict, language):
    return " ".join(say(language, PHRASES[p.key], **p.values) for p in verdict.phrases)


# Every document of hundreds of cases


@pytest.fixture(scope="module", params=[(Size.SMALL, 300), (Size.LARGE, 60)], ids=str)
def batch(request):
    """Each judge reads the files of a case. The answers are what the generator hid in it."""
    size, count = request.param
    made = [generate(f"judge {seed}", size, f"{size}-0") for seed in range(count)]
    return [(one.answers, Judge(read_case(write_case(one.case)))) for one in made]


def ids(refs, kind=None):
    return {ref.id for ref in refs if kind in (None, ref.kind)}


def documents_of(case):
    return {
        *(invoice.number for invoice in case.invoices),
        *(movement.operation_number for movement in case.bank),
        *(note.number for note in case.credit_notes),
        *(supplier.id for supplier in case.suppliers),
    }


# What each reason says that did not happen to its invoice
DENIED = {
    "tax_is_right": {"wrong_tax"},
    "paid_once": {"duplicate_payment"},
    "only_invoice": {"duplicate_invoice"},
    "amount_is_right": {"wrong_amount", "swapped_digits"},
    "has_invoice": {"payment_without_invoice"},
    "already_paid": {"unpaid_invoice"},
    "right_account": {"different_bank_account", "lookalike_supplier"},
    "approved_name": {"lookalike_supplier"},
}


def test_every_document_with_every_type(batch):
    """Proven if it is in the answers, and only then. And the reasons are never a lie."""
    seen = set()
    for answers, judge in batch:
        pointed = {number: [] for number in documents_of(judge.case)}
        about = {number: set() for number in pointed}
        for error in answers.errors:
            for number in ids(error.point_at):
                pointed[number].append(error)
            for number in ids(error.proof):
                about[number].add(str(error.type))
        for number, errors in pointed.items():
            for kind in ErrorType:
                verdict = decide(judge, kind, number)
                right = [e for e in errors if kind in (e.type, *e.also_accepted)]
                if right:
                    assert verdict.result is Result.PROVEN and verdict.error in right
                    continue
                assert verdict.result is (Result.WRONG_TYPE if errors else Result.NOT_PROVEN)
                assert verdict.error is None
                for said in verdict.phrases:
                    seen.add(said.key)
                    if said.key in DENIED:
                        known = {said.values.get("invoice"), *said.values.get("documents", ())}
                        for one in known - {None}:
                            assert not about[one] & DENIED[said.key]
    # These are for documents that the generator never makes.
    assert seen >= {*DENIED, *TrapType, "no_invoice_needed", "supplier_alone", "another_type"}
    assert not seen & {"not_enough", "money_in", "credit_note"}


def invoices_of(judge, error):
    numbers = ids(error.proof, DocumentKind.INVOICE)
    return [invoice for invoice in judge.case.invoices if invoice.number in numbers]


def test_the_other_documents_of_the_invoice_do_no_harm(batch):
    """Such as its payment, if the tax is wrong. The proof has only what is needed."""
    with_payment = 0
    for answers, judge in batch:
        for error in answers.errors:
            extra = set()
            for made in invoices_of(judge, error):
                extra |= {s.id for s in judge.case.suppliers if s.name == made.supplier_name}
                if error.type is ErrorType.WRONG_TAX:
                    paid = (made.bank_account, -made.total)
                    (payment,) = (m for m in judge.case.bank if (m.account, m.amount) == paid)
                    extra.add(payment.operation_number)
                    with_payment += 1
            for more in ((), *((one,) for one in extra), tuple(extra)):
                verdict = decide(judge, error.type, *ids(error.proof), *more)
                assert verdict.result is Result.PROVEN and verdict.error == error
            for kind in set(ErrorType) - {error.type, *error.also_accepted}:
                verdict = decide(judge, kind, *ids(error.proof), *extra)
                assert verdict.result is Result.WRONG_TYPE
    assert with_payment > 50


def test_documents_of_other_invoices_do_not_go_together(batch):
    """And it says only that: nobody knows which document is right, or if there is an error."""
    for answers, judge in batch:
        findings = [*answers.errors, *answers.traps]
        movements = {m.operation_number for m in judge.books.no_invoice_needed}
        for error in answers.errors:
            own = {made.number for made in invoices_of(judge, error)}
            strangers = {made.number for made in judge.case.invoices} - own | movements
            for other in findings:
                if other is not error:
                    strangers |= ids(other.proof) - ids(other.proof, DocumentKind.SUPPLIER)
            some, all_of_them = [min(ids(error.point_at))], ids(error.proof)
            for stranger in strangers:
                for documents in (some, all_of_them):
                    verdict = decide(judge, error.type, *documents, stranger)
                    assert verdict.result is Result.NOT_PROVEN
                    assert verdict.phrases == NOT_TOGETHER


def test_some_documents_always_get_the_same_sentence(batch):
    """Another one would tell that there is an error near them."""
    for answers, judge in batch:
        wrong = {e for e in answers.errors if e.type is not ErrorType.WRONG_TAX}
        for account in judge.books.accounts:
            for payment in account.payments:
                if not any(payment.ref in error.point_at for error in wrong):
                    verdict = decide(judge, "wrong_tax", payment.ref.id)
                    assert verdict.phrases == (phrase("tax_is_in_the_invoice"),)
        for supplier in judge.case.suppliers:
            for kind in ErrorType:
                assert decide(judge, kind, supplier.id).phrases == (phrase("supplier_alone"),)


# Every sentence, with documents written by hand

NOTE = CreditNote(
    "CN-001", PAPER.name, "AP-1", day("03-14"), "Cancelled", D("120.00"), D("12.00"), D("132.00")
)
PAID = [moved("03-10", "TRF INV AP-1", "-1320.00")]
REFUNDED = [*PAID, moved("03-18", "TRF IN ACORN PAPER", "132.00")]
PARTS = [moved("03-10", "TRF INV AP-1", "-396.00"), moved("03-18", "TRF INV AP-1", "-924.00")]
TWICE = [*PAID, moved("03-13", "TRF ACORN PAPER", "-1320.00")]
SALE = [*PAID, moved("03-12", "CARD SALES 1234", "500.00", SHOP)]
FALSE = {"supplier_name": "Acron Paper", "bank_account": UNKNOWN}


def two(first_order, second_order):
    second = invoice("AP-2", order_number=second_order, issued="03-09", due="03-24")
    return [invoice("AP-1", order_number=first_order), second]


def paid(amount, account=PAPER.bank_account, when="03-10"):
    return [moved(when, "TRF INV AP-1", amount, account)]


ONE = [invoice("AP-1")]
PROVEN, WRONG_TYPE, NOT_PROVEN = Result
SENTENCES = {
    # Errors
    "duplicate_payment": (
        (ONE, TWICE),
        ("duplicate_payment", "OP-102"),
        PROVEN,
        "Invoice AP-1 is for 1320.00, but the bank paid it more than once: 1320.00 (OP-101) and "
        "1320.00 (OP-102).",
        "La factura AP-1 es de 1320.00, pero el banco la pagó más de una vez: 1320.00 (OP-101) y "
        "1320.00 (OP-102).",
    ),
    "duplicate_invoice": (
        (two("PO-7", "PO-7"), TWICE),
        ("duplicate_invoice", "AP-1", "AP-2"),
        PROVEN,
        "Invoices AP-1 (1320.00) and AP-2 (1320.00) charge the same purchase order, PO-7. Each "
        "order is charged only once.",
        "Las facturas AP-1 (1320.00) y AP-2 (1320.00) cobran la misma orden de compra, PO-7. Cada "
        "orden se cobra una sola vez.",
    ),
    "paid_too_much": (
        (ONE, paid("-1400.00")),
        ("wrong_amount", "AP-1"),
        PROVEN,
        "Invoice AP-1 says 1320.00, but the bank paid 1400.00 (OP-101). That is 80.00 too much.",
        "La factura AP-1 dice 1320.00, pero el banco pagó 1400.00 (OP-101). Son 80.00 de más.",
    ),
    "paid_too_little": (
        (ONE, paid("-1250.50")),
        ("wrong_amount", "OP-101"),
        PROVEN,
        "Invoice AP-1 says 1320.00, but the bank paid 1250.50 (OP-101). That is 69.50 too little.",
        "La factura AP-1 dice 1320.00, pero el banco pagó 1250.50 (OP-101). Son 69.50 de menos.",
    ),
    "swapped_digits": (
        (ONE, paid("-1230.00")),
        ("swapped_digits", "AP-1", "OP-101"),
        PROVEN,
        "Invoice AP-1 says 1320.00, but the bank paid 1230.00 (OP-101). Two digits changed places.",
        "La factura AP-1 dice 1320.00, pero el banco pagó 1230.00 (OP-101). Dos números cambiaron "
        "de lugar.",
    ),
    "payment_without_invoice": (
        ([], paid("-777.00")),
        ("payment_without_invoice", "OP-101"),
        PROVEN,
        "The bank paid 777.00 (OP-101), but no invoice asks for that money.",
        "El banco pagó 777.00 (OP-101), pero ninguna factura pide ese dinero.",
    ),
    "unpaid_invoice": (
        (ONE, []),
        ("unpaid_invoice", "AP-1"),
        PROVEN,
        "Invoice AP-1, for 1320.00, had to be paid by 20 March 2026. The bank statement goes up to "
        "20 April 2026, and that payment is not there.",
        "La factura AP-1, de 1320.00, se debía pagar a más tardar el 20 de marzo de 2026. El "
        "extracto del banco llega hasta el 20 de abril de 2026, y ese pago no está.",
    ),
    "different_bank_account": (
        ([invoice("AP-1", bank_account=UNKNOWN)], paid("-1320.00", UNKNOWN)),
        ("different_bank_account", "OP-101"),
        PROVEN,
        "The approved account of Acorn Paper is FAKE-0000-0001, but another one is in AP-1 and "
        "OP-101: FAKE-0000-0666.",
        "La cuenta aprobada de Acorn Paper es FAKE-0000-0001, pero en AP-1 y OP-101 aparece otra: "
        "FAKE-0000-0666.",
    ),
    "lookalike_supplier": (
        ([invoice("AP-1", **FALSE)], paid("-1320.00", UNKNOWN)),
        ("lookalike_supplier", "AP-1"),
        PROVEN,
        'Invoice AP-1 comes from "Acron Paper", but the approved supplier is "Acorn Paper" (S01). '
        "The names are not the same.",
        'La factura AP-1 es de "Acron Paper", pero el proveedor aprobado es "Acorn Paper" (S01). '
        "Los nombres no son iguales.",
    ),
    "wrong_tax": (
        ([invoice("AP-1", tax=D("96.00"), total=D("1296.00"))], paid("-1296.00")),
        ("wrong_tax", "AP-1", "OP-101"),
        PROVEN,
        "10% of 1200.00 is 120.00, but invoice AP-1 charges 96.00 of tax.",
        "El 10% de 1200.00 es 120.00, pero la factura AP-1 cobra 96.00 de impuesto.",
    ),
    # Traps
    "twin_purchases": (
        (two("PO-7", "PO-8"), TWICE),
        ("duplicate_invoice", "AP-2"),
        NOT_PROVEN,
        "It is not an error: invoices AP-1 (1320.00) and AP-2 (1320.00) are equal, but they have "
        "different purchase orders, PO-7 and PO-8. They are two purchases.",
        "No es un error: las facturas AP-1 (1320.00) y AP-2 (1320.00) son iguales, pero tienen "
        "órdenes de compra distintas, PO-7 y PO-8. Son dos compras.",
    ),
    "split_payment": (
        (ONE, PARTS),
        ("wrong_amount", "AP-1", "OP-101"),
        NOT_PROVEN,
        "It is not an error: invoice AP-1 was paid in 2 parts that together add up to the total, "
        "1320.00: 396.00 (OP-101) and 924.00 (OP-102).",
        "No es un error: la factura AP-1 se pagó en 2 partes que juntas suman el total, 1320.00: "
        "396.00 (OP-101) y 924.00 (OP-102).",
    ),
    "refund": (
        (ONE, REFUNDED, [NOTE]),
        ("payment_without_invoice", "OP-102"),
        NOT_PROVEN,
        "It is not an error: the supplier gave back 132.00 of invoice AP-1 (OP-102). Credit note "
        "CN-001 explains it.",
        "No es un error: el proveedor devolvió 132.00 de la factura AP-1 (OP-102). La nota de "
        "crédito CN-001 lo explica.",
    ),
    "next_month_payment": (
        ([invoice("AP-1", due="04-15")], paid("-1320.00", when="04-14")),
        ("unpaid_invoice", "AP-1"),
        NOT_PROVEN,
        "It is not an error: invoice AP-1 was paid in the next month, on 14 April 2026 (OP-101), "
        "but in time. It could be paid until 15 April 2026.",
        "No es un error: la factura AP-1 se pagó al mes siguiente, el 14 de abril de 2026 "
        "(OP-101), pero a tiempo. Se podía pagar hasta el 15 de abril de 2026.",
    ),
    "not_due_yet": (
        ([invoice("AP-1", due="04-21")], paid("-1000.00")),
        ("unpaid_invoice", "AP-1"),
        NOT_PROVEN,
        "It is not an error: 320.00 of invoice AP-1 is still to be paid, but there is time until "
        "21 April 2026, and the bank statement ends before, on 20 April 2026.",
        "No es un error: faltan por pagar 320.00 de la factura AP-1, pero hay tiempo hasta el 21 "
        "de abril de 2026, y el extracto del banco termina antes, el 20 de abril de 2026.",
    ),
    # Why a document is right
    "tax_is_right": (
        (ONE, PAID),
        ("wrong_tax", "AP-1", "OP-101"),
        NOT_PROVEN,
        "The tax is right: 10% of 1200.00 is 120.00, as invoice AP-1 says.",
        "El impuesto está bien: el 10% de 1200.00 es 120.00, como dice la factura AP-1.",
    ),
    "paid_once": (
        (ONE, PAID),
        ("duplicate_payment", "OP-101"),
        NOT_PROVEN,
        "Invoice AP-1 was paid only once: 1320.00 (OP-101).",
        "La factura AP-1 se pagó una sola vez: 1320.00 (OP-101).",
    ),
    "only_invoice": (
        (ONE, PAID),
        ("duplicate_invoice", "AP-1"),
        NOT_PROVEN,
        "Invoice AP-1 is the only one that charges purchase order PO-AP-1.",
        "La factura AP-1 es la única que cobra la orden de compra PO-AP-1.",
    ),
    "amount_is_right": (
        (ONE, PAID),
        ("swapped_digits", "OP-101"),
        NOT_PROVEN,
        "Invoice AP-1 says 1320.00, and the bank paid the same (OP-101).",
        "La factura AP-1 dice 1320.00, y el banco pagó lo mismo (OP-101).",
    ),
    "has_invoice": (
        (ONE, PAID),
        ("payment_without_invoice", "OP-101"),
        NOT_PROVEN,
        "Payment OP-101 does have an invoice: AP-1, for 1320.00.",
        "El pago OP-101 sí tiene factura: AP-1, de 1320.00.",
    ),
    "already_paid": (
        (ONE, PAID),
        ("unpaid_invoice", "AP-1"),
        NOT_PROVEN,
        "Invoice AP-1 is paid: 1320.00 (OP-101).",
        "La factura AP-1 sí está pagada: 1320.00 (OP-101).",
    ),
    "right_account": (
        (ONE, PAID),
        ("different_bank_account", "OP-101", "S01"),
        NOT_PROVEN,
        "The account in AP-1 and OP-101 is the approved one of Acorn Paper: FAKE-0000-0001.",
        "La cuenta que aparece en AP-1 y OP-101 es la aprobada de Acorn Paper: FAKE-0000-0001.",
    ),
    "approved_name": (
        (ONE, PAID),
        ("lookalike_supplier", "AP-1"),
        NOT_PROVEN,
        '"Acorn Paper" is in the list of approved suppliers (S01), written exactly the same.',
        '"Acorn Paper" está en la lista de proveedores aprobados (S01), escrito exactamente igual.',
    ),
    "no_invoice_needed": (
        (ONE, SALE),
        ("payment_without_invoice", "OP-102"),
        NOT_PROVEN,
        'OP-102 says "CARD SALES 1234". Sales, wages and bank fees do not need an invoice.',
        'OP-102 dice "CARD SALES 1234". Las ventas, los sueldos y las comisiones del banco no '
        "necesitan factura.",
    ),
    "money_in": (
        (ONE, REFUNDED),
        ("payment_without_invoice", "OP-102", "S01"),
        NOT_PROVEN,
        "OP-102 is money that came in. Only payments need an invoice.",
        "OP-102 es dinero que entró. Solo los pagos necesitan factura.",
    ),
    "credit_note": (
        (ONE, PAID, [NOTE]),
        ("wrong_amount", "CN-001"),
        NOT_PROVEN,
        "Credit note CN-001 takes 132.00 off invoice AP-1.",
        "La nota de crédito CN-001 descuenta 132.00 de la factura AP-1.",
    ),
    # Without looking if there is an error
    "supplier_alone": (
        (ONE, PAID),
        ("lookalike_supplier", "S01"),
        NOT_PROVEN,
        "The list of suppliers is what everything else is compared with. Point at an invoice or at "
        "a payment.",
        "La lista de proveedores es la referencia para comparar todo lo demás. Señala una factura "
        "o un pago.",
    ),
    "tax_is_in_the_invoice": (
        (ONE, PAID),
        ("wrong_tax", "OP-101"),
        NOT_PROVEN,
        "The tax is worked out in the invoice. Point at the invoice.",
        "El impuesto se calcula en la factura. Señala la factura.",
    ),
    "not_together": (
        (ONE, SALE),
        ("wrong_amount", "AP-1", "OP-102"),
        NOT_PROVEN,
        "These documents do not go together.",
        "Estos documentos no van juntos.",
    ),
    "not_in_case": (
        (ONE, PAID),
        ("wrong_amount", "AP-1", "AP-9", "OP-999"),
        NOT_PROVEN,
        "Not in this case: AP-9 and OP-999.",
        "No está en este caso: AP-9 y OP-999.",
    ),
    "not_enough": (
        ([invoice("AP-1", supplier_name="Somebody Else")], PAID),
        ("lookalike_supplier", "AP-1"),
        NOT_PROVEN,
        "The documents do not prove it.",
        "Los documentos no lo prueban.",
    ),
    "another_type": (
        (ONE, paid("-1400.00")),
        ("wrong_tax", "AP-1", "OP-101", "S01"),
        WRONG_TYPE,
        "There is a problem, but it is of another type.",
        "Hay un problema, pero es de otro tipo.",
    ),
}


@pytest.mark.parametrize("key", SENTENCES)
def test_what_the_judge_says(key):
    documents, accusation, result, english, spanish = SENTENCES[key]
    verdict = decide(Judge(case_of(*documents)), *accusation)
    assert [said.key for said in verdict.phrases] == [key]
    assert verdict.result is result
    assert (verdict.error is not None) == (result is Result.PROVEN)
    assert sentences(verdict, "en") == english
    assert sentences(verdict, "es") == spanish


def test_every_sentence_is_tested():
    assert set(SENTENCES) == set(PHRASES)


def fields(text):
    return sorted({name for _, name, _, _ in Formatter().parse(text) if name})


@pytest.mark.parametrize("texts", [PHRASES, NAMES, LABELS], ids=["phrases", "names", "labels"])
def test_every_text_is_in_every_language(texts):
    assert LANGUAGES == ("en", "es")
    for key, text in texts.items():
        assert set(text) == set(LANGUAGES), key
        assert all(text.values()), key
        assert fields(text["en"]) == fields(text["es"]), key
        # Some names could be equal in both languages, but none is today.
        assert text["en"] != text["es"], key


def test_every_type_and_every_result_has_a_name():
    assert set(NAMES) == {*ErrorType, *TrapType}
    assert set(Result) <= set(LABELS)


# The documents of an invoice, by hand

ALL_ITS_OWN = ("AP-1", "OP-101", "OP-102", "CN-001", "S01")


@pytest.mark.parametrize("more", [*((one,) for one in ALL_ITS_OWN[1:]), ALL_ITS_OWN[1:]])
def test_a_wrong_tax_with_the_other_documents_of_the_invoice(more):
    """Its payment, its credit note, its refund and its supplier."""
    wrong = invoice("AP-1", tax=D("96.00"), total=D("1296.00"))
    bank = [*paid("-1296.00"), moved("03-18", "TRF IN ACORN PAPER", "132.00")]
    judge = Judge(case_of([wrong], bank, [NOTE]))
    verdict = decide(judge, "wrong_tax", "AP-1", *more)
    assert verdict.result is Result.PROVEN
    assert ids(verdict.error.proof) == {"AP-1"}
    assert decide(judge, "wrong_amount", "AP-1", *more).result is Result.WRONG_TYPE
    # They are not a proof by themselves.
    alone = decide(judge, "wrong_tax", *more)
    assert alone.result is Result.NOT_PROVEN and alone.phrases != NOT_TOGETHER


def test_a_duplicate_payment_with_the_other_documents_of_the_invoice():
    bank = [*TWICE, moved("03-18", "TRF IN ACORN PAPER", "132.00")]
    judge = Judge(case_of(ONE, bank, [NOTE]))
    verdict = decide(judge, "duplicate_payment", "AP-1", "OP-103", "CN-001", "S01")
    assert verdict.result is Result.PROVEN
    assert ids(verdict.error.proof) == {"AP-1", "OP-101", "OP-102"}


def test_a_payment_without_invoice_with_the_supplier_that_got_it():
    judge = Judge(case_of(ONE, [*PAID, moved("03-12", "TRF ACORN PAPER", "-777.00")]))
    assert decide(judge, "payment_without_invoice", "OP-102", "S01").result is Result.PROVEN
    for other in ("AP-1", "OP-101", "S02"):
        verdict = decide(judge, "payment_without_invoice", "OP-102", other)
        assert verdict.phrases == NOT_TOGETHER


def test_mixed_documents_get_the_same_answer_with_or_without_errors():
    """Two errors, an error and a right invoice, or two right invoices."""
    tools = {"supplier": TOOLS, "issued": "03-06"}
    answers = []
    for first, second in (("-1400.00", "-1250.50"), ("-1400.00", "-1320.00"), ("-1320.00",) * 2):
        bank = [
            moved("03-10", "TRF INV AP-1", first),
            moved("03-11", "TRF INV BT-1", second, TOOLS.bank_account),
        ]
        judge = Judge(case_of([invoice("AP-1"), invoice("BT-1", **tools)], bank))
        for documents in (("AP-1", "BT-1"), ("AP-1", "OP-102"), ("AP-1", "OP-101", "S02")):
            answers.append(decide(judge, "wrong_amount", *documents))
    assert all(one == answers[0] for one in answers)
    assert answers[0].result is Result.NOT_PROVEN and answers[0].phrases == NOT_TOGETHER


# The score


def accuse(kind, *documents):
    return Accusation(ErrorType(kind), documents)


@pytest.fixture
def scored():
    """AP-1 was paid wrong, BT-1 has a wrong tax and BT-2 is right."""
    invoices = [
        invoice("AP-1"),
        invoice("BT-1", supplier=TOOLS, tax=D("96.00"), total=D("1296.00")),
        invoice("BT-2", supplier=TOOLS),
    ]
    bank = [
        moved("03-10", "TRF INV AP-1", "-1230.00"),
        moved("03-11", "TRF INV BT-1", "-1296.00", TOOLS.bank_account),
        moved("03-12", "TRF INV BT-2", "-1320.00", TOOLS.bank_account),
    ]
    judge = Judge(case_of(invoices, bank))

    return lambda *accusations: judge.score(accusations, judge.findings)


def lines(score):
    """Errors found and not found, false accusations, wrong types and points."""
    return len(score.found), len(score.missed), score.false, score.wrong_type, score.points


def test_the_wrong_types_are_counted_apart(scored):
    assert lines(scored()) == (0, 2, 0, 0, 0)
    right, false = accuse("swapped_digits", "AP-1"), accuse("wrong_tax", "BT-2")
    wrong_type = accuse("unpaid_invoice", "AP-1")
    assert lines(scored(right)) == (1, 1, 0, 0, 1)
    assert lines(scored(right, false)) == (1, 1, 1, 0, 0)
    assert lines(scored(right, wrong_type)) == (1, 1, 0, 1, 0)
    assert lines(scored(right, false, wrong_type)) == (1, 1, 1, 1, -1)
    assert scored(right).money_found == D("90.00")
    assert scored(right).money_at_stake == D("114.00")


@pytest.mark.parametrize(
    ("same", "expected"),
    [
        # The same error, with other documents or with another type that is also right
        (
            [
                accuse("swapped_digits", "AP-1"),
                accuse("swapped_digits", "OP-101", "AP-1"),
                accuse("wrong_amount", "OP-101"),
            ],
            (1, 1, 0, 0, 1),
        ),
        # The same false accusation of the same invoice
        (
            [
                accuse("wrong_amount", "BT-2"),
                accuse("wrong_amount", "OP-103"),
                accuse("wrong_amount", "BT-2", "OP-103", "S02"),
            ],
            (0, 2, 1, 0, -1),
        ),
        # The same wrong type for the same error
        (
            [accuse("unpaid_invoice", "AP-1"), accuse("unpaid_invoice", "AP-1", "OP-101")],
            (0, 2, 0, 1, -1),
        ),
        ([accuse("wrong_tax", "ZZ-1"), accuse("wrong_tax", "ZZ-1")], (0, 2, 1, 0, -1)),
    ],
)
def test_the_same_accusation_counts_once(scored, same, expected):
    assert lines(scored(*same)) == lines(scored(same[0])) == expected


def test_other_accusations_of_the_same_document_are_not_the_same(scored):
    false = [accuse("wrong_tax", "BT-2"), accuse("unpaid_invoice", "BT-2")]
    assert lines(scored(*false)) == (0, 2, 2, 0, -2)
    wrong = [accuse("unpaid_invoice", "AP-1"), accuse("wrong_tax", "AP-1")]
    assert lines(scored(*wrong)) == (0, 2, 0, 2, -2)


def test_a_case_without_errors():
    judge = Judge(case_of(ONE, PAID))
    assert judge.findings == Findings()
    score = judge.score([], judge.findings)
    assert (score.points, score.money_found, score.money_at_stake) == (0, 0, 0)
