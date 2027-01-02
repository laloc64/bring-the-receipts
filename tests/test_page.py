"""What the page knows: the judge gives every answer, and what it shows is enough to play."""

import json
from collections import Counter
from decimal import Decimal as D
from functools import cache
from itertools import combinations
from pathlib import Path

import pytest

from bring_the_receipts import store
from bring_the_receipts.documents import read_case, write_case
from bring_the_receipts.generator import generate
from bring_the_receipts.judge import Judge, in_order
from bring_the_receipts.models import Accusation, ErrorType, Size
from bring_the_receipts.page import REASONS, Level, documents_together, envelope_data, level_data
from bring_the_receipts.phrases import LANGUAGES, PHRASES, say

# The cases of the page are already revealed, and nothing here writes in the folders of the project.
PROJECT = Path(__file__).parent.parent
LEVELS = json.loads((PROJECT / "web" / "site.json").read_bytes())["levels"]


def revealed(case_id):
    assert (PROJECT / store.REVEALED / case_id).is_dir()
    case, answers = store.open_case(PROJECT, case_id)
    return answers, Judge(case)


def test_private_is_forbidden():
    for read in (Path.read_bytes, lambda path: list(path.iterdir())):
        with pytest.raises(AssertionError, match="private"):
            read(PROJECT / "private")


def practice(size, count):
    made = [generate(f"page {seed}", size, f"{size}-0") for seed in range(count)]
    return [(one.answers, Judge(read_case(write_case(one.case)))) for one in made]


@pytest.fixture(
    scope="module",
    params=["real", (Size.TINY, 150), (Size.SMALL, 100), (Size.LARGE, 8)],
    ids=str,
)
def batch(request):
    if request.param == "real":
        return [revealed(level["case"]) for level in LEVELS.values()]
    return practice(*request.param)


@cache
def data_of(judge, level):
    """As the page gets it."""
    return json.loads(json.dumps(level_data(judge, level)))


def sentences(phrases, language):
    return " ".join(say(language, PHRASES[one.key], **one.values) for one in phrases)


def plain(said):
    """The page has curly quotes."""
    assert '"' not in "".join(said.values())
    return {name: text.replace("“", '"').replace("”", '"') for name, text in said.items()}


def test_every_answer_is_the_one_of_the_judge(batch):
    for _, judge in batch:
        data = data_of(judge, Level.NORMAL)
        errors = in_order(judge.findings.errors)
        assert data["reasons"] == list(REASONS) and set(REASONS) == set(ErrorType)
        for documents, answers in data["answers"].items():
            for reason, (result, said, _, *proven) in zip(REASONS, answers, strict=True):
                verdict = judge.decide(Accusation(reason, tuple(documents.split())))
                assert result == verdict.result
                assert [errors[i] for i in proven] == ([verdict.error] if verdict.error else [])
                assert plain(data["said"][said]) == {
                    language: sentences(verdict.phrases, language) for language in LANGUAGES
                }


def test_what_is_not_in_the_data_does_not_go_together(batch):
    """The page says it for any other choice. An invoice or a credit note is always there."""
    for _, judge in batch[:20]:
        data = data_of(judge, Level.HARD)
        said = data["said"][data["not_together"]]
        known = {frozenset(documents) for documents in documents_together(judge)}
        papers = [*data["invoices"], *data["notes"]]
        everything = [*papers, *(movement["id"] for movement in data["bank"])]
        for pair in combinations(everything, 2):
            if pair[0] in papers and frozenset(pair) not in known:
                verdict = judge.decide(Accusation(ErrorType.WRONG_AMOUNT, pair))
                assert {name: sentences(verdict.phrases, name) for name in LANGUAGES} == said


# A player who knows the rules of the game, and sees only what the page shows


def payments_of(data, shown):
    movements = {movement["id"]: movement for movement in data["bank"]}
    own = [movements[one] for one in shown["documents"] if one in movements]
    return [movement for movement in own if not movement["came_in"]]


def amount(text):
    return D(text.replace(",", ""))


def are_swapped(one, other):
    different = [i for i, (a, b) in enumerate(zip(one, other, strict=False)) if a != b]
    return len(one) == len(other) and len(different) == 2 and sorted(one) == sorted(other)


def what_is_wrong(data, step):
    for movement in data["bank"]:
        if movement["id"] == step:
            return None if movement["came_in"] else "payment_without_invoice"
    shown = data["invoices"][step]
    payments = payments_of(data, shown)
    total, listed = shown["total"], shown["listed"]
    paid = sum(amount(payment["amount"]) for payment in payments)
    if shown["tax"] != shown["right_tax"]:
        return "wrong_tax"
    if shown["supplier"] != listed["name"]:
        return "lookalike_supplier"
    if {listed["account"]} != {shown["account"], *(payment["account"] for payment in payments)}:
        return "different_bank_account"
    if shown["same_order"]:
        return "duplicate_invoice"
    if paid == amount(total) or paid < amount(total) and shown["due"] > data["end"]:
        return None
    if not payments:
        return "unpaid_invoice"
    if [payment["amount"] for payment in payments] == [total, total]:
        return "duplicate_payment"
    return "swapped_digits" if are_swapped(total, payments[0]["amount"]) else "wrong_amount"


def answer(data, step, reason):
    """The other invoice is also part of what is accused, as in game.js."""
    shown = data["invoices"].get(step, {"documents": [], "same_order": []})
    others = shown["same_order"] if reason == "duplicate_invoice" else []
    documents = " ".join(sorted([step, *shown["documents"], *others]))
    return data["answers"][documents][data["reasons"].index(reason)]


@pytest.mark.parametrize("level", [Level.EASY, Level.NORMAL])
def test_what_is_shown_is_enough_to_find_every_error(batch, level):
    for answers, judge in batch:
        data = data_of(judge, level)
        envelope = envelope_data(judge)
        found = set()
        for step in data["steps"]:
            if reason := what_is_wrong(data, step):
                result, _, _, *proven = answer(data, step, reason)
                assert result == "proven"
                (error,) = proven
                assert envelope["errors"][error]["type"] == reason
                found.add(error)
        assert len(found) == len(answers.errors) == len(data["proofs"])


def test_the_envelope_has_the_sealed_answers(batch):
    for answers, judge in batch:
        data, envelope = data_of(judge, Level.NORMAL), envelope_data(judge)
        errors, traps = envelope["errors"], envelope["traps"]
        assert Counter(e["type"] for e in errors) == Counter(e.type for e in answers.errors)
        assert sum(e["cents"] for e in errors) == 100 * sum(
            e.money_at_stake for e in answers.errors
        )
        assert len(traps) == len(answers.traps)
        told = [*in_order(judge.findings.errors), *judge.traps]
        for shown, one in zip([*errors, *traps], told, strict=True):
            assert plain(shown["said"]) == {
                language: sentences([judge.tell(one)], language) for language in LANGUAGES
            }
        # The page knows which error was proven by its place, and each one has its own step.
        assert [e["cents"] for e in errors] == [proof["cents"] for proof in data["proofs"]]
        assert len({e["step"] for e in errors}) == len(errors)
        assert {e["step"] for e in errors} <= set(data["steps"])
        # Of two invoices with the same order, the extra one is the second.
        numbers = list(data["invoices"])
        for step in (e["step"] for e in errors if e["type"] == "duplicate_invoice"):
            (first,) = data["invoices"][step]["same_order"]
            assert numbers.index(first) < numbers.index(step)


def test_what_is_highlighted_is_there(batch):
    for _, judge in batch:
        data, envelope = data_of(judge, Level.NORMAL), envelope_data(judge)
        movements = {movement["id"]: movement for movement in data["bank"]}
        for error, proof in zip(envelope["errors"], data["proofs"], strict=True):
            parts, others = {}, []
            for mark in proof["marks"]:
                if mark["text"] in ("no_invoice", "no_payment"):
                    parts[mark["text"]] = mark["text"]
                    continue
                listed = data["invoices"].get(error["step"], {}).get("listed")
                source = data["invoices"].get(mark["on"]) or movements.get(mark["on"]) or listed
                text = source[mark["text"]]
                start, end = mark["part"] or (0, len(text))
                assert 0 <= start <= end <= len(text)
                parts[mark["on"], mark["text"]] = text[start:end]
                others.append(text[:start] + text[end:])
            assert any(parts.values())
            if error["type"] in ("swapped_digits", "lookalike_supplier"):
                one, other = parts.values()
                assert one != other and max(len(one), len(other)) < 4
                assert others[0] == others[1]  # Without that part, they are the same
            if error["type"] == "swapped_digits":
                assert len(one) > 1 and sorted(one) == sorted(other)


# The steps


def test_the_easy_level_starts_with_an_invoice_that_is_right():
    cases = practice(Size.TINY, 200) + [revealed(LEVELS["easy"]["case"])]
    for answers, judge in cases:
        steps = data_of(judge, Level.EASY)["steps"]
        invoices = [made.number for made in judge.case.invoices]
        wrong = {ref.id for error in answers.errors for ref in error.proof}
        trapped = {ref.id for trap in answers.traps for ref in trap.proof}
        assert steps[0] not in wrong | trapped
        assert sorted(steps[: len(invoices)]) == sorted(invoices)
        (trap,) = trapped.intersection(invoices)
        assert 2 <= steps.index(trap) <= 3  # In the middle


def test_every_level_reviews_everything_once(batch):
    mixed = 0
    for _, judge in batch:
        every = {level: data_of(judge, level) for level in Level}
        for data in every.values():
            assert len(set(data["steps"])) == len(data["steps"])
            assert set(data["steps"]) <= set(data["bars"])
            assert len(set(data["bars"])) == len(data["bars"])
            # Always in the same mixed order. Only the hard level reviews the credit notes.
            bars = [one for one in data["bars"] if one not in data["notes"]]
            assert bars == every["normal"]["bars"]
            mixed += bars != [step for step in data["steps"] if step in bars]
        assert sorted(every["easy"]["steps"]) == sorted(every["normal"]["steps"])
        assert every["hard"]["steps"] == [*every["hard"]["invoices"], *every["hard"]["notes"]]
    assert mixed  # The picture to share does not say where the errors are


def test_each_payment_is_right_in_its_invoice(batch):
    for _, judge in batch:
        data = data_of(judge, Level.HARD)
        papers = data["invoices"] | data["notes"]
        for movement in data["bank"]:
            number, right = movement["id"], movement["right_steps"]
            owners = {step for step, paper in papers.items() if number in paper["documents"]}
            assert owners <= set(right)
            # Only the payments of two equal invoices can be right in another one.
            for step in set(right) - owners:
                other = data["invoices"][step]
                (mine,) = owners
                assert mine in other["twins"] + other["same_order"]
                assert other["total"] == data["invoices"][mine]["total"]
        loose = {movement["id"] for movement in data["bank"] if not movement["right_steps"]}
        assert loose == set(data_of(judge, Level.NORMAL)["steps"]) - set(papers)


def test_equal_payments_of_equal_invoices_are_right_in_both():
    """They have the same text and amount, so nobody can know which invoice each one is for."""
    count = 0
    for _, judge in practice(Size.SMALL, 100):
        data, issued = (
            data_of(judge, Level.HARD),
            {m.number: m.issue_date for m in judge.case.invoices},
        )
        for one, other in combinations(data["bank"], 2):
            mine, theirs = one["right_steps"][:1], other["right_steps"][:1]
            if one["text"] != other["text"] or one["amount"] != other["amount"] or mine == theirs:
                continue
            first = min(one["date"], other["date"])
            if all(issued[number].isoformat() <= first for number in mine + theirs):
                assert set(one["right_steps"]) == set(other["right_steps"])
                count += 1
    assert count


def test_the_last_digits_tell_the_accounts_apart(batch):
    for _, judge in batch:
        case = judge.case
        accounts = {supplier.bank_account for supplier in case.suppliers}
        accounts |= {made.bank_account for made in case.invoices}
        accounts |= {movement.account for movement in case.bank}
        assert len({account[-4:] for account in accounts}) == len(accounts)


def test_the_bank_has_no_sales_wages_or_fees(batch):
    """They never need an invoice, so the page does not ask about them."""
    for _, judge in batch:
        texts = [movement["text"] for movement in data_of(judge, Level.HARD)["bank"]]
        english = [text["en"] for text in texts]
        assert english and all(text["es"] != text["en"] for text in texts)
        assert not [one for one in english if one.startswith(("CARD SALES", "PAYROLL", "BANK FEE"))]


def test_a_case_without_errors():
    made = generate("nothing", Size.SMALL, "small-0", clean=True)
    data = data_of(Judge(made.case), Level.NORMAL)
    assert data["proofs"] == [] and envelope_data(Judge(made.case))["errors"] == []
    results = {one[0] for answers in data["answers"].values() for one in answers}
    assert results == {"not_proven"}
    assert all(what_is_wrong(data, step) is None for step in data["steps"])
