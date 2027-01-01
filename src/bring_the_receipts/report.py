"""Writes what the judge says, line by line, in the language of the player."""

from __future__ import annotations

from collections.abc import Iterable, Iterator

from bring_the_receipts.judge import Judge, Phrase, in_order, numbers
from bring_the_receipts.models import Accusation, Error, Findings, Trap
from bring_the_receipts.phrases import LABELS, NAMES, PHRASES, say


def _say(language: str, phrase: Phrase) -> str:
    return say(language, PHRASES[phrase.key], **phrase.values)


def _evidence(language: str, found: Error | Trap) -> Iterator[str]:
    yield "   " + say(language, LABELS["proof"], documents=", ".join(numbers(found.proof)))
    if isinstance(found, Error):
        yield "   " + say(language, LABELS["money_at_stake"], money=found.money_at_stake)


def judged(
    judge: Judge, accusations: list[Accusation], answers: Findings | None, language: str
) -> Iterator[str]:
    """The verdict of each accusation. The score needs the answers, so the case is revealed."""
    yield say(language, LABELS["case"], case=judge.case.id)
    yield ""
    if not accusations:
        yield say(language, LABELS["no_accusations"])
        yield ""
    for position, accusation in enumerate(accusations, 1):
        verdict = judge.decide(accusation)
        name = say(language, NAMES[accusation.type])
        reasons = " ".join(_say(language, phrase) for phrase in verdict.phrases)
        yield f"{position}. {name}: {', '.join(accusation.documents)}"
        yield f"   {say(language, LABELS[verdict.result])}. {reasons}"
        if verdict.error:
            yield from _evidence(language, verdict.error)
        yield ""
    if answers is None:
        yield say(language, LABELS["no_score_yet"])
    else:
        yield from _score(judge, accusations, answers, language)


def _score(
    judge: Judge, accusations: list[Accusation], answers: Findings, language: str
) -> Iterator[str]:
    score = judge.score(accusations, answers)
    found, missed = len(score.found), len(score.missed)
    yield say(language, LABELS["score"])
    yield "   " + say(language, LABELS["found"], count=found, total=found + missed)
    yield "   " + say(language, LABELS["missed"], count=missed)
    for error in in_order(score.missed):
        yield f"      - {say(language, NAMES[error.type])}. {_say(language, judge.tell(error))}"
    yield "   " + say(language, LABELS["false"], count=score.false)
    yield "   " + say(language, LABELS["wrong_types"], count=score.wrong_type)
    yield "   " + say(language, LABELS["points"], points=score.points)
    money = {"money": score.money_found, "total": score.money_at_stake}
    yield "   " + say(language, LABELS["money_found"], **money)


def explained(judge: Judge, answers: Findings, language: str) -> Iterator[str]:
    """Every error and every trap of a revealed case."""
    yield say(language, LABELS["case"], case=judge.case.id)
    groups: list[tuple[str, Iterable[Error | Trap]]] = [
        ("errors", answers.errors),
        ("traps", answers.traps),
    ]
    for label, findings in groups:
        yield ""
        yield say(language, LABELS[label], count=len(findings))
        for position, found in enumerate(in_order(findings), 1):
            yield ""
            yield f"{position}. {say(language, NAMES[found.type])}"
            yield f"   {_say(language, judge.tell(found))}"
            yield from _evidence(language, found)
