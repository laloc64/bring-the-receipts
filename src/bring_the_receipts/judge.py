"""Says if the documents of a case prove an accusation. No AI, no network, and never the answers.

The errors and the traps come from ``reviewer.py``, and the sentences are in ``phrases.py``: here
there is no rule of the game and no text.

A verdict must not help to guess, so it never says how many errors are left or which type is right.
If the documents do not go together, it says only that. If they are not enough for what is accused,
such as a wrong amount without the payment, it says only what is missing, always in the same way,
whether there is an error or not.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from decimal import Decimal
from enum import StrEnum

from bring_the_receipts.models import (
    LEAST_PROOF,
    Accusation,
    Case,
    DocumentKind,
    Error,
    ErrorType,
    Findings,
    Ref,
    Trap,
    TrapType,
)
from bring_the_receipts.phrases import money
from bring_the_receipts.reviewer import ZERO, Account, Credit, Payment, find, reconcile, right_tax

AMOUNTS = {ErrorType.WRONG_AMOUNT, ErrorType.SWAPPED_DIGITS}
PAYMENTS = {
    *AMOUNTS,
    ErrorType.DUPLICATE_PAYMENT,
    ErrorType.PAYMENT_WITHOUT_INVOICE,
    ErrorType.UNPAID_INVOICE,
}
# The accusations that each trap answers. The others get the usual reason: that an invoice was paid
# in two parts does not say if its tax is right.
ANSWERED_BY: dict[TrapType, set[ErrorType]] = {
    TrapType.TWIN_PURCHASES: {ErrorType.DUPLICATE_INVOICE, ErrorType.DUPLICATE_PAYMENT},
    TrapType.SPLIT_PAYMENT: PAYMENTS,
    TrapType.REFUND: AMOUNTS,
    TrapType.NEXT_MONTH_PAYMENT: {ErrorType.UNPAID_INVOICE},
    TrapType.NOT_DUE_YET: PAYMENTS,
}
READING_ORDER = [
    DocumentKind.INVOICE,
    DocumentKind.BANK,
    DocumentKind.CREDIT_NOTE,
    DocumentKind.SUPPLIER,
]


class Result(StrEnum):
    PROVEN = "proven"
    WRONG_TYPE = "wrong_type"  # There is a problem, but of another type
    NOT_PROVEN = "not_proven"


@dataclass(frozen=True)
class Phrase:
    """The name of a sentence of ``phrases.py``, and the values that it needs."""

    key: str
    values: dict[str, object] = field(default_factory=dict)


def phrase(key: str, **values: object) -> Phrase:
    return Phrase(str(key), values)


@dataclass(frozen=True)
class Verdict:
    """Everything here can be shown to the player."""

    result: Result
    phrases: tuple[Phrase, ...]
    error: Error | None = None  # Only if it is proven: its proof and the money at stake


@dataclass(frozen=True)
class Group:
    """Documents that go together, such as an invoice and everything that is its own."""

    documents: frozenset[Ref]
    accounts: tuple[Account, ...] = ()


@dataclass(frozen=True)
class Score:
    found: frozenset[Error]
    missed: frozenset[Error]
    false: int
    wrong_type: int

    @property
    def points(self) -> int:
        return len(self.found) - self.false - self.wrong_type

    @property
    def money_found(self) -> Decimal:
        return sum((error.money_at_stake for error in self.found), ZERO)

    @property
    def money_at_stake(self) -> Decimal:
        return sum((error.money_at_stake for error in self.found | self.missed), ZERO)


def in_order(findings: Iterable[Error | Trap]) -> list:
    return sorted(findings, key=lambda found: (found.type, sorted(found.proof)))


def numbers(refs: Iterable[Ref]) -> tuple[str, ...]:
    """The numbers of some documents, as a person reads them: the invoice first."""
    ordered = sorted(refs, key=lambda ref: (READING_ORDER.index(ref.kind), ref.id))
    return tuple(ref.id for ref in ordered)


def _amounts(payments: Iterable[Payment]) -> tuple[str, ...]:
    ordered = sorted(payments, key=lambda payment: payment.ref)
    return tuple(f"{money(payment.amount)} ({payment.ref.id})" for payment in ordered)


def _payment_refs(account: Account) -> frozenset[Ref]:
    return frozenset(payment.ref for payment in account.payments + account.repeated)


def _credit_refs(credit: Credit) -> frozenset[Ref]:
    note = Ref(DocumentKind.CREDIT_NOTE, credit.note.number)
    return frozenset({note, credit.refund.ref} if credit.refund else {note})


def _own_documents(account: Account) -> Group:
    """An invoice with its payments, its credit notes, their refunds and its supplier."""
    supplier = account.supplier or account.lookalike_of
    suppliers = {Ref(DocumentKind.SUPPLIER, supplier.id)} if supplier else set()
    credits = map(_credit_refs, account.credits)
    return Group(_payment_refs(account).union({account.ref}, suppliers, *credits), (account,))


class Judge:
    def __init__(self, case: Case) -> None:
        self.case = case
        self.books = reconcile(case)
        self.findings = find(self.books)
        self.money_out = {
            Ref(DocumentKind.BANK, m.operation_number) for m in case.bank if m.amount < ZERO
        }
        self.traps: list[Trap] = in_order(self.findings.traps)
        self.refs: dict[str, Ref] = {}
        self.groups: dict[Ref, list[Group]] = {}
        # The smallest group first, so the first one that fits is the closest one.
        for group in sorted(self._groups(), key=lambda g: (len(g.documents), sorted(g.documents))):
            for ref in group.documents:
                self.refs[ref.id] = ref
                self.groups.setdefault(ref, []).append(group)
        self.errors = [(e, self._group(e.proof)) for e in in_order(self.findings.errors)]

    def _groups(self) -> list[Group]:
        books, case = self.books, self.case
        own = {account.ref: _own_documents(account) for account in books.accounts}
        # Two invoices go together only if they charge the same order or they are equal.
        pairs = [[account.ref for account in order] for order in books.orders if len(order) > 1]
        for trap in self.traps:
            if trap.type is TrapType.TWIN_PURCHASES:
                pairs.append([ref for ref in trap.proof if ref.kind is DocumentKind.INVOICE])
        groups = list(own.values())
        for pair in pairs:
            both = [own[ref] for ref in sorted(pair)]
            documents = frozenset().union(*(group.documents for group in both))
            groups.append(Group(documents, tuple(a for group in both for a in group.accounts)))
        # Without an invoice, a movement goes only with the supplier that has its account.
        owner = {s.bank_account: Ref(DocumentKind.SUPPLIER, s.id) for s in case.suppliers}
        for payment in books.without_invoice + books.money_in:
            payee = owner.get(payment.movement.account)
            groups.append(Group(frozenset({payment.ref, payee} if payee else {payment.ref})))
        credited = {credit.note.number for a in books.accounts for credit in a.credits}
        alone = [Ref(DocumentKind.SUPPLIER, supplier.id) for supplier in case.suppliers]
        alone += [Ref(DocumentKind.BANK, m.operation_number) for m in books.no_invoice_needed]
        alone += [
            Ref(DocumentKind.CREDIT_NOTE, note.number)
            for note in case.credit_notes
            if note.number not in credited
        ]
        return groups + [Group(frozenset({ref})) for ref in alone]

    def _group(self, documents: frozenset[Ref]) -> Group | None:
        """The closest documents that have all of these, if they go together."""
        groups = self.groups[min(documents)]
        return next((group for group in groups if documents <= group.documents), None)

    def decide(self, accusation: Accusation) -> Verdict:
        return self._decide(accusation)[0]

    def _decide(self, accusation: Accusation) -> tuple[Verdict, frozenset]:
        """The verdict and what it is about: to accuse the same thing twice counts only once."""
        cited = frozenset(accusation.documents)
        if unknown := sorted(cited - self.refs.keys()):
            reason = phrase("not_in_case", documents=tuple(unknown))
            return Verdict(Result.NOT_PROVEN, (reason,)), cited
        documents = frozenset(self.refs[number] for number in cited)
        group = self._group(documents)
        if not group:
            return Verdict(Result.NOT_PROVEN, (phrase("not_together"),)), documents
        traps = [
            trap
            for trap in self.traps
            if accusation.type in ANSWERED_BY[trap.type] and trap.proof & documents
        ]
        about = frozenset().union(*(trap.proof for trap in traps)) or group.documents
        if missing := self._missing(accusation.type, documents):
            return Verdict(Result.NOT_PROVEN, (missing,)), about

        # The other documents of the same invoice are not needed, but they do no harm.
        problems = [
            error
            for error, own in self.errors
            if documents & error.point_at and documents <= own.documents
        ]
        problems.sort(key=lambda error: error.type is not accusation.type)
        for error in problems:
            if accusation.type in (error.type, *error.also_accepted):
                return Verdict(Result.PROVEN, (self.tell(error),), error), error.proof
        if problems:
            return Verdict(Result.WRONG_TYPE, (phrase("another_type"),)), problems[0].proof
        reasons = self._why_not(accusation.type, documents, group, traps)
        return Verdict(Result.NOT_PROVEN, tuple(reasons)), about

    def _missing(self, kind: ErrorType, documents: frozenset[Ref]) -> Phrase | None:
        """What the accusation lacks. It never looks for errors, so the answer is not a clue."""
        needed = LEAST_PROOF[kind]
        if sum(ref.kind is DocumentKind.INVOICE for ref in documents) < needed.invoices:
            return phrase("needs_invoice" if needed.invoices == 1 else "needs_two_invoices")
        # Money that came in is not a payment. But if somebody says that it has no invoice, it is
        # better to explain what it is.
        any_movement = kind is ErrorType.PAYMENT_WITHOUT_INVOICE
        payments = documents if any_movement else documents & self.money_out
        if sum(ref.kind is DocumentKind.BANK for ref in payments) < needed.payments:
            return phrase("needs_payment" if needed.payments == 1 else "needs_two_payments")
        return None

    # Why the documents do not prove the accusation

    def _why_not(
        self, kind: ErrorType, documents: frozenset[Ref], group: Group, traps: list[Trap]
    ) -> list[Phrase]:
        if not group.accounts:
            return [self._without_invoice(documents)]
        paid = [a for a in group.accounts if documents & (_payment_refs(a) | {a.ref})]
        reasons = [self.tell(trap) for trap in traps]
        reasons = reasons or [self._reason(kind, account) for account in paid]
        for account in group.accounts:
            for credit in account.credits:
                if _credit_refs(credit) & documents:
                    reasons.append(self._about_credit(account, credit))
        return [reason for i, reason in enumerate(reasons) if reason not in reasons[:i]]

    def _without_invoice(self, documents: frozenset[Ref]) -> Phrase:
        """Why a movement needs none. The ones that do need it are errors, so they are not here."""
        for movement in self.books.no_invoice_needed:
            number = movement.operation_number
            if Ref(DocumentKind.BANK, number) in documents:
                return phrase("no_invoice_needed", movement=number, text=movement.description)
        (money_in,) = (movement for movement in self.books.money_in if movement.ref in documents)
        return phrase("money_in", movement=money_in.ref.id)

    def _about_credit(self, account: Account, credit: Credit) -> Phrase:
        for trap in self.traps:
            if trap.type is TrapType.REFUND and _credit_refs(credit) <= trap.proof:
                return self.tell(trap)
        note, invoice = credit.note, account.invoice
        return phrase("credit_note", note=note.number, amount=note.total, invoice=invoice.number)

    def _reason(self, kind: ErrorType, account: Account) -> Phrase:
        """Why there is no error of this type in an invoice. Each reason checks that it is true."""
        invoice, payments, supplier = account.invoice, account.payments, account.supplier
        number, paid_by = invoice.number, numbers(payment.ref for payment in payments)
        settled = bool(payments) and account.outstanding == ZERO
        match kind:
            case ErrorType.WRONG_TAX if invoice.tax == right_tax(invoice):
                rate = str(invoice.tax_rate_pct)
                values = {"rate": rate, "subtotal": invoice.subtotal, "tax": invoice.tax}
                return phrase("tax_is_right", invoice=number, **values)
            case ErrorType.WRONG_AMOUNT | ErrorType.SWAPPED_DIGITS if settled:
                return phrase(
                    "amount_is_right", invoice=number, total=invoice.total, payments=paid_by
                )
            case ErrorType.PAYMENT_WITHOUT_INVOICE if payments:
                return phrase("has_invoice", invoice=number, total=invoice.total, payments=paid_by)
            case ErrorType.UNPAID_INVOICE if settled:
                return phrase("already_paid", invoice=number, payments=_amounts(payments))
            case ErrorType.DIFFERENT_BANK_ACCOUNT if supplier and not account.other_accounts:
                values = {"supplier": supplier.name, "account": supplier.bank_account}
                return phrase("right_account", documents=(number, *paid_by), **values)
            case ErrorType.LOOKALIKE_SUPPLIER if supplier:
                return phrase("approved_name", name=supplier.name, supplier=supplier.id)
        return phrase("not_enough")

    # What happened in an error or in a trap

    def tell(self, found: Error | Trap) -> Phrase:
        accounts = [account for account in self.books.accounts if account.ref in found.proof]
        if not accounts:
            (payment,) = (p for p in self.books.without_invoice if p.ref in found.proof)
            return phrase(found.type, amount=payment.amount, payment=payment.ref.id)
        if len(accounts) > 1:
            invoices = [account.invoice for account in accounts]
            return phrase(
                found.type,
                invoices=tuple(f"{i.number} ({money(i.total)})" for i in invoices),
                orders=tuple(dict.fromkeys(i.order_number for i in invoices)),
            )
        (account,) = accounts
        if isinstance(found, Trap):
            return self._tell_trap(found, account)
        return self._tell_error(found, account)

    def _tell_error(self, error: Error, account: Account) -> Phrase:
        invoice, number = account.invoice, account.invoice.number
        paid_by = numbers(payment.ref for payment in account.payments)
        match error.type:
            case ErrorType.WRONG_TAX:
                return phrase(
                    error.type,
                    invoice=number,
                    rate=str(invoice.tax_rate_pct),
                    subtotal=invoice.subtotal,
                    right=right_tax(invoice),
                    tax=invoice.tax,
                )
            case ErrorType.LOOKALIKE_SUPPLIER:
                real = account.lookalike_of
                name = invoice.supplier_name
                return phrase(
                    error.type, invoice=number, name=name, approved=real.name, supplier=real.id
                )
            case ErrorType.DIFFERENT_BANK_ACCOUNT:
                other = account.other_accounts
                return phrase(
                    error.type,
                    supplier=account.supplier.name,
                    account=account.right_account,
                    documents=numbers(other),
                    other=tuple(sorted(set(other.values()))),
                )
            case ErrorType.DUPLICATE_PAYMENT:
                payments = _amounts(account.payments + account.repeated)
                return phrase(error.type, invoice=number, total=invoice.total, payments=payments)
            case ErrorType.UNPAID_INVOICE:
                end = self.case.statement_end
                return phrase(
                    error.type, invoice=number, total=invoice.total, due=invoice.due_date, end=end
                )
        values = {"total": invoice.total, "paid": account.paid, "payments": paid_by}
        if error.type is ErrorType.SWAPPED_DIGITS:
            return phrase(error.type, invoice=number, **values)
        key = "paid_too_little" if account.outstanding > ZERO else "paid_too_much"
        return phrase(key, invoice=number, difference=error.money_at_stake, **values)

    def _tell_trap(self, trap: Trap, account: Account) -> Phrase:
        invoice, number, payments = account.invoice, account.invoice.number, account.payments
        match trap.type:
            case TrapType.SPLIT_PAYMENT:
                return phrase(
                    trap.type,
                    invoice=number,
                    count=len(payments),
                    total=invoice.total,
                    payments=_amounts(payments),
                )
            case TrapType.REFUND:
                (credit,) = (c for c in account.credits if _credit_refs(c) <= trap.proof)
                return phrase(
                    trap.type,
                    invoice=number,
                    amount=credit.note.total,
                    refund=credit.refund.ref.id,
                    note=credit.note.number,
                )
            case TrapType.NEXT_MONTH_PAYMENT:
                last = max(payments, key=lambda payment: payment.movement.date)
                return phrase(
                    trap.type,
                    invoice=number,
                    paid=last.movement.date,
                    payment=last.ref.id,
                    due=invoice.due_date,
                )
        end = self.case.statement_end
        return phrase(
            trap.type, invoice=number, owed=account.outstanding, due=invoice.due_date, end=end
        )

    # Only for a revealed case

    def score(self, accusations: Iterable[Accusation], answers: Findings) -> Score:
        found: set[Error] = set()
        false, wrong_type = set(), set()
        for accusation in accusations:
            verdict, about = self._decide(accusation)
            if verdict.error:
                found.add(verdict.error)
            elif verdict.result is Result.WRONG_TYPE:
                wrong_type.add((accusation.type, about))
            else:
                false.add((accusation.type, about))
        return Score(frozenset(found), answers.errors - found, len(false), len(wrong_type))
