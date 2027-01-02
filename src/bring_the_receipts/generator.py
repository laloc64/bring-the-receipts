"""Creates a case with hidden errors and traps. No AI and no internet: only a seed.

The errors are hidden in drafts without numbers. Everything is sorted and numbered at the end, so
the position or the number of a document says nothing about it.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from bring_the_receipts.documents import read_case, write_case
from bring_the_receipts.models import (
    Case,
    CreditNote,
    DocumentKind,
    Error,
    ErrorType,
    Findings,
    Invoice,
    Line,
    Movement,
    NoInvoiceNeeded,
    Ref,
    Size,
    Supplier,
    Trap,
    TrapType,
    cents,
)
from bring_the_receipts.names import CATALOGS, COMPANIES, STRANGERS, SUPPLIERS
from bring_the_receipts.reviewer import has_swapped_digits, review
from bring_the_receipts.rng import Rng

# Add 1 if the same seed gives different files: the revealed cases are created again to check them.
GENERATOR_VERSION = 2

MAX_ATTEMPTS = 50
FIRST_MONTH, MONTHS = 2025 * 12, 24
STATEMENT_END_DAY = 20  # Of the next month
LAST_ISSUE_DAY = 24  # Leaves some working days to pay within the month
# Whatever the day of issue, 15 days end before the statement does, and 60 days end after it.
PAYMENT_TERMS = [15, 30, 45, 60]
BANK_NAME_LENGTH = 18
MENTION_PERCENT = 40
MIN_DIFFERENCE = Decimal(9)
TAX_RATES = [Decimal(rate) for rate in ("5", "6", "7.5", "8", "10")]


@dataclass(frozen=True)
class Plan:
    suppliers: tuple[int, int]
    invoices: tuple[int, int]
    errors: tuple[int, int]
    traps: tuple[int, int]
    sales: tuple[int, int]
    error_types: tuple[ErrorType, ...] = tuple(ErrorType)
    trap_types: tuple[TrapType, ...] = tuple(TrapType)


# What anybody can understand without knowing accounting.
EASY_ERRORS = (
    ErrorType.DUPLICATE_PAYMENT,
    ErrorType.WRONG_AMOUNT,
    ErrorType.SWAPPED_DIGITS,
    ErrorType.PAYMENT_WITHOUT_INVOICE,
    ErrorType.DIFFERENT_BANK_ACCOUNT,
    ErrorType.LOOKALIKE_SUPPLIER,
)
PLANS = {
    # With these sales, the bank statement always fits in one page.
    Size.TINY: Plan((4, 5), (6, 6), (3, 3), (1, 1), (2, 3), EASY_ERRORS, (TrapType.SPLIT_PAYMENT,)),
    Size.SMALL: Plan((6, 8), (14, 18), (3, 4), (2, 2), (8, 12)),
    Size.LARGE: Plan((18, 20), (50, 60), (9, 12), (4, 6), (25, 35)),
}

# If two of these were in the same supplier, a payment could be explained in more than one way.
ONE_PER_SUPPLIER = {
    ErrorType.DUPLICATE_PAYMENT,
    ErrorType.DUPLICATE_INVOICE,
    ErrorType.WRONG_AMOUNT,
    ErrorType.SWAPPED_DIGITS,
    ErrorType.PAYMENT_WITHOUT_INVOICE,
    ErrorType.UNPAID_INVOICE,
    TrapType.SPLIT_PAYMENT,
    TrapType.NOT_DUE_YET,
}


@dataclass(frozen=True)
class Generated:
    case: Case
    answers: Findings
    discarded: int  # Attempts before this one


# Drafts, without numbers. They are compared by identity.


@dataclass(eq=False)
class DraftSupplier:
    name: str
    catalog: str
    tax_id: str
    account: str


@dataclass(eq=False)
class DraftOrder:
    """Two invoices of the same order share this object."""

    day: date


@dataclass(eq=False)
class DraftInvoice:
    supplier: DraftSupplier
    name: str
    tax_id: str
    account: str
    issued: date
    due: date
    lines: tuple[Line, ...]
    subtotal: Decimal
    tax: Decimal
    order: DraftOrder

    @property
    def total(self) -> Decimal:
        return self.subtotal + self.tax


@dataclass(eq=False)
class DraftCreditNote:
    invoice: DraftInvoice
    issued: date
    subtotal: Decimal
    tax: Decimal


@dataclass(eq=False)
class DraftMovement:
    date: date
    account: str
    amount: Decimal
    text: str = ""
    payee: str = ""
    invoice: DraftInvoice | None = None  # Only if the description says its number


Draft = DraftSupplier | DraftInvoice | DraftCreditNote | DraftMovement


@dataclass
class HiddenError:
    type: ErrorType
    proof: list[Draft]
    point_at: list[Draft]
    money_at_stake: Decimal


@dataclass
class HiddenTrap:
    type: TrapType
    proof: list[Draft]


@dataclass
class Builder:
    rng: Rng
    size: Size
    clean: bool
    suppliers: list[DraftSupplier] = field(default_factory=list)
    invoices: list[DraftInvoice] = field(default_factory=list)
    notes: list[DraftCreditNote] = field(default_factory=list)
    bank: list[DraftMovement] = field(default_factory=list)
    errors: list[HiddenError] = field(default_factory=list)
    traps: list[HiddenTrap] = field(default_factory=list)

    def __post_init__(self) -> None:
        rng = self.rng
        self.plan = PLANS[self.size]
        month = FIRST_MONTH + rng.integer(0, MONTHS - 1)
        self.first_day = date(month // 12, month % 12 + 1, 1)
        next_month = date((month + 1) // 12, (month + 1) % 12 + 1, 1)
        self.last_day = next_month - timedelta(days=1)
        self.statement_end = next_month.replace(day=STATEMENT_END_DAY)
        self.tax_rate = rng.choice(TAX_RATES)
        # The false accounts come from the same list, so they look like any other.
        self.free_accounts = [f"FAKE-0000-{number:04}" for number in range(1000, 10000)]
        self.free_tax_ids = [f"FAKE-TAX-{number:04}" for number in range(1000, 10000)]
        self.free_strangers = list(STRANGERS)
        self.company = rng.choice(COMPANIES)
        self.company_account = self.take(self.free_accounts)
        self.exempt = {
            meaning: NoInvoiceNeeded(text, self.take(self.free_accounts), meaning)
            for text, meaning in (
                ("CARD SALES", "Sales to customers"),
                ("PAYROLL", "Wages of the employees"),
                ("BANK FEE", "Fees of the bank"),
            )
        }

    def take(self, free: list[str]) -> str:
        return free.pop(self.rng.integer(0, len(free) - 1))

    def money(self, low: int, high: int) -> Decimal:
        """A random amount, from its limits in cents."""
        return cents(Decimal(self.rng.integer(low, high)) / 100)

    def workday(self, first: date, last: date) -> date:
        days = [first + timedelta(days=i) for i in range((last - first).days + 1)]
        return self.rng.choice([day for day in days if day.weekday() < 5])

    def tax_of(self, subtotal: Decimal) -> Decimal:
        return cents(subtotal * self.tax_rate / 100)

    # The parts of a case

    def add_suppliers(self) -> None:
        for name, catalog in self.rng.sample(SUPPLIERS, self.rng.integer(*self.plan.suppliers)):
            tax_id, account = self.take(self.free_tax_ids), self.take(self.free_accounts)
            self.suppliers.append(DraftSupplier(name, catalog, tax_id, account))

    def add_invoice(
        self,
        supplier: DraftSupplier,
        earliest_due: date = date.min,
        latest_due: date = date.max,
    ) -> DraftInvoice:
        """The limits change only the payment term: the day of issue would be a clue."""
        rng = self.rng
        issued = self.first_day.replace(day=rng.integer(1, LAST_ISSUE_DAY))
        dues = [issued + timedelta(days=days) for days in PAYMENT_TERMS]
        due = rng.choice([day for day in dues if earliest_due <= day <= latest_due])
        lines = []
        for text, low, high in rng.sample(CATALOGS[supplier.catalog], rng.integer(1, 3)):
            quantity, price = rng.integer(1, 12), self.money(low, high)
            lines.append(Line(text, quantity, price, quantity * price))
        subtotal = sum((line.amount for line in lines), Decimal(0))
        invoice = DraftInvoice(
            supplier,
            supplier.name,
            supplier.tax_id,
            supplier.account,
            issued,
            due,
            tuple(lines),
            subtotal,
            self.tax_of(subtotal),
            DraftOrder(issued - timedelta(days=rng.integer(1, 12))),
        )
        self.invoices.append(invoice)
        return invoice

    def add_equal_invoices(self, supplier: DraftSupplier) -> tuple[DraftInvoice, DraftInvoice]:
        """Two invoices that differ only in their numbers and dates, the oldest one first."""
        first, second = self.add_invoice(supplier), self.add_invoice(supplier)
        while first.issued == second.issued:
            self.invoices.remove(second)
            second = self.add_invoice(supplier)
        second.lines, second.subtotal, second.tax = first.lines, first.subtotal, first.tax
        return (first, second) if first.issued < second.issued else (second, first)

    def pay(
        self,
        invoice: DraftInvoice,
        amount: Decimal | None = None,
        day: date | None = None,
        account: str | None = None,
        clear: bool = False,
        mention: bool = False,
    ) -> DraftMovement:
        """``clear``: the description says the supplier or the number of the invoice."""
        first = invoice.issued + timedelta(days=1)
        day = day or self.workday(first, min(self.last_day, invoice.due))
        movement = DraftMovement(
            day,
            account or invoice.account,
            -(invoice.total if amount is None else amount),
            payee=invoice.name,
        )
        self.describe(movement, clear)
        if mention or self.rng.chance(MENTION_PERCENT):
            movement.invoice = invoice
        self.bank.append(movement)
        return movement

    def describe(self, movement: DraftMovement, clear: bool) -> None:
        if not clear and self.rng.chance(40):
            movement.text = f"ONLINE PMT {self.rng.integer(10000, 99999)}"
        else:
            movement.text = f"TRF {movement.payee.upper()[:BANK_NAME_LENGTH].strip()}"

    def add_usual_movements(self) -> None:
        sales, payroll, fees = self.exempt.values()

        def add(rule, day, amount, text):
            self.bank.append(
                DraftMovement(day, rule.account, amount, f"{rule.description_starts_with} {text}")
            )

        for _ in range(self.rng.integer(*self.plan.sales)):
            day = self.workday(self.first_day, self.statement_end)
            low, high = (150000, 690000) if self.size is Size.LARGE else (90000, 480000)
            add(sales, day, self.money(low, high), f"{self.rng.integer(1000, 9999)}")
        wages = self.money(280000, 620000)
        middle = self.first_day.replace(day=15)
        for day in (middle, self.last_day, self.statement_end.replace(day=15)):
            add(payroll, day, -(wages + self.money(0, 40000)), f"{day:%Y-%m}")
        for day in (self.last_day, self.statement_end):
            add(fees, day, -self.money(900, 4500), "TRANSFERS")
        add(fees, self.first_day, -self.money(1200, 3800), "MONTHLY")

    # Errors

    def hide_error(self, kind: ErrorType, supplier: DraftSupplier) -> None:
        getattr(self, f"hide_{kind}")(supplier)

    def error(self, kind, proof, point_at, amount) -> None:
        self.errors.append(HiddenError(kind, proof, point_at, abs(amount)))

    def hide_duplicate_payment(self, supplier: DraftSupplier) -> None:
        invoice = self.add_invoice(supplier)
        first = self.pay(invoice)
        after = first.date + timedelta(days=1)
        last = min(first.date + timedelta(days=20), self.statement_end)
        second = self.pay(invoice, day=self.workday(after, last))
        proof = [invoice, first, second]
        self.error(ErrorType.DUPLICATE_PAYMENT, proof, proof, invoice.total)

    def hide_duplicate_invoice(self, supplier: DraftSupplier) -> None:
        first, second = self.add_equal_invoices(supplier)
        second.order = first.order  # Nothing else tells it from two equal purchases
        proof = [first, second, self.pay(first), self.pay(second)]
        self.error(ErrorType.DUPLICATE_INVOICE, proof, proof, second.total)

    def hide_wrong_amount(self, supplier: DraftSupplier) -> None:
        while True:
            invoice = self.add_invoice(supplier, latest_due=self.statement_end)
            change = self.part_of(invoice)
            paid = invoice.total + (change if self.rng.chance(50) else -change)
            if change >= MIN_DIFFERENCE and not has_swapped_digits(paid, invoice.total):
                break
            self.invoices.remove(invoice)
        self.pay_wrong(ErrorType.WRONG_AMOUNT, invoice, paid)

    def part_of(self, invoice: DraftInvoice) -> Decimal:
        """What a wrong payment adds or lacks, and what an invoice that is not due still owes.

        Both use it so that only the due date tells them apart.
        """
        return cents(invoice.total * self.rng.integer(3, 25) / 100) + self.money(0, 99)

    def hide_swapped_digits(self, supplier: DraftSupplier) -> None:
        while True:
            invoice = self.add_invoice(supplier, latest_due=self.statement_end)
            digits = str(invoice.total).replace(".", "")
            options = []
            for i in range(len(digits) - 1):
                swapped = digits[:i] + digits[i + 1] + digits[i] + digits[i + 2 :]
                amount = cents(Decimal(swapped) / 100)
                if swapped[0] != "0" and abs(amount - invoice.total) >= MIN_DIFFERENCE:
                    options.append(amount)
            if options:
                break
            self.invoices.remove(invoice)
        self.pay_wrong(ErrorType.SWAPPED_DIGITS, invoice, self.rng.choice(options))

    def pay_wrong(self, kind: ErrorType, invoice: DraftInvoice, paid: Decimal) -> None:
        # Without the number of the invoice, it could be a payment for something else.
        payment = self.pay(invoice, amount=paid, mention=True)
        self.error(kind, [invoice, payment], [invoice, payment], paid - invoice.total)

    def hide_payment_without_invoice(self, supplier: DraftSupplier) -> None:
        if self.rng.chance(50):
            payee, account, clear = supplier.name, supplier.account, False
        else:
            payee, account = self.take(self.free_strangers), self.take(self.free_accounts)
            clear = True
        day = self.workday(self.first_day + timedelta(days=2), self.last_day)
        payment = DraftMovement(day, account, -self.money(12000, 260000), payee=payee)
        self.describe(payment, clear)
        self.bank.append(payment)
        self.error(ErrorType.PAYMENT_WITHOUT_INVOICE, [payment], [payment], payment.amount)

    def hide_unpaid_invoice(self, supplier: DraftSupplier) -> None:
        invoice = self.add_invoice(supplier, latest_due=self.statement_end)
        self.error(ErrorType.UNPAID_INVOICE, [invoice], [invoice], invoice.total)

    def hide_different_bank_account(self, supplier: DraftSupplier) -> None:
        invoice = self.add_invoice(supplier)
        account = self.take(self.free_accounts)
        if self.rng.chance(50):
            invoice.account = account  # The invoice asks for it
        payment = self.pay(invoice, account=account, clear=True)
        proof = [invoice, payment, supplier]
        self.error(ErrorType.DIFFERENT_BANK_ACCOUNT, proof, [invoice, payment], invoice.total)

    def hide_lookalike_supplier(self, supplier: DraftSupplier) -> None:
        invoice = self.add_invoice(supplier)
        invoice.name = self.lookalike(supplier.name)
        invoice.tax_id = self.take(self.free_tax_ids)
        invoice.account = self.take(self.free_accounts)
        payment = self.pay(invoice)
        proof = [invoice, payment, supplier]
        self.error(ErrorType.LOOKALIKE_SUPPLIER, proof, [invoice, payment], invoice.total)

    def lookalike(self, name: str) -> str:
        """Change the first word: swap two letters, or remove, repeat or change one."""
        rng, end = self.rng, name.index(" ")
        while True:
            i = rng.integer(1, end - 2)
            a, b = name[i], name[i + 1]
            options = [
                name[:i] + b + a + name[i + 2 :],
                name[:i] + name[i + 1 :],
                name[:i] + a + name[i:],
            ]
            twins = {"i": "l", "l": "i", "m": "n", "n": "m", "e": "a", "a": "e", "u": "o"}
            if a in twins:
                options.append(name[:i] + twins[a] + name[i + 1 :])
            if (new := rng.choice(options)) != name:
                return new

    def hide_wrong_tax(self, supplier: DraftSupplier) -> None:
        while True:
            invoice = self.add_invoice(supplier)
            right = invoice.tax
            other = self.rng.choice([rate for rate in TAX_RATES if rate != self.tax_rate])
            invoice.tax = cents(invoice.subtotal * other / 100)
            if abs(invoice.tax - right) >= 1:
                break
            self.invoices.remove(invoice)
        self.pay(invoice)
        self.error(ErrorType.WRONG_TAX, [invoice], [invoice], invoice.tax - right)

    # Traps

    def hide_trap(self, kind: TrapType, supplier: DraftSupplier) -> None:
        proof = getattr(self, f"hide_{kind}")(supplier)
        self.traps.append(HiddenTrap(kind, proof))

    def hide_twin_purchases(self, supplier: DraftSupplier) -> list[Draft]:
        first, second = self.add_equal_invoices(supplier)
        return [first, second, self.pay(first), self.pay(second)]

    def hide_split_payment(self, supplier: DraftSupplier) -> list[Draft]:
        invoice = self.add_invoice(supplier)
        part = cents(invoice.total * self.rng.choice([30, 40, 50, 60, 70]) / 100)
        first = self.pay(invoice, amount=part)
        while True:
            second = self.pay(invoice, amount=invoice.total - part)
            if second.date != first.date:
                return [invoice, first, second]
            self.bank.remove(second)

    def hide_refund(self, supplier: DraftSupplier) -> list[Draft]:
        invoice = self.add_invoice(supplier)
        payment = self.pay(invoice)
        line = self.rng.choice(invoice.lines)
        subtotal = self.rng.integer(1, line.quantity) * line.unit_price
        issued = payment.date + timedelta(days=self.rng.integer(1, 5))
        note = DraftCreditNote(invoice, issued, subtotal, self.tax_of(subtotal))
        self.notes.append(note)
        day = self.workday(issued + timedelta(days=1), issued + timedelta(days=9))
        refund = DraftMovement(day, supplier.account, note.subtotal + note.tax, payee=supplier.name)
        refund.text = f"TRF IN {supplier.name.upper()[:BANK_NAME_LENGTH].strip()}"
        self.bank.append(refund)
        return [invoice, payment, note, refund]

    def hide_next_month_payment(self, supplier: DraftSupplier) -> list[Draft]:
        first = self.last_day + timedelta(days=1)
        # A week always has a working day.
        invoice = self.add_invoice(supplier, earliest_due=self.last_day + timedelta(days=7))
        day = self.workday(first, min(invoice.due, self.statement_end))
        return [invoice, self.pay(invoice, day=day)]

    def hide_not_due_yet(self, supplier: DraftSupplier) -> list[Draft]:
        not_due = self.statement_end + timedelta(days=1)
        if self.rng.chance(50):
            return [self.add_invoice(supplier, earliest_due=not_due)]
        while True:
            invoice = self.add_invoice(supplier, earliest_due=not_due)
            owed = self.part_of(invoice)
            paid = invoice.total - owed
            if owed >= MIN_DIFFERENCE and not has_swapped_digits(paid, invoice.total):
                # Without the number of the invoice, it could be a payment for something else.
                return [invoice, self.pay(invoice, amount=paid, mention=True)]
            self.invoices.remove(invoice)

    # The whole case

    def choose_kinds(self, kinds: Sequence, count: int) -> list:
        """Every kind once before repeating any."""
        chosen = self.rng.sample(kinds, min(count, len(kinds)))
        return chosen + [self.rng.choice(kinds) for _ in range(count - len(chosen))]

    def build(self) -> None:
        rng, plan = self.rng, self.plan
        self.add_suppliers()
        errors = []
        if not self.clean:
            errors = self.choose_kinds(plan.error_types, rng.integer(*plan.errors))
        traps = self.choose_kinds(plan.trap_types, rng.integer(*plan.traps))
        alone = rng.sample(self.suppliers, len(self.suppliers))
        copied = rng.sample(self.suppliers, len(self.suppliers))
        for kind in errors + traps:
            if kind in ONE_PER_SUPPLIER:
                supplier = alone.pop()
            elif kind is ErrorType.LOOKALIKE_SUPPLIER:
                supplier = copied.pop()
            else:
                supplier = rng.choice(self.suppliers)
            hide = self.hide_error if isinstance(kind, ErrorType) else self.hide_trap
            hide(kind, supplier)
        # Every invoice until here hides something: at least as many must be normal. In a tiny case
        # there is not always room for them, and two or three are normal.
        fewest, most = plan.invoices
        target = rng.integer(max(fewest, min(2 * len(self.invoices), most)), most)
        while len(self.invoices) < target:
            self.pay(self.add_invoice(rng.choice(self.suppliers)))
        self.add_usual_movements()

    def finish(self, case_id: str, sealed: bool, seed: str) -> tuple[Case, Findings]:
        """Sort and number everything, and turn the drafts into documents."""
        rng = self.rng
        refs: dict[int, Ref] = {}

        def add_ref(draft: Draft, kind: DocumentKind, number: str) -> str:
            refs[id(draft)] = Ref(kind, number)
            return number

        suppliers = []
        for i, draft in enumerate(sorted(self.suppliers, key=lambda s: s.name), 1):
            email = f"billing@{draft.name.split()[0].lower()}.example"
            number = add_ref(draft, DocumentKind.SUPPLIER, f"S{i:02}")
            suppliers.append(Supplier(number, draft.name, draft.tax_id, draft.account, email))

        # Each supplier has its own series, with the gaps of its other customers.
        blocks = rng.sample(range(10, 100), len(self.suppliers))
        latest = {id(s): block * 100 for s, block in zip(self.suppliers, blocks, strict=True)}
        self.invoices = rng.sample(self.invoices, len(self.invoices))
        self.invoices.sort(key=lambda i: i.issued)

        # The company numbers its orders as it makes them, some days before each invoice.
        orders: dict[int, str] = {}
        latest_order = rng.integer(1000, 8000)
        for draft in sorted(self.invoices, key=lambda i: i.order.day):
            if id(draft.order) not in orders:
                latest_order += rng.integer(1, 6)
                orders[id(draft.order)] = f"PO-{latest_order}"

        invoices = []
        for draft in self.invoices:
            series = id(draft.supplier)
            latest[series] += rng.integer(1, 7)
            initials = "".join(word[0] for word in draft.supplier.name.split())
            invoices.append(
                Invoice(
                    add_ref(draft, DocumentKind.INVOICE, f"{initials}-{latest[series]}"),
                    orders[id(draft.order)],
                    draft.name,
                    draft.tax_id,
                    draft.issued,
                    draft.due,
                    draft.account,
                    draft.lines,
                    draft.subtotal,
                    self.tax_rate,
                    draft.tax,
                    draft.total,
                )
            )
        invoices.sort(key=lambda i: (i.issue_date, i.number))

        notes = []
        for i, draft in enumerate(sorted(self.notes, key=lambda n: n.issued), 1):
            notes.append(
                CreditNote(
                    add_ref(draft, DocumentKind.CREDIT_NOTE, f"CN-{i:03}"),
                    draft.invoice.name,
                    refs[id(draft.invoice)].id,
                    draft.issued,
                    "Part of the order was cancelled",
                    draft.subtotal,
                    draft.tax,
                    draft.subtotal + draft.tax,
                )
            )

        self.bank = rng.sample(self.bank, len(self.bank))
        self.bank.sort(key=lambda m: m.date)
        lowest = running = Decimal(0)
        for draft in self.bank:
            running += draft.amount
            lowest = min(lowest, running)
        balance = opening = self.money(400000, 1800000) - lowest
        bank = []
        for i, draft in enumerate(self.bank, 1):
            number = add_ref(draft, DocumentKind.BANK, f"OP-{i:03}")
            balance += draft.amount
            text = draft.text
            if draft.invoice:
                text = f"TRF INV {refs[id(draft.invoice)].id}"
            movement = Movement(number, draft.date, text, draft.account, draft.amount, balance)
            bank.append(movement)

        case = Case(
            id=case_id,
            generator_version=GENERATOR_VERSION,
            size=self.size,
            sealed=sealed,
            seed=None if sealed else seed,
            company=self.company,
            company_account=self.company_account,
            currency="USD",
            first_day=self.first_day,
            last_day=self.last_day,
            statement_end=self.statement_end,
            opening_balance=opening,
            no_invoice_needed=tuple(self.exempt.values()),
            suppliers=tuple(suppliers),
            invoices=tuple(invoices),
            credit_notes=tuple(notes),
            bank=tuple(bank),
        )

        def find(drafts: list[Draft]) -> frozenset[Ref]:
            return frozenset(refs[id(draft)] for draft in drafts)

        answers = Findings(
            frozenset(
                Error(e.type, find(e.proof), find(e.point_at), e.money_at_stake)
                for e in self.errors
            ),
            frozenset(Trap(t.type, find(t.proof)) for t in self.traps),
        )
        return case, answers


def generate(seed: str, size: Size, case_id: str, *, clean=False, sealed=False) -> Generated:
    """Create a case. The reviewer must find exactly what was hidden, or another one is tried."""
    for attempt in range(MAX_ATTEMPTS):
        builder = Builder(Rng(seed, size, clean, attempt), size, clean)
        builder.build()
        case, answers = builder.finish(case_id, sealed, seed)
        # The reviewer reads the files, so nothing that is not written there can help it.
        if review(read_case(write_case(case))) == answers:
            return Generated(case, answers, attempt)
    raise RuntimeError(f"no good case in {MAX_ATTEMPTS} attempts")
