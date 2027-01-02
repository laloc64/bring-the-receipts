"""The data of a level of the game, for the page.

The page decides nothing. This asks the judge every accusation that can be made there, in the two
languages, and the page only looks for the answer: documents that are not in ``answers`` do not go
together. Here is also what each step shows, and what to highlight when an error is proven.

There is no rule of the game in this module: they are in ``reviewer.py`` and ``judge.py``.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable, Iterator
from enum import StrEnum
from itertools import chain, combinations

from bring_the_receipts import spanish
from bring_the_receipts.judge import Judge, Phrase, in_order, phrase
from bring_the_receipts.models import (
    Accusation,
    CreditNote,
    DocumentKind,
    Error,
    ErrorType,
    Invoice,
    Movement,
    Ref,
    Supplier,
)
from bring_the_receipts.phrases import LANGUAGES, NAMES, PHRASES, money, say
from bring_the_receipts.reviewer import ZERO, Account, right_tax


class Level(StrEnum):
    EASY = "easy"  # Each invoice comes with its payment, from the easiest to the hardest
    NORMAL = "normal"  # The same, with every invoice in its order
    HARD = "hard"  # The player looks for each payment


# In the order in which the page shows them
REASONS = (
    ErrorType.WRONG_AMOUNT,
    ErrorType.SWAPPED_DIGITS,
    ErrorType.DUPLICATE_PAYMENT,
    ErrorType.DUPLICATE_INVOICE,
    ErrorType.PAYMENT_WITHOUT_INVOICE,
    ErrorType.UNPAID_INVOICE,
    ErrorType.DIFFERENT_BANK_ACCOUNT,
    ErrorType.LOOKALIKE_SUPPLIER,
    ErrorType.WRONG_TAX,
)
# After these answers, the player who chose the payments may want to choose others.
ABOUT_THE_PAYMENT = ("needs_payment", "needs_two_payments", "not_together")
NOTHING = (0, 0)  # The part of a text that is shown next to others, but not highlighted


def level_data(judge: Judge, level: Level) -> dict:
    """Everything that the page knows while somebody plays. It can be written as JSON."""
    case, books, texts = judge.case, judge.books, _Texts()
    steps = _steps(judge, level)
    errors = in_order(judge.findings.errors)
    return {
        "level": level,
        "case": case.id,
        "company": case.company.removesuffix(" Ltd"),
        "month": f"{case.first_day:%Y-%m}",
        "end": case.statement_end.isoformat(),
        "steps": steps,
        "invoices": {a.invoice.number: _invoice(a, judge) for a in books.accounts},
        "notes": {note.number: _note(note, judge) for note in case.credit_notes},
        "bank": [_movement(movement, judge) for movement in _shown(judge)],
        "reasons": REASONS,
        "answers": _answers(judge, errors, texts),
        "not_together": texts.add([phrase("not_together")]),
        "about_the_payment": [texts.add([phrase(key)]) for key in ABOUT_THE_PAYMENT],
        "proofs": [
            {"cents": _in_cents(error), "marks": list(_marks(error, judge))} for error in errors
        ],
        # The bars of the picture to share. Their order is mixed, but the same for everybody.
        "bars": sorted({*steps, *_loose(judge)}, key=_mixed),
        "said": texts.all(),
    }


def envelope_data(judge: Judge) -> dict:
    """What the envelope had. The page gets it only when somebody opens it."""
    errors = in_order(judge.findings.errors)
    return {
        "errors": [
            {
                "type": error.type,
                "step": _step_of(error, judge),
                "cents": _in_cents(error),
                "said": _in_every_language([judge.tell(error)]),
            }
            for error in errors
        ],
        "traps": [
            {"name": NAMES[trap.type], "said": _in_every_language([judge.tell(trap)])}
            for trap in judge.traps
        ],
    }


def _in_every_language(phrases: Iterable[Phrase]) -> dict[str, str]:
    phrases = tuple(phrases)
    said = {
        language: " ".join(say(language, PHRASES[one.key], **one.values) for one in phrases)
        for language in LANGUAGES
    }
    # A terminal may not have these quotes, but a page always does.
    return {language: re.sub('"([^"]*)"', r"“\1”", text) for language, text in said.items()}


class _Texts:
    """Each sentence only once. Everything else has its position."""

    def __init__(self) -> None:
        self.places: dict[tuple[str, ...], int] = {}

    def add(self, phrases: Iterable[Phrase]) -> int:
        said = tuple(_in_every_language(phrases).values())
        return self.places.setdefault(said, len(self.places))

    def all(self) -> list[dict[str, str]]:
        return [dict(zip(LANGUAGES, said, strict=True)) for said in self.places]


def _in_cents(error: Error) -> int:
    return int(error.money_at_stake * 100)


def _mixed(step: str) -> bytes:
    return hashlib.sha256(step.encode()).digest()


# The steps


def _steps(judge: Judge, level: Level) -> list[str]:
    """What is reviewed, in order. In the hard level, the payments left over come after this."""
    invoices = [account.invoice.number for account in judge.books.accounts]
    if level is Level.HARD:
        return invoices + [note.number for note in judge.case.credit_notes]
    if level is Level.EASY:
        invoices = _from_easy_to_hard(invoices, judge)
    return invoices + _loose(judge)


def _loose(judge: Judge) -> list[str]:
    """The movements that no invoice and no credit note explain."""
    return [payment.ref.id for payment in judge.books.without_invoice + judge.books.money_in]


def _from_easy_to_hard(invoices: list[str], judge: Judge) -> list[str]:
    """An invoice that is right goes first, and the ones of the traps are in the middle."""
    wrong = {ref.id for error in judge.findings.errors for ref in error.proof}
    trapped = {ref.id for trap in judge.traps for ref in trap.proof} - wrong
    traps = [number for number in invoices if number in trapped]
    others = [number for number in invoices if number not in trapped]
    first = [number for number in others if number not in wrong][:1]
    others = first + [number for number in others if number not in first]
    middle = len(invoices) // 2
    return others[:middle] + traps + others[middle:]


def _step_of(error: Error, judge: Judge) -> str:
    """Where the page shows it. Of two invoices with the same order, the second one is extra."""
    invoices = [a.invoice.number for a in judge.books.accounts if a.ref in error.proof]
    return invoices[-1] if invoices else min(ref.id for ref in error.proof)


# What each step shows


def _last_digits(account: str) -> str:
    """They are enough to tell two accounts apart."""
    return account.rsplit("-", 1)[-1]


def _listed(supplier: Supplier | None) -> dict[str, str] | None:
    """What the list of approved suppliers says."""
    return supplier and {"name": supplier.name, "account": _last_digits(supplier.bank_account)}


def _are_equal(one: Invoice, other: Invoice) -> bool:
    return (one.supplier_name, one.lines) == (other.supplier_name, other.lines)


def _invoice(account: Account, judge: Judge) -> dict:
    invoice = account.invoice
    others = [a.invoice for a in judge.books.accounts if a is not account]
    same_order = [other for other in others if other.order_number == invoice.order_number]
    twins = [other for other in others if _are_equal(invoice, other) and other not in same_order]
    return {
        "supplier": invoice.supplier_name,
        "total": money(invoice.total),
        "subtotal": money(invoice.subtotal),
        "tax": money(invoice.tax),
        "rate": str(invoice.tax_rate_pct),
        "right_tax": money(right_tax(invoice)),
        "order": invoice.order_number,
        "due": invoice.due_date.isoformat(),
        "account": _last_digits(invoice.bank_account),
        "listed": _listed(account.supplier or account.lookalike_of),
        "documents": [ref.id for ref in _own(account)],
        "same_order": [other.number for other in same_order],
        "twins": [other.number for other in twins],
    }


def _own(account: Account) -> Iterator[Ref]:
    """What comes with an invoice: its payments, the money that came back and its notes."""
    yield from sorted(payment.ref for payment in account.payments + account.repeated)
    yield from (credit.refund.ref for credit in account.credits if credit.refund)
    yield from (Ref(DocumentKind.CREDIT_NOTE, c.note.number) for c in account.credits)


def _note(note: CreditNote, judge: Judge) -> dict:
    supplier = next((s for s in judge.case.suppliers if s.name == note.supplier_name), None)
    refunds = [
        credit.refund.ref.id
        for account in judge.books.accounts
        for credit in account.credits
        if credit.note is note and credit.refund
    ]
    return {
        "supplier": note.supplier_name,
        "total": money(note.total),
        "invoice": note.invoice_number,
        "listed": _listed(supplier),
        "documents": refunds,
    }


def _shown(judge: Judge) -> list[Movement]:
    """The movements of the game. Sales, wages and bank fees do not need an invoice."""
    return [m for m in judge.case.bank if m not in judge.books.no_invoice_needed]


def _movement(movement: Movement, judge: Judge) -> dict:
    owner = next((s for s in judge.case.suppliers if s.bank_account == movement.account), None)
    return {
        "id": movement.operation_number,
        "date": movement.date.isoformat(),
        "text": {"en": movement.description, "es": spanish.movement(movement.description)},
        "amount": money(abs(movement.amount)),
        "came_in": movement.amount > ZERO,
        "account": _last_digits(movement.account),
        "listed": _listed(owner),
        "right_steps": _right_steps(movement, judge),
    }


def _right_steps(movement: Movement, judge: Judge) -> list[str]:
    """Where the payment is right in the hard level. None, if it has no invoice."""
    ref = Ref(DocumentKind.BANK, movement.operation_number)
    for account in judge.books.accounts:
        own = list(_own(account))
        if ref in own:
            notes = [one.id for one in own if one.kind is DocumentKind.CREDIT_NOTE]
            equals = [a for a in judge.books.accounts if _cannot_be_told_apart(account, a)]
            return [
                account.invoice.number,
                *(notes if movement.amount > ZERO else []),  # A refund is right in both
                *(equal.invoice.number for equal in equals),
            ]
    return []


def _cannot_be_told_apart(one: Account, other: Account) -> bool:
    """Two equal invoices, and nothing says which of them each payment is for."""
    invoices = (one.invoice, other.invoice)
    movements = [payment.movement for payment in one.payments + other.payments]
    words = {word for movement in movements for word in movement.description.split()}
    return (
        one is not other
        and _are_equal(*invoices)
        and not words.intersection(invoice.number for invoice in invoices)
        and all(m.date >= invoice.issue_date for m in movements for invoice in invoices)
    )


# The answers of the judge


def documents_together(judge: Judge) -> list[tuple[str, ...]]:
    """Every choice of documents that go together: a movement alone, or an invoice or a credit note
    with any others. The suppliers are not there, because the page always shows the right one.
    """
    shown = {movement.operation_number for movement in _shown(judge)}
    found = set()
    for group in chain.from_iterable(judge.groups.values()):
        kinds = {ref.id: ref.kind for ref in group.documents}
        documents = sorted(
            number
            for number, kind in kinds.items()
            if kind is not DocumentKind.SUPPLIER
            and (kind is not DocumentKind.BANK or number in shown)
        )
        for count in range(1, len(documents) + 1):
            for chosen in combinations(documents, count):
                if count == 1 or any(kinds[one] is not DocumentKind.BANK for one in chosen):
                    found.add(chosen)
    return sorted(found)


def _answers(judge: Judge, errors: list[Error], texts: _Texts) -> dict[str, list[list]]:
    """For each choice of documents, the answer to each reason: the result, the sentence, what it is
    about and, if it is proven, which error. To accuse the same thing twice counts only once.
    """
    subjects: dict[frozenset, int] = {}

    def answer(reason: ErrorType, documents: tuple[str, ...]) -> list:
        verdict, about = judge.weigh(Accusation(reason, documents))
        proven = [errors.index(verdict.error)] if verdict.error else []
        subject = subjects.setdefault(about, len(subjects))
        return [verdict.result, texts.add(verdict.phrases), subject, *proven]

    return {
        " ".join(documents): [answer(reason, documents) for reason in REASONS]
        for documents in documents_together(judge)
    }


# What to highlight when an error is proven: in which document, which text and which part of it


def _marks(error: Error, judge: Judge) -> Iterator[dict]:
    def mark(on: str, text: str, part: tuple[int, int] | None = None) -> dict:
        return {"on": on, "text": text, "part": part}

    accounts = [a for a in judge.books.accounts if a.ref in error.proof]
    if not accounts:
        (payment,) = error.proof
        yield mark(payment.id, "amount")
        yield mark("none", "no_invoice")
        return
    account = accounts[-1]
    invoice, number = account.invoice, account.invoice.number
    paid = [payment.ref.id for payment in account.payments]
    match error.type:
        case ErrorType.WRONG_AMOUNT:
            yield mark(number, "total")
            yield from (mark(payment, "amount") for payment in paid)
        case ErrorType.SWAPPED_DIGITS:
            one, other = _different_part(money(invoice.total), money(account.paid))
            yield mark(number, "total", one)
            yield from (mark(payment, "amount", other) for payment in paid)
        case ErrorType.DUPLICATE_PAYMENT:
            yield mark(number, "total", NOTHING)
            yield from (mark(payment, "amount", NOTHING) for payment in paid)
            yield from (mark(payment.ref.id, "amount") for payment in account.repeated)
        case ErrorType.DUPLICATE_INVOICE:
            yield from (mark(a.invoice.number, "order") for a in accounts)
        case ErrorType.UNPAID_INVOICE:
            yield mark(number, "due")
            yield mark("none", "no_payment")
        case ErrorType.DIFFERENT_BANK_ACCOUNT:
            for document in (number, *paid):
                is_other = document in {ref.id for ref in account.other_accounts}
                yield mark(document, "account", None if is_other else NOTHING)
            yield mark("list", "account", NOTHING)
        case ErrorType.LOOKALIKE_SUPPLIER:
            one, other = _different_part(invoice.supplier_name, account.lookalike_of.name)
            yield mark(number, "supplier", one)
            yield mark("list", "name", other)
        case ErrorType.WRONG_TAX:
            yield mark(number, "tax")
            yield mark(number, "right_tax")


def _same_start(one: str, other: str) -> int:
    """How many letters they have in common before the first one that is different."""
    pairs = enumerate(zip(one, other, strict=False))
    return next((i for i, (a, b) in pairs if a != b), min(len(one), len(other)))


def _different_part(one: str, other: str) -> tuple[tuple[int, int], tuple[int, int]]:
    """Where two texts are different, without what they have in common at the start and the end."""
    start = _same_start(one, other)
    end = _same_start(one[start:][::-1], other[start:][::-1])
    return (start, len(one) - end), (start, len(other) - end)
