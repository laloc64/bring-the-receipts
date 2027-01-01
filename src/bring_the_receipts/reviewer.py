"""Finds the errors of a case, and the traps that only look like one, from its documents alone.

It gets a ``Case``, which has nothing that the player cannot see. The generator uses it to prove
that the documents are enough: a case is good only if this finds exactly what was hidden.

It has two steps: ``reconcile`` puts each movement next to what explains it, and ``find`` looks for
errors and traps there. The judge uses both, so the rules are written only once.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from itertools import combinations

from bring_the_receipts.models import (
    Case,
    CreditNote,
    DocumentKind,
    Error,
    ErrorType,
    Findings,
    Invoice,
    Movement,
    Ref,
    Supplier,
    Trap,
    TrapType,
    cents,
)

ZERO = Decimal(0)
MAX_NAME_DISTANCE = 2
MIN_NAME_LENGTH = 6


@dataclass(frozen=True)
class Payment:
    movement: Movement

    @property
    def ref(self) -> Ref:
        return Ref(DocumentKind.BANK, self.movement.operation_number)

    @property
    def amount(self) -> Decimal:
        return -self.movement.amount


@dataclass
class Credit:
    """A credit note, with the movement that brings its money back."""

    note: CreditNote
    refund: Payment | None


@dataclass
class Account:
    """An invoice with the payments and the credit notes that belong to it."""

    invoice: Invoice
    supplier: Supplier | None  # The approved supplier with exactly this name
    lookalike_of: Supplier | None
    payments: list[Payment] = field(default_factory=list)
    repeated: list[Payment] = field(default_factory=list)
    credits: list[Credit] = field(default_factory=list)

    @property
    def ref(self) -> Ref:
        return Ref(DocumentKind.INVOICE, self.invoice.number)

    @property
    def paid(self) -> Decimal:
        return sum((payment.amount for payment in self.payments), ZERO)

    @property
    def outstanding(self) -> Decimal:
        return self.invoice.total - self.paid

    @property
    def right_account(self) -> str:
        return self.supplier.bank_account if self.supplier else self.invoice.bank_account

    @property
    def other_accounts(self) -> dict[Ref, str]:
        """The documents that have another bank account, with that account."""
        used = {self.ref: self.invoice.bank_account}
        used |= {payment.ref: payment.movement.account for payment in self.payments}
        return {ref: account for ref, account in used.items() if account != self.right_account}

    def add(self, payment: Payment) -> None:
        if self.outstanding == ZERO and payment.amount == self.invoice.total:
            self.repeated.append(payment)
        else:
            self.payments.append(payment)


@dataclass(frozen=True)
class Books:
    """Every movement of the bank, next to what explains it."""

    case: Case
    accounts: list[Account]  # The oldest invoice first
    without_invoice: list[Payment]
    no_invoice_needed: list[Movement]
    money_in: list[Payment]  # What no credit note explains

    @property
    def orders(self) -> list[list[Account]]:
        """The invoices of each order."""
        orders: dict[str, list[Account]] = {}
        for account in self.accounts:
            orders.setdefault(account.invoice.order_number, []).append(account)
        return list(orders.values())


def name_distance(a: str, b: str) -> int:
    """How many letters to add, remove or change to turn one name into the other."""
    row = list(range(len(b) + 1))
    for i, letter in enumerate(a, 1):
        previous, row[0] = row[0], i
        for j, other in enumerate(b, 1):
            change = previous + (letter != other)
            previous, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, change)
    return row[-1]


def has_swapped_digits(paid: Decimal, total: Decimal) -> bool:
    """Whether the amounts differ only in two neighbouring digits, in the other order."""
    a, b = str(cents(paid)).replace(".", ""), str(cents(total)).replace(".", "")
    if len(a) != len(b):
        return False
    different = [i for i in range(len(a)) if a[i] != b[i]]
    if len(different) != 2 or different[1] != different[0] + 1:
        return False
    i, j = different
    return a[i] == b[j] and a[j] == b[i]


def _open_account(invoice: Invoice, suppliers: tuple[Supplier, ...]) -> Account:
    for supplier in suppliers:
        if supplier.name == invoice.supplier_name:
            return Account(invoice, supplier, None)
    near = [
        (name_distance(supplier.name.casefold(), invoice.supplier_name.casefold()), supplier.id)
        for supplier in suppliers
    ]
    distance, supplier_id = min(near)
    lookalike = next(s for s in suppliers if s.id == supplier_id)
    return Account(invoice, None, lookalike if distance <= MAX_NAME_DISTANCE else None)


def _mentions(description: str, number: str) -> bool:
    return number in description.split()


def _names(description: str, name: str) -> bool:
    """Whether the end of the description is the name, which banks often cut."""
    words = description.upper().split()
    endings = (" ".join(words[i:]) for i in range(len(words)))
    return any(len(end) >= MIN_NAME_LENGTH and name.upper().startswith(end) for end in endings)


def _needs_no_invoice(movement: Movement, case: Case) -> bool:
    return any(
        movement.account == rule.account
        and movement.description.startswith(rule.description_starts_with)
        for rule in case.no_invoice_needed
    )


def _match(payments: list[Payment], accounts: list[Account]) -> list[Payment]:
    """Put each payment in the account of its invoice, and return the ones left over."""

    def candidates(payment: Payment) -> list[Account]:
        """The invoices of whoever received the money."""
        same = [a for a in accounts if a.right_account == payment.movement.account]
        return same or [
            a for a in accounts if _names(payment.movement.description, a.invoice.supplier_name)
        ]

    # 1. The payments that name their invoice.
    left = []
    for payment in payments:
        named = [a for a in accounts if _mentions(payment.movement.description, a.invoice.number)]
        if len(named) == 1:
            named[0].add(payment)
        else:
            left.append(payment)

    # 2. The payments of exactly what an invoice still owes, oldest invoice first.
    waiting, left = left, []
    for payment in waiting:
        for account in candidates(payment):
            if account.outstanding == payment.amount and (
                account.invoice.issue_date <= payment.movement.date
            ):
                account.add(payment)
                break
        else:
            left.append(payment)

    # 3. Two payments that together are what an invoice still owes.
    for account in accounts:
        mine = [payment for payment in left if account in candidates(payment)]
        for pair in combinations(mine, 2):
            if sum((p.amount for p in pair), ZERO) == account.outstanding:
                account.payments.extend(pair)
                left = [payment for payment in left if payment not in pair]
                break

    # 4. The payments that repeat the whole amount of an invoice already paid.
    waiting, left = left, []
    for payment in waiting:
        for account in candidates(payment):
            if account.outstanding == ZERO and account.invoice.total == payment.amount:
                account.add(payment)
                break
        else:
            left.append(payment)
    return left


def _is_overdue(invoice: Invoice, case: Case) -> bool:
    return invoice.due_date <= case.statement_end


def right_tax(invoice: Invoice) -> Decimal:
    return cents(invoice.subtotal * invoice.tax_rate_pct / 100)


def _invoice_errors(account: Account, case: Case) -> list[Error]:
    errors = []
    invoice, me = account.invoice, account.ref
    payments = frozenset(payment.ref for payment in account.payments)
    repeated = frozenset(payment.ref for payment in account.repeated)

    def found(kind, proof, point_at, amount):
        errors.append(Error(kind, frozenset(proof), frozenset(point_at), abs(amount)))

    if invoice.tax != right_tax(invoice):
        found(ErrorType.WRONG_TAX, {me}, {me}, invoice.tax - right_tax(invoice))

    if account.lookalike_of:
        real = Ref(DocumentKind.SUPPLIER, account.lookalike_of.id)
        proof = {me, real} | payments
        found(ErrorType.LOOKALIKE_SUPPLIER, proof, {me} | payments, invoice.total)
    elif account.supplier and account.other_accounts:
        real = Ref(DocumentKind.SUPPLIER, account.supplier.id)
        proof = {me, real} | payments
        found(ErrorType.DIFFERENT_BANK_ACCOUNT, proof, {me} | payments, account.paid)

    if repeated:
        extra = sum((payment.amount for payment in account.repeated), ZERO)
        proof = {me} | payments | repeated
        found(ErrorType.DUPLICATE_PAYMENT, proof, proof, extra)

    overdue = _is_overdue(invoice, case)
    if not payments:
        if overdue:
            found(ErrorType.UNPAID_INVOICE, {me}, {me}, invoice.total)
    elif account.outstanding < ZERO or (account.outstanding > ZERO and overdue):
        swapped = len(payments) == 1 and has_swapped_digits(account.paid, invoice.total)
        kind = ErrorType.SWAPPED_DIGITS if swapped else ErrorType.WRONG_AMOUNT
        found(kind, {me} | payments, {me} | payments, account.outstanding)
    return errors


def _duplicate_invoices(orders: list[list[Account]]) -> list[Error]:
    """Each order is invoiced only once, so the second invoice of an order is an error."""
    errors = []
    for first, *others in orders:
        if others:
            accounts = [first, *others]
            proof = {account.ref for account in accounts}
            proof |= {payment.ref for account in accounts for payment in account.payments}
            extra = sum((account.invoice.total for account in others), ZERO)
            refs = frozenset(proof)
            errors.append(Error(ErrorType.DUPLICATE_INVOICE, refs, refs, extra))
    return errors


def _traps(accounts: list[Account], case: Case) -> list[Trap]:
    """``accounts`` has only the invoices that do not share their order with another one."""
    traps = []
    # An invoice paid twice is an error, so its payments are not a trap.
    settled = [a for a in accounts if a.outstanding == ZERO and a.payments and not a.repeated]

    def found(kind, *refs):
        traps.append(Trap(kind, frozenset(refs)))

    for account in settled:
        refs = [payment.ref for payment in account.payments]
        if len(refs) > 1:
            found(TrapType.SPLIT_PAYMENT, account.ref, *refs)
        dates = [payment.movement.date for payment in account.payments]
        if case.last_day < max(dates) <= account.invoice.due_date:
            found(TrapType.NEXT_MONTH_PAYMENT, account.ref, *refs)

    for account in accounts:
        if account.outstanding > ZERO and not _is_overdue(account.invoice, case):
            refs = [payment.ref for payment in account.payments]
            found(TrapType.NOT_DUE_YET, account.ref, *refs)

    # Their orders are different, so two equal invoices are two purchases.
    for a, b in combinations(settled, 2):
        if (
            a.invoice.supplier_name == b.invoice.supplier_name
            and a.invoice.lines == b.invoice.lines
        ):
            refs = [payment.ref for account in (a, b) for payment in account.payments]
            found(TrapType.TWIN_PURCHASES, a.ref, b.ref, *refs)

    for account in settled:
        for credit in account.credits:
            if credit.refund:
                refs = [payment.ref for payment in account.payments]
                note = Ref(DocumentKind.CREDIT_NOTE, credit.note.number)
                found(TrapType.REFUND, account.ref, note, credit.refund.ref, *refs)
    return traps


def _credits(note: CreditNote, account: Account) -> bool:
    invoice = account.invoice
    return (note.invoice_number, note.supplier_name) == (invoice.number, invoice.supplier_name)


def _refunds(refund: Payment, note: CreditNote, account: Account) -> bool:
    movement = refund.movement
    return (
        movement.amount == note.total
        and movement.account == account.right_account
        and movement.date >= note.issue_date
    )


def reconcile(case: Case) -> Books:
    accounts = [
        _open_account(invoice, case.suppliers)
        for invoice in sorted(case.invoices, key=lambda i: (i.issue_date, i.number))
    ]
    exempt = [m for m in case.bank if _needs_no_invoice(m, case)]
    movements = [Payment(m) for m in case.bank if not _needs_no_invoice(m, case)]
    left = _match([m for m in movements if m.amount > ZERO], accounts)
    money_in = [m for m in movements if m.amount < ZERO]
    for note in case.credit_notes:
        account = next((a for a in accounts if _credits(note, a)), None)
        if account:
            refund = next((m for m in money_in if _refunds(m, note, account)), None)
            account.credits.append(Credit(note, refund))
            if refund:
                money_in.remove(refund)
    return Books(case, accounts, left, exempt, money_in)


def find(books: Books) -> Findings:
    errors = [error for account in books.accounts for error in _invoice_errors(account, books.case)]
    errors += _duplicate_invoices(books.orders)
    for payment in books.without_invoice:
        refs = frozenset({payment.ref})
        errors.append(Error(ErrorType.PAYMENT_WITHOUT_INVOICE, refs, refs, payment.amount))
    alone = [same_order[0] for same_order in books.orders if len(same_order) == 1]
    return Findings(frozenset(errors), frozenset(_traps(alone, books.case)))


def review(case: Case) -> Findings:
    return find(reconcile(case))
