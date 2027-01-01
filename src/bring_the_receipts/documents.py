"""How a case is saved: the only module that knows the file formats of the documents."""

from __future__ import annotations

import csv
import io
import json
from collections.abc import Iterable
from datetime import date
from decimal import Decimal

from bring_the_receipts.models import (
    Accusation,
    Case,
    CreditNote,
    ErrorType,
    Invoice,
    Line,
    Movement,
    NoInvoiceNeeded,
    Size,
    Supplier,
)

RULES = [
    "The list of suppliers has every approved supplier, with its only approved bank account.",
    "The case has every invoice received for this month. Before it, nothing was pending.",
    "Every invoice has the number of its order, and each order is invoiced only once.",
    "The case has every credit note received. Its money comes back to the bank.",
    "The bank statement has every movement from first_day to statement_end. Cite each one by its "
    "operation number.",
    "In the bank statement, the account is the other side of the movement: who receives the "
    "money if the amount is negative, and who sends it if the amount is positive.",
    "Every payment needs an invoice, except the movements in no_invoice_needed.",
    "These are never an error: the sales, the wages and the bank fees of no_invoice_needed, and "
    "the day of any movement, such as a weekend, the next month or after the due date.",
    "An invoice can be paid in parts.",
    "An invoice that is not fully paid is an error only if its due date is not after "
    "statement_end.",
    "Tax is the subtotal by the tax rate of the invoice, rounded to cents with half a cent up.",
    "A case can have several errors or none. Accuse only what these documents prove.",
]
ERROR_TYPES = {
    "duplicate_payment": "The same invoice was paid twice.",
    "duplicate_invoice": "Two invoices charge the same order, and both were paid.",
    "wrong_amount": "The amount paid is not the total of the invoice.",
    "swapped_digits": "The amount paid has two neighbouring digits of the total swapped.",
    "payment_without_invoice": "Nothing in the documents justifies the payment.",
    "unpaid_invoice": "The invoice is past its due date and has no payment.",
    "different_bank_account": "An invoice was paid in an account that is not the approved one.",
    "lookalike_supplier": "The supplier is not approved, but its name is almost that of one.",
    "wrong_tax": "The tax of the invoice does not match its subtotal and its tax rate.",
}

# In a case with PDF files, these CSV files are private until the answers are revealed.
REPLACED_BY_PDF = ("bank.csv", "credit_notes.csv", "invoice_lines.csv", "invoices.csv")
BANK_PDF = "bank-statement.pdf"
DATA_FILES = ("case.json", "suppliers.csv", *REPLACED_BY_PDF)

INVOICE_COLUMNS = [
    "invoice_number",
    "order_number",
    "supplier_name",
    "supplier_tax_id",
    "issue_date",
    "due_date",
    "bank_account",
    "subtotal",
    "tax_rate_pct",
    "tax",
    "total",
]
LINE_COLUMNS = ["invoice_number", "description", "quantity", "unit_price", "amount"]
SUPPLIER_COLUMNS = ["supplier_id", "name", "tax_id", "bank_account", "email"]
CREDIT_NOTE_COLUMNS = [
    "credit_note_number",
    "supplier_name",
    "invoice_number",
    "issue_date",
    "reason",
    "subtotal",
    "tax",
    "total",
]
BANK_COLUMNS = ["operation_number", "date", "description", "account", "amount", "balance"]


def to_json(data: object) -> bytes:
    return (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def _to_csv(columns: list[str], rows: Iterable[Iterable[object]]) -> bytes:
    text = io.StringIO(newline="")
    writer = csv.writer(text, lineterminator="\n")
    writer.writerow(columns)
    writer.writerows(rows)
    return text.getvalue().encode("utf-8")


def _from_csv(content: bytes) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(content.decode("utf-8"), newline="")))


def write_case(case: Case) -> dict[str, bytes]:
    """Return the content of each file of the case."""
    about = {
        "case_id": case.id,
        "generator_version": case.generator_version,
        "size": case.size,
        "sealed": case.sealed,
        "seed": case.seed,
        "company": {"name": case.company, "bank_account": case.company_account},
        "currency": case.currency,
        "first_day": case.first_day.isoformat(),
        "last_day": case.last_day.isoformat(),
        "statement_end": case.statement_end.isoformat(),
        "opening_balance": str(case.opening_balance),
        "no_invoice_needed": [
            {
                "description_starts_with": rule.description_starts_with,
                "account": rule.account,
                "meaning": rule.meaning,
            }
            for rule in case.no_invoice_needed
        ],
        "rules": RULES,
        "error_types": ERROR_TYPES,
    }
    if case.seed is None:
        del about["seed"]
    return {
        "case.json": to_json(about),
        "suppliers.csv": _to_csv(
            SUPPLIER_COLUMNS,
            ((s.id, s.name, s.tax_id, s.bank_account, s.email) for s in case.suppliers),
        ),
        "invoices.csv": _to_csv(
            INVOICE_COLUMNS,
            (
                (
                    i.number,
                    i.order_number,
                    i.supplier_name,
                    i.supplier_tax_id,
                    i.issue_date,
                    i.due_date,
                    i.bank_account,
                    i.subtotal,
                    i.tax_rate_pct,
                    i.tax,
                    i.total,
                )
                for i in case.invoices
            ),
        ),
        "invoice_lines.csv": _to_csv(
            LINE_COLUMNS,
            (
                (i.number, line.description, line.quantity, line.unit_price, line.amount)
                for i in case.invoices
                for line in i.lines
            ),
        ),
        "credit_notes.csv": _to_csv(
            CREDIT_NOTE_COLUMNS,
            (
                (
                    n.number,
                    n.supplier_name,
                    n.invoice_number,
                    n.issue_date,
                    n.reason,
                    n.subtotal,
                    n.tax,
                    n.total,
                )
                for n in case.credit_notes
            ),
        ),
        "bank.csv": _to_csv(
            BANK_COLUMNS,
            (
                (m.operation_number, m.date, m.description, m.account, m.amount, m.balance)
                for m in case.bank
            ),
        ),
    }


def invoice_pdf(position: int) -> str:
    return f"invoice-{position:03}.pdf"


def credit_note_pdf(position: int) -> str:
    return f"credit-note-{position:03}.pdf"


def pdf_names(case: Case) -> set[str]:
    """The invoices and the credit notes are numbered by date, as they are in the case."""
    invoices = {invoice_pdf(i) for i in range(1, len(case.invoices) + 1)}
    notes = {credit_note_pdf(i) for i in range(1, len(case.credit_notes) + 1)}
    return {BANK_PDF} | invoices | notes


def read_case(files: dict[str, bytes]) -> Case:
    """Read a case again from the content of its files, and from nothing else."""
    about = json.loads(files["case.json"])
    lines: dict[str, list[Line]] = {}
    for row in _from_csv(files["invoice_lines.csv"]):
        line = Line(
            row["description"],
            int(row["quantity"]),
            Decimal(row["unit_price"]),
            Decimal(row["amount"]),
        )
        lines.setdefault(row["invoice_number"], []).append(line)
    return Case(
        id=about["case_id"],
        generator_version=about["generator_version"],
        size=Size(about["size"]),
        sealed=about["sealed"],
        seed=about.get("seed"),
        company=about["company"]["name"],
        company_account=about["company"]["bank_account"],
        currency=about["currency"],
        first_day=date.fromisoformat(about["first_day"]),
        last_day=date.fromisoformat(about["last_day"]),
        statement_end=date.fromisoformat(about["statement_end"]),
        opening_balance=Decimal(about["opening_balance"]),
        no_invoice_needed=tuple(NoInvoiceNeeded(**rule) for rule in about["no_invoice_needed"]),
        suppliers=tuple(
            Supplier(
                row["supplier_id"], row["name"], row["tax_id"], row["bank_account"], row["email"]
            )
            for row in _from_csv(files["suppliers.csv"])
        ),
        invoices=tuple(
            Invoice(
                number=row["invoice_number"],
                order_number=row["order_number"],
                supplier_name=row["supplier_name"],
                supplier_tax_id=row["supplier_tax_id"],
                issue_date=date.fromisoformat(row["issue_date"]),
                due_date=date.fromisoformat(row["due_date"]),
                bank_account=row["bank_account"],
                lines=tuple(lines.get(row["invoice_number"], [])),
                subtotal=Decimal(row["subtotal"]),
                tax_rate_pct=Decimal(row["tax_rate_pct"]),
                tax=Decimal(row["tax"]),
                total=Decimal(row["total"]),
            )
            for row in _from_csv(files["invoices.csv"])
        ),
        credit_notes=tuple(
            CreditNote(
                number=row["credit_note_number"],
                supplier_name=row["supplier_name"],
                invoice_number=row["invoice_number"],
                issue_date=date.fromisoformat(row["issue_date"]),
                reason=row["reason"],
                subtotal=Decimal(row["subtotal"]),
                tax=Decimal(row["tax"]),
                total=Decimal(row["total"]),
            )
            for row in _from_csv(files["credit_notes.csv"])
        ),
        bank=tuple(
            Movement(
                row["operation_number"],
                date.fromisoformat(row["date"]),
                row["description"],
                row["account"],
                Decimal(row["amount"]),
                Decimal(row["balance"]),
            )
            for row in _from_csv(files["bank.csv"])
        ),
    )


def read_accusations(content: bytes) -> tuple[str, list[Accusation]]:
    """Read the file of a player: the name of the case and the accusations.

    A ``ValueError`` says what is wrong in the file. If a document is not in the case, the judge
    says it.
    """
    # Some editors of Windows add a mark at the start of the file.
    data = json.loads(content.decode("utf-8-sig"))
    if not isinstance(data, dict) or not isinstance(data.get("accusations"), list):
        raise ValueError('it needs "case_id" and a list of "accusations"')
    accusations = []
    for position, item in enumerate(data["accusations"], 1):
        kind = item.get("type") if isinstance(item, dict) else None
        if kind not in list(ErrorType):
            types = ", ".join(ErrorType)
            raise ValueError(f'accusation {position} needs a "type" that is one of: {types}')
        documents = item.get("documents")
        if not isinstance(documents, list) or not documents:
            raise ValueError(f'accusation {position} needs a list of "documents"')
        if not all(isinstance(number, str) for number in documents):
            raise ValueError(f'the "documents" of accusation {position} must be between quotes')
        accusations.append(Accusation(ErrorType(kind), tuple(dict.fromkeys(documents))))
    return str(data.get("case_id")), accusations
