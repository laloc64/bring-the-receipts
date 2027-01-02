"""What every generated case must have, checked in many seeds."""

import ast
import re
from collections import Counter, defaultdict
from decimal import Decimal
from itertools import combinations
from pathlib import Path

import pytest

import bring_the_receipts
from bring_the_receipts.documents import ERROR_TYPES, read_case, write_case
from bring_the_receipts.generator import PLANS, generate
from bring_the_receipts.models import DocumentKind, ErrorType, Findings, Size, TrapType
from bring_the_receipts.names import STRANGERS, SUPPLIERS
from bring_the_receipts.reviewer import name_distance, review
from bring_the_receipts.rng import Rng

SEEDS = {Size.TINY: 200, Size.SMALL: 200, Size.LARGE: 60}


@pytest.fixture(scope="module", params=[(s, c) for s in Size for c in (False, True)], ids=str)
def batch(request):
    size, clean = request.param
    seeds = range(SEEDS[size])
    return size, clean, [generate(str(s), size, f"{size}-0", clean=clean) for s in seeds]


def test_the_sizes(batch):
    size, clean, batch_cases = batch
    limits = {
        Size.TINY: ((6, 6), (3, 3), (1, 1)),
        Size.SMALL: ((14, 18), (3, 4), (2, 2)),
        Size.LARGE: ((50, 60), (9, 12), (4, 6)),
    }
    invoices, errors, traps = limits[size]
    for made in batch_cases:
        assert invoices[0] <= len(made.case.invoices) <= invoices[1]
        assert traps[0] <= len(made.answers.traps) <= traps[1]
        if clean:
            assert not made.answers.errors
        else:
            assert errors[0] <= len(made.answers.errors) <= errors[1]
            if size is Size.LARGE:
                assert {error.type for error in made.answers.errors} == set(ErrorType)


def test_half_of_the_invoices_are_normal(batch):
    """In a tiny case there is not always room for that: at least two of the six."""
    for made in batch[2]:
        special = {
            ref
            for finding in (*made.answers.errors, *made.answers.traps)
            for ref in finding.proof
            if ref.kind is DocumentKind.INVOICE
        }
        normal = len(made.case.invoices) - len(special)
        assert normal >= (2 if batch[0] is Size.TINY else len(special))


def test_the_reviewer_finds_exactly_what_is_hidden(batch):
    for made in batch[2]:
        assert review(read_case(write_case(made.case))) == made.answers


def invoices_of(finding):
    return {ref.id for ref in finding.proof if ref.kind is DocumentKind.INVOICE}


def test_each_order_is_invoiced_once_unless_that_is_the_error(batch):
    for made in batch[2]:
        orders = defaultdict(set)
        for invoice in made.case.invoices:
            assert re.fullmatch(r"PO-\d{4}", invoice.order_number)
            orders[invoice.order_number].add(invoice.number)
        repeated = [numbers for numbers in orders.values() if len(numbers) > 1]
        errors = [e for e in made.answers.errors if e.type is ErrorType.DUPLICATE_INVOICE]
        assert sorted(map(sorted, repeated)) == sorted(sorted(invoices_of(e)) for e in errors)


def test_only_the_order_tells_a_duplicate_invoice_from_two_purchases(batch):
    for made in batch[2]:
        invoices = {invoice.number: invoice for invoice in made.case.invoices}
        for finding in (*made.answers.errors, *made.answers.traps):
            if finding.type not in (ErrorType.DUPLICATE_INVOICE, TrapType.TWIN_PURCHASES):
                continue
            first, second = (invoices[number] for number in invoices_of(finding))
            equal = ("supplier_name", "supplier_tax_id", "bank_account", "lines", "tax", "total")
            assert all(getattr(first, name) == getattr(second, name) for name in equal)
            assert first.issue_date != second.issue_date
            same_order = first.order_number == second.order_number
            assert same_order == (finding.type is ErrorType.DUPLICATE_INVOICE)


def test_only_the_due_date_tells_an_unpaid_invoice_from_one_that_is_not_due():
    issued, terms, parts = defaultdict(list), Counter(), Counter()
    for seed in range(600):
        case, answers = (made := generate(f"due {seed}", Size.SMALL, "small-0")).case, made.answers
        invoices = {invoice.number: invoice for invoice in case.invoices}
        bank = {movement.operation_number: movement for movement in case.bank}
        terms.update((i.due_date - i.issue_date).days for i in case.invoices)
        for finding in (*answers.errors, *answers.traps):
            if finding.type not in (ErrorType.UNPAID_INVOICE, TrapType.NOT_DUE_YET):
                continue
            (number,) = invoices_of(finding)
            invoice = invoices[number]
            not_due = finding.type is TrapType.NOT_DUE_YET
            assert (invoice.due_date > case.statement_end) == not_due
            issued[finding.type].append(invoice.issue_date.day)
            paid = [bank[ref.id] for ref in finding.proof if ref.kind is DocumentKind.BANK]
            if not_due:
                parts[len(paid)] += 1
            for movement in paid:
                assert movement.description == f"TRF INV {number}"
                assert 0 < -movement.amount < invoice.total
    assert set(terms) == {15, 30, 45, 60}
    assert set(parts) == {0, 1}
    for days in issued.values():
        assert len(days) > 100
        assert Decimal(10) < Decimal(sum(days)) / len(days) < Decimal(15)
        assert min(days) <= 3 and max(days) >= 22


def test_sales_wages_and_fees_are_never_in_an_error_or_a_trap(batch):
    for made in batch[2]:
        usual = {rule.account for rule in made.case.no_invoice_needed}
        right = {m.operation_number for m in made.case.bank if m.account in usual}
        cited = {ref.id for f in (*made.answers.errors, *made.answers.traps) for ref in f.proof}
        assert right and not right & cited


def test_few_attempts_are_discarded(batch):
    discarded = sum(made.discarded for made in batch[2])
    assert discarded / (discarded + len(batch[2])) <= Decimal("0.05")


def test_a_bad_attempt_is_replaced_always_by_the_same_one(monkeypatch):
    def results():
        answers = iter([True, False])  # The first attempt is bad

        def fake(case):
            return Findings() if next(answers) else review(case)

        monkeypatch.setattr("bring_the_receipts.generator.review", fake)
        return generate("1", Size.SMALL, "small-0")

    first = results()
    assert first.discarded == 1
    assert first == results()
    monkeypatch.undo()
    assert first.case != generate("1", Size.SMALL, "small-0").case


def test_the_accounts_add_up(batch):
    for made in batch[2]:
        case = made.case
        balance = case.opening_balance
        for movement in case.bank:
            balance += movement.amount
            assert movement.balance == balance >= 0
            assert case.first_day <= movement.date <= case.statement_end
        for invoice in case.invoices:
            assert all(line.quantity * line.unit_price == line.amount for line in invoice.lines)
            assert sum(line.amount for line in invoice.lines) == invoice.subtotal
            assert invoice.subtotal + invoice.tax == invoice.total
            assert case.first_day <= invoice.issue_date <= case.last_day


def test_everything_is_sorted_and_numbered_at_the_end(batch):
    for made in batch[2]:
        case = made.case
        assert [m.date for m in case.bank] == sorted(m.date for m in case.bank)
        operations = [movement.operation_number for movement in case.bank]
        assert operations == [f"OP-{i:03}" for i in range(1, len(case.bank) + 1)]
        order = [(i.issue_date, i.number) for i in case.invoices]
        assert order == sorted(order)
        assert len({i.number for i in case.invoices}) == len(case.invoices)
        assert [s.name for s in case.suppliers] == sorted(s.name for s in case.suppliers)
        series = {}
        for invoice in case.invoices:
            prefix, number = invoice.number.split("-")
            series.setdefault((prefix, number[:2]), []).append((invoice.issue_date, number))
        for dated in series.values():
            assert [number for _, number in dated] == sorted(number for _, number in dated)


def test_the_position_of_an_invoice_does_not_reveal_it():
    """The invoices with something hidden are, on average, near the middle of the list."""
    positions = []
    for seed in range(300):
        made = generate(f"position {seed}", Size.SMALL, "small-0")
        numbers = [invoice.number for invoice in made.case.invoices]
        for error in made.answers.errors:
            for ref in error.proof:
                if ref.kind is DocumentKind.INVOICE:
                    positions.append(Decimal(numbers.index(ref.id)) / (len(numbers) - 1))
    assert Decimal("0.4") < sum(positions) / len(positions) < Decimal("0.6")


def test_the_bank_says_little(batch):
    size, _, batch_cases = batch
    mentions = payments = 0
    for made in batch_cases:
        header = write_case(made.case)["bank.csv"].decode().split("\n")[0]
        assert header == "operation_number,date,description,account,amount,balance"
        numbers = {invoice.number for invoice in made.case.invoices}
        usual = {rule.account for rule in made.case.no_invoice_needed}
        assert usual <= {movement.account for movement in made.case.bank}
        for movement in made.case.bank:
            if movement.amount < 0 and movement.account not in usual:
                payments += 1
                mentions += bool(numbers & set(movement.description.split()))
    assert Decimal("0.3") < Decimal(mentions) / payments < Decimal("0.6")


def test_the_accounts_are_clearly_false(batch):
    for made in batch[2]:
        case = made.case
        accounts = [m.account for m in case.bank] + [i.bank_account for i in case.invoices]
        accounts += [s.bank_account for s in case.suppliers] + [case.company_account]
        assert all(re.fullmatch(r"FAKE-0000-\d{4}", account) for account in accounts)
        assert all(i.supplier_tax_id.startswith("FAKE-TAX-") for i in case.invoices)
        assert all(s.email.endswith(".example") for s in case.suppliers)


def test_every_kind_appears_in_the_small_cases():
    made = [generate(str(seed), Size.SMALL, "small-0") for seed in range(60)]
    assert {e.type for m in made for e in m.answers.errors} == set(ErrorType)
    assert {t.type for m in made for t in m.answers.traps} == set(TrapType)
    assert set(ERROR_TYPES) == set(ErrorType)


def test_the_tiny_cases_are_for_people_who_do_not_know_accounting():
    made = [generate(str(seed), Size.TINY, "tiny-0") for seed in range(60)]
    assert {e.type for m in made for e in m.answers.errors} == {
        "swapped_digits",
        "wrong_amount",
        "duplicate_payment",
        "payment_without_invoice",
        "different_bank_account",
        "lookalike_supplier",
    }
    assert {t.type for m in made for t in m.answers.traps} == {"split_payment"}
    for one in made:
        assert len({error.type for error in one.answers.errors}) == 3
        assert not one.case.credit_notes


def test_the_real_names_are_not_almost_equal():
    names = [name for name, _ in SUPPLIERS] + STRANGERS
    assert min(name_distance(a, b) for a, b in combinations(names, 2)) > 4
    assert PLANS[Size.LARGE].suppliers[1] <= len(SUPPLIERS)


def test_the_random_numbers_are_even():
    rng = Rng("test")
    count = Counter(rng.integer(1, 6) for _ in range(6000))
    assert set(count) == {1, 2, 3, 4, 5, 6}
    assert all(850 < times < 1150 for times in count.values())
    assert sorted(rng.sample(range(10), 10)) == list(range(10))
    with pytest.raises(ValueError):
        rng.sample([1], 2)
    with pytest.raises(ValueError):
        rng.integer(2, 1)


def test_the_code_never_uses_float():
    """Except to draw: there, the numbers are positions in the page, never amounts."""
    folder = Path(bring_the_receipts.__file__).parent
    drawing = {"brands.py", "pdf.py", "pdf_check.py", "scan.py"}
    paths = list(folder.rglob("*.py"))
    assert drawing < {path.name for path in paths}
    for path in paths:
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            assert not (isinstance(node, ast.Name) and node.id == "random"), path
            if path.name not in drawing:
                assert not (isinstance(node, ast.Constant) and isinstance(node.value, float)), path
                assert not (isinstance(node, ast.Name) and node.id == "float"), path
