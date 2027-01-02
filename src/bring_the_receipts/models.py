"""The data of a case and of its answers. How they are saved is in ``documents.py``."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from typing import NamedTuple

CENT = Decimal("0.01")


def cents(amount: Decimal) -> Decimal:
    """Round to cents, with half a cent up, as the rules of the case say."""
    return amount.quantize(CENT, rounding=ROUND_HALF_UP)


class Size(StrEnum):
    TINY = "tiny"
    SMALL = "small"
    LARGE = "large"


class ErrorType(StrEnum):
    DUPLICATE_PAYMENT = "duplicate_payment"
    DUPLICATE_INVOICE = "duplicate_invoice"
    WRONG_AMOUNT = "wrong_amount"
    SWAPPED_DIGITS = "swapped_digits"
    PAYMENT_WITHOUT_INVOICE = "payment_without_invoice"
    UNPAID_INVOICE = "unpaid_invoice"
    DIFFERENT_BANK_ACCOUNT = "different_bank_account"
    LOOKALIKE_SUPPLIER = "lookalike_supplier"
    WRONG_TAX = "wrong_tax"


class TrapType(StrEnum):
    """Something that looks like an error, but that the documents explain."""

    TWIN_PURCHASES = "twin_purchases"
    SPLIT_PAYMENT = "split_payment"
    REFUND = "refund"
    NEXT_MONTH_PAYMENT = "next_month_payment"
    NOT_DUE_YET = "not_due_yet"


# Other types that are also a right answer for the same error.
ALSO_ACCEPTED: dict[ErrorType, tuple[ErrorType, ...]] = {
    ErrorType.SWAPPED_DIGITS: (ErrorType.WRONG_AMOUNT,),
    # The invoice was already paid, so nothing justifies the second payment.
    ErrorType.DUPLICATE_PAYMENT: (ErrorType.PAYMENT_WITHOUT_INVOICE,),
    # The two invoices charge the same order, so that order was paid twice.
    ErrorType.DUPLICATE_INVOICE: (ErrorType.DUPLICATE_PAYMENT,),
    # The false supplier is also paid in an account that is not the registered one.
    ErrorType.LOOKALIKE_SUPPLIER: (ErrorType.DIFFERENT_BANK_ACCOUNT,),
}


class Needed(NamedTuple):
    invoices: int
    payments: int


# The fewest documents that an accusation of each type has to show.
LEAST_PROOF: dict[ErrorType, Needed] = {
    ErrorType.DUPLICATE_PAYMENT: Needed(0, 2),
    ErrorType.DUPLICATE_INVOICE: Needed(2, 0),
    ErrorType.WRONG_AMOUNT: Needed(1, 1),
    ErrorType.SWAPPED_DIGITS: Needed(1, 1),
    ErrorType.PAYMENT_WITHOUT_INVOICE: Needed(0, 1),
    ErrorType.UNPAID_INVOICE: Needed(1, 0),
    # The payment shows where the money went, and the invoice says whose it was.
    ErrorType.DIFFERENT_BANK_ACCOUNT: Needed(1, 1),
    ErrorType.LOOKALIKE_SUPPLIER: Needed(1, 0),
    ErrorType.WRONG_TAX: Needed(1, 0),
}


class DocumentKind(StrEnum):
    SUPPLIER = "supplier"
    INVOICE = "invoice"
    CREDIT_NOTE = "credit_note"
    BANK = "bank"


@dataclass(frozen=True, order=True)
class Ref:
    """One document, whatever its file format. The id is the number printed on it."""

    kind: DocumentKind
    id: str


@dataclass(frozen=True)
class Supplier:
    id: str
    name: str
    tax_id: str
    bank_account: str
    email: str


@dataclass(frozen=True)
class Line:
    description: str
    quantity: int
    unit_price: Decimal
    amount: Decimal


@dataclass(frozen=True)
class Invoice:
    """An invoice as it is printed: its supplier may not be a registered one."""

    number: str
    order_number: str
    supplier_name: str
    supplier_tax_id: str
    issue_date: date
    due_date: date
    bank_account: str
    lines: tuple[Line, ...]
    subtotal: Decimal
    tax_rate_pct: Decimal
    tax: Decimal
    total: Decimal


@dataclass(frozen=True)
class CreditNote:
    number: str
    supplier_name: str
    invoice_number: str
    issue_date: date
    reason: str
    subtotal: Decimal
    tax: Decimal
    total: Decimal


@dataclass(frozen=True)
class Movement:
    """A row of the bank statement. ``account`` is the other side of the movement.

    The amount is negative if the money leaves the company.
    """

    operation_number: str
    date: date
    description: str
    account: str
    amount: Decimal
    balance: Decimal


@dataclass(frozen=True)
class NoInvoiceNeeded:
    """Movements that are right without an invoice: this account with this start of the text."""

    description_starts_with: str
    account: str
    meaning: str


@dataclass(frozen=True)
class Case:
    """Everything that the player can see."""

    id: str
    generator_version: int
    size: Size
    sealed: bool
    seed: str | None  # None in a sealed case
    company: str
    company_account: str
    currency: str
    first_day: date
    last_day: date
    statement_end: date
    opening_balance: Decimal
    no_invoice_needed: tuple[NoInvoiceNeeded, ...]
    suppliers: tuple[Supplier, ...]
    invoices: tuple[Invoice, ...]
    credit_notes: tuple[CreditNote, ...]
    bank: tuple[Movement, ...]


@dataclass(frozen=True)
class Error:
    """``proof`` has every document needed. Pointing at any of ``point_at`` is enough."""

    type: ErrorType
    proof: frozenset[Ref]
    point_at: frozenset[Ref]
    money_at_stake: Decimal

    @property
    def also_accepted(self) -> tuple[ErrorType, ...]:
        return ALSO_ACCEPTED.get(self.type, ())


@dataclass(frozen=True)
class Trap:
    type: TrapType
    proof: frozenset[Ref]


@dataclass(frozen=True)
class Accusation:
    """What a player says. ``documents`` has the numbers printed on them."""

    type: ErrorType
    documents: tuple[str, ...]


@dataclass(frozen=True)
class Findings:
    errors: frozenset[Error] = field(default_factory=frozenset)
    traps: frozenset[Trap] = field(default_factory=frozenset)
