"""A real browser plays the page, on a computer and on a phone, in the two languages.

Here it is the Chrome that is installed, if any. In GitHub, BROWSERS has the ones that must be
there, and nothing is skipped.
"""

import json
import os
import re
import subprocess
import sys
import threading
from collections import Counter
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from bring_the_receipts import spanish, store
from bring_the_receipts.judge import Judge
from bring_the_receipts.models import Accusation, ErrorType, Size, TrapType
from bring_the_receipts.phrases import PHRASES, money, say
from bring_the_receipts.rng import Rng

BROWSERS = os.environ.get("BROWSERS", "").split()
if not BROWSERS:
    for name in ("playwright", "PIL", "reportlab", "pypdfium2"):
        pytest.importorskip(name)

from PIL import Image  # noqa: E402
from playwright import sync_api  # noqa: E402

PROJECT = Path(__file__).parent.parent
WEB = PROJECT / "web"
TEXTS = json.loads((WEB / "texts.json").read_bytes())
SITE = json.loads((WEB / "site.json").read_bytes())
LEVELS = ["easy", "normal", "hard"]
SIZES = {"computer": (1366, 768), "phone": (390, 844)}
# A practice case with every kind of error and trap, and two payments that nobody can tell apart.
# It is in the levels "normal" and "hard".
EVERYTHING = "browser 51"
# What many people would think of each trap, in its first invoice and in the second one, if any
SUSPICIONS = {
    TrapType.NEXT_MONTH_PAYMENT: ["unpaid_invoice"],
    TrapType.NOT_DUE_YET: ["unpaid_invoice"],
    TrapType.REFUND: ["wrong_amount"],
    TrapType.SPLIT_PAYMENT: ["wrong_amount"],
    TrapType.TWIN_PURCHASES: ["duplicate_invoice", "duplicate_payment"],
}


# The page, in the same folder as in GitHub, and another one with practice cases


class Handler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def practice_settings(root, hardest=Size.LARGE):
    """The settings of a page with practice cases, that are created in this folder."""
    cases = [store.create(root, Size.TINY, "browser"), store.create(root, hardest, EVERYTHING)]
    for case_id in cases:
        store.reveal(root, case_id)
    invoices = (root / "cases" / cases[0] / "invoices.csv").read_text("utf-8")
    numbers = re.findall(r"^[A-Z]+-\d+", invoices, re.M)
    levels = {name: {"case": cases[name != "easy"], "seal_commit": "0" * 40} for name in LEVELS}
    cover = {"case": cases[0], "invoices": numbers[:2]}
    settings = root / "site.json"
    offer = "https://offer.example/"
    settings.write_text(json.dumps(SITE | {"levels": levels, "cover": cover, "offer": offer}))
    return settings


class Site:
    """The two pages. Each one is created when a test asks for it."""

    def __init__(self, root, address):
        self.root, self.address = root, address
        self.projects = {"bring-the-receipts": PROJECT, "practice": root / "project"}

    def page(self, where):
        """The folder of a page."""
        out, project = self.root / where, self.projects[where]
        if not out.exists():
            settings = WEB / "site.json" if project == PROJECT else practice_settings(project)
            command = [sys.executable, WEB / "build.py", "--folder", project, "--out", out]
            subprocess.run([*command, "--settings", settings], check=True, timeout=180)
        return out


@pytest.fixture(scope="session")
def site(tmp_path_factory):
    root = tmp_path_factory.mktemp("site")
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=str(root)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield Site(root, f"http://127.0.0.1:{server.server_port}")
    server.shutdown()


@pytest.fixture(scope="session", params=BROWSERS or ["chrome"])
def browser(request):
    with sync_api.sync_playwright() as playwright:
        try:
            if request.param == "chrome":
                browser = playwright.chromium.launch(channel="chrome")
            else:
                browser = getattr(playwright, request.param).launch()
        except sync_api.Error:
            if BROWSERS:
                raise
            pytest.skip("there is no browser for the tests")
        yield browser
        browser.close()


@pytest.fixture
def visit(browser, site):
    """Opens the page. At the end, nothing went wrong in it, and it asked nothing to others."""
    address, contexts, problems = site.address, [], []

    def open_page(size="computer", query="?lang=en", where="bring-the-receipts", **options):
        site.page(where)
        width, height = SIZES.get(size, size)
        if width < 1140:
            options |= {"has_touch": True}
            if browser.browser_type.name != "firefox":  # It does not have this option
                options |= {"is_mobile": True}
        viewport = {"width": width, "height": height}
        context = browser.new_context(viewport=viewport, reduced_motion="reduce", **options)
        contexts.append(context)
        page = context.new_page()
        page.set_default_timeout(15_000)
        page.on("pageerror", lambda error: problems.append(str(error)))
        page.on("console", lambda said: said.type == "error" and problems.append(said.text))
        page.on(
            "request",
            lambda asked: (
                asked.url.startswith((f"{address}/{where}/", "blob:")) or problems.append(asked.url)
            ),
        )
        page.goto(f"{address}/{where}/{query}")
        page.wait_for_selector("h1")
        return page

    yield open_page
    for context in contexts:
        context.close()
    assert not problems


# What must be right in every screen

CHECK = """() => {
  const width = document.documentElement.clientWidth;
  const problems = [];
  if (document.documentElement.scrollWidth > width) problems.push('the page moves sideways');
  for (const element of document.querySelectorAll('#app *')) {
    const box = element.getBoundingClientRect();
    if (!box.width || element.closest('.photos, .scroll, svg')) continue;
    const text = element.textContent.slice(0, 60);
    const paper = element.closest('.ticket')?.getBoundingClientRect();
    const [left, right] = paper ? [paper.left, paper.right] : [0, width];
    if (box.left < left - 1 || box.right > right + 1) problems.push(`outside: ${text}`);
    const isInline = getComputedStyle(element).display === 'inline';
    const hasText = [...element.childNodes].some((node) => node.nodeType === Node.TEXT_NODE);
    if (hasText && !isInline && element.scrollWidth > element.clientWidth + 1) {
      problems.push(`cut: ${text}`);
    }
  }
  if (document.querySelectorAll('.front h1').length !== 1) problems.push('the title');
  for (const image of document.images) {
    if (!image.alt || (image.complete && !image.naturalWidth)) problems.push(image.src);
  }
  return problems;
}"""


def check(page):
    assert page.evaluate(CHECK) == []


def resize(page, size):
    """Another size of the window. The page has one layout for computers and one for phones."""
    width, height = SIZES.get(size, size)
    page.set_viewport_size({"width": width, "height": height})
    page.wait_for_selector(".app.wide" if width >= 1140 else ".app.narrow")


def plain(text):
    """With straight quotes and usual spaces, as the sentences of the judge."""
    return re.sub("[“”]", '"', text.replace("\u00a0", " ")).strip()


# Somebody who plays


class Player:
    """It does what a person does: read, and press buttons by their names."""

    def __init__(self, page, site, level, language="en", where="bring-the-receipts"):
        self.page, self.level, self.language = page, level, language
        self.texts = TEXTS[language]
        folder = site.page(where)
        self.data = json.loads((folder / "levels" / f"{level}.json").read_bytes())
        case = self.data["case"]
        envelope = json.loads((folder / "cases" / case / "envelope.json").read_bytes())
        self.errors = {error["step"]: error["type"] for error in envelope["errors"]}
        self.case, self.answers = store.open_case(site.projects[where], case)
        self.judge = Judge(self.case)
        self.papers = self.data["invoices"] | self.data["notes"]
        self.movements = {movement["id"]: movement for movement in self.data["bank"]}
        self.traps = {}  # The ones to fall into: the step, what to accuse there and the trap

    def start(self):
        levels = self.page.locator(".level")
        levels.nth(LEVELS.index(self.level)).click()
        self.page.wait_for_selector(".desk, .pocket")
        return self

    def fall_into_the_traps(self):
        for trap in self.judge.traps:
            cited = {ref.id for ref in trap.proof}
            steps = [step for step in self.data["steps"] if step in cited]
            self.traps |= {
                step: (reason, trap)
                for step, reason in zip(steps, SUSPICIONS[trap.type], strict=False)
            }

    def button(self, text):
        return self.page.get_by_role("button", name=self.texts.get(text, text), exact=True)

    def press(self, text):
        self.button(text).click()

    @property
    def game(self):
        """The saved game. Before the first move, there is none."""
        name = f"receipts {self.level}"
        saved = json.loads(self.page.evaluate("(name) => localStorage.getItem(name)", name) or "{}")
        first = "search" if self.level == "hard" else "question"
        return {"step": self.data["steps"][0], "phase": first} | (saved or {})

    @property
    def accusations(self):
        said = self.game.get("accusations", [])
        return [Accusation(ErrorType(one["reason"]), tuple(one["documents"])) for one in said]

    def own_payments(self, step):
        return [one for one in self.papers[step]["documents"] if one in self.movements]

    def find_payments(self, step, payments=None):
        """In the hard level: choose the right payments of an invoice, or the right refund."""
        proven = [one for one in self.accusations if self.judge.decide(one).result == "proven"]
        fixed = {number for one in proven for number in one.documents} & self.movements.keys()
        assert self.page.locator(".movement:disabled").count() == len(fixed)
        chosen = self.page.locator('.movement[aria-pressed="true"]')
        while chosen.count():  # The ones of the last time
            chosen.first.click()
        assert self.button("done").is_disabled()
        payments = self.own_payments(step) if payments is None else payments
        for movement in map(self.movements.get, payments):
            rows = self.page.locator('.movement[aria-pressed="false"]')
            rows = rows.filter(has_text=movement["text"][self.language])
            rows.filter(has_text=movement["amount"]).first.click()
        refund = step in self.data["notes"]
        self.press("done" if payments else "no_refund_found" if refund else "no_payment_found")

    def check_the_documents(self, step):
        """The screen has what the documents say."""

        def written(day):
            return spanish.short_date(day)[:-5] if self.language == "es" else f"{day:%b} {day.day}"

        papers = {made.number: made for made in (*self.case.invoices, *self.case.credit_notes)}
        movements = {movement.operation_number: movement for movement in self.case.bank}
        if paper := papers.get(step):
            expected = [paper.supplier_name, money(paper.total)]
            if step in self.data["notes"]:
                expected += [paper.invoice_number]
            else:
                expected += [money(paper.subtotal), money(paper.tax), paper.order_number]
                expected += [written(paper.due_date), paper.bank_account[-4:]]
        cited = self.own_payments(step) if paper else [step]
        if self.level == "hard" and paper:  # A refund can be in the invoice or in its credit note
            cited = self.game["pairs"][step]
        for movement in map(movements.get, cited):
            sign = "+" if movement.amount > 0 else ""
            expected = [*expected, sign + money(abs(movement.amount))] if paper else []
            expected += [written(movement.date), movement.account[-4:]]
        shown = plain(self.page.locator(".ticket:not(.receipt)").inner_text())
        assert not [text for text in expected if text not in shown]

    def accuse(self, reason, button="no"):
        """Returns what the judge answers, after checking what the page shows."""
        step = self.game["step"]
        self.press(button)
        check(self.page)
        assert self.button("accuse").is_disabled()
        self.press(self.texts["reasons"][reason])
        self.press("accuse")
        said = self.game["accusations"][-1]
        assert (said["step"], said["reason"]) == (step, reason)
        verdict = self.judge.decide(self.accusations[-1])
        shown = plain(self.page.locator(".judge p, .sentence").inner_text())
        phrases = [(PHRASES[one.key], one.values) for one in verdict.phrases]
        assert shown == " ".join(say(self.language, one, **more) for one, more in phrases)
        stamp = self.page.locator(".stamp").inner_text()
        assert stamp == self.texts["results"][verdict.result]
        assert shown in plain(self.page.locator("#announcer").inner_text())
        assert self.page.evaluate("document.activeElement.matches('.stamp')")
        if verdict.result == "proven":
            self.check_the_marks(step)
        self.check_the_numbers("money_found")
        check(self.page)
        return verdict

    def check_the_marks(self, step):
        """What proves the error is highlighted. A computer shows only the documents of the step."""
        marks = self.data["proofs"][list(self.errors).index(step)]["marks"]
        # Some parts are empty: they are only to compare, or a letter that is missing.
        marks = [
            mark for mark in marks if mark["part"] is None or mark["part"][0] < mark["part"][1]
        ]
        if self.page.locator(".desk").count():
            shown = {step, "list", "none", *self.game["accusations"][-1]["documents"]}
            marks = [mark for mark in marks if mark["on"] in shown - self.papers.keys() | {step}]
        assert self.page.locator("mark").count() == len(marks) > 0

    def review(self, step):
        """Everything right in one step, or what many people would think of a trap."""
        assert self.page.evaluate("scrollY") == 0
        if self.game["phase"] == "search":
            check(self.page)
            self.find_payments(step)
        check(self.page)
        self.check_the_documents(step)
        if step in self.errors:
            assert self.accuse(self.errors[step]).result == "proven"
            self.press("next")
        elif step in self.traps:
            reason, trap = self.traps[step]
            verdict = self.accuse(reason)
            assert verdict.result == "not_proven"
            assert self.judge.tell(trap) in verdict.phrases
            self.press("next")
        else:
            self.press("yes")

    def finish(self):
        """Review what is left, and open the envelope."""
        while (game := self.game)["phase"] != "finished":
            self.review(game["step"])
        assert set(self.data["steps"]) <= set(game["done"])
        check(self.page)
        self.press("open_envelope")
        self.page.wait_for_selector(".results")
        check(self.page)

    def rows(self):
        """The numbers of the receipt."""
        script = "(rows) => rows.map((row) => [...row.children].map((one) => one.textContent))"
        return dict(self.page.locator(".score .row").evaluate_all(script))

    def check_the_numbers(self, found):
        """The page counts as the judge."""
        score, t = self.judge.score(self.accusations, self.answers), self.texts
        rows = self.rows()
        assert rows[t[found]] == money(score.money_found)
        assert rows[t["false_accusations"]] == str(score.false)
        assert rows[t["wrong_reasons"]] == str(score.wrong_type)
        return score

    def check_the_score(self):
        """The same at the end, with what was in the envelope."""
        score, t = self.check_the_numbers("found"), self.texts
        assert self.rows()[t["total"]] == money(score.money_at_stake)
        assert self.page.locator(".error .blue").count() == len(score.found)
        assert self.page.locator(".error .red").count() == len(score.missed)
        assert self.page.locator(".seal .blue").inner_text() == t["seal_is_right"]
        return score


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("language", ["es", "en"])
@pytest.mark.parametrize("level", LEVELS)
def test_a_game_with_every_mistake(visit, site, level, language, size):
    page = visit(size, f"?lang={language}")
    check(page)
    player = Player(page, site, level, language).start()
    data, errors = player.data, player.errors
    folder = PROJECT / "cases" / data["case"]
    seal = (folder / "seal.txt").read_text("utf-8").strip()
    assert f"{seal[:8]}…{seal[-7:]}" in page.locator("main").inner_text()

    # A false accusation. In the hard level, also without the payment and with another one
    while (step := player.game["step"]) in errors:
        player.review(step)
    if level == "hard":
        another = next(one for one in player.movements if one not in player.own_payments(step))
        for payments in ([], [another]):
            player.find_payments(step, payments)
            assert player.accuse("wrong_amount").result == "not_proven"
            player.press("change_payment")
            assert page.locator('.movement[aria-pressed="true"]').count() == len(payments)
        player.find_payments(step)
    others = [reason for reason in data["reasons"] if reason != "wrong_amount"]
    false = next(reason for reason in others if answer(player, step, reason) == "not_proven")
    assert player.accuse(false).result == "not_proven"
    player.press("next")

    # Going back to it, and then to the next one that is not reviewed
    following = player.game["step"]
    player.press(step if size == "computer" else "previous")
    assert player.game["step"] == step
    player.press("yes")
    assert player.game["step"] == following

    # An error with another reason, and then with the right one
    while (step := player.game["step"]) not in errors:
        player.review(step)
    if player.game["phase"] == "search":
        player.find_payments(step)
    wrong = next(r for r in data["reasons"] if answer(player, step, r) == "wrong_type")
    assert player.accuse(wrong).result == "wrong_type"
    assert player.accuse(errors[step], "another_reason").result == "proven"

    # Closing the page in the middle
    before = player.game
    page.reload()
    page.wait_for_selector(".desk, .pocket")
    assert player.game == before
    assert page.locator(".stamp").inner_text() == player.texts["results"]["proven"]
    player.press("next")

    player.finish()
    score = player.check_the_score()
    assert not score.missed and score.wrong_type == 1
    assert score.false == (3 if level == "hard" else 1)


def answer(player, step, reason):
    """What the judge says to this reason in a step, with what goes with it."""
    own = player.papers[step]["documents"] if step in player.papers else []
    return player.judge.decide(Accusation(ErrorType(reason), (step, *own))).result


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize(("level", "language"), [("normal", "es"), ("hard", "en")])
def test_every_kind_of_error_and_trap(visit, site, level, language, size):
    page = visit(size, f"?lang={language}", "practice")
    player = Player(page, site, level, language, "practice").start()
    assert set(player.errors.values()) == set(ErrorType)
    player.fall_into_the_traps()
    assert {trap.type for _, trap in player.traps.values()} == set(TrapType)
    player.finish()
    score = player.check_the_score()
    assert not score.missed and not score.wrong_type
    assert score.false == len(player.traps) > len(player.judge.traps)
    assert page.locator("h1").inner_text() == player.texts["found_all"].format(
        count=player.texts["numbers"][len(score.found)]
    )
    assert page.locator(".traps p").count() == len(player.judge.traps)
    if level == "hard":
        count = sum(bool(movement["right_steps"]) for movement in player.data["bank"])
        everything = player.texts["progress"].format(number=count, count=count)
        assert player.rows()[player.texts["payments_matched"]] == everything
    assert page.locator(".offer a").get_attribute("href") == "https://offer.example/"


def test_what_was_not_proven_can_be_proven_later(visit, site):
    """The same accusation without the payment, and then with it. The receipt counts both."""
    page = visit(where="practice")
    player = Player(page, site, "hard", "en", "practice").start()
    for kind in ("wrong_amount", "swapped_digits", "different_bank_account"):
        step = next(step for step, error in player.errors.items() if error == kind)
        player.press(step)
        player.find_payments(step, [])
        assert player.accuse(kind).result == "not_proven"
        player.press("change_payment")
        player.find_payments(step)
        assert player.accuse(kind).result == "proven"
    lines = page.locator(".receipt .lines .row").all_inner_texts()
    assert len(lines) == 6 and player.rows()["False accusations"] == "3"


# The code of the page counts as the judge, also when nobody would play like that

MANY_GAMES = """async ([name, games]) => {
  const play = await import(new URL('js/game.js', document.baseURI));
  const level = play.prepare(await (await fetch(`levels/${name}.json`)).json());
  const envelope = await (await fetch(`cases/${level.case}/envelope.json`)).json();
  return games.map(({ isLate, moves }) => {
    let game = play.newGame(level);
    if (isLate) {
      // Every step is reviewed, and in the hard level, every payment is left over.
      for (const step of level.steps) {
        game = play.enter(level, game, step);
        if (play.isHard(level)) game = play.match(level, game, []);
        game = play.advance(level, game);
      }
    }
    for (const [step, reason, payments] of moves) {
      if (!play.stepsOf(level, game).includes(step)) continue; // Its button does nothing
      game = play.enter(level, game, step);
      if (play.isHard(level) && !play.isPayment(level, step) && game.phase !== 'verdict') {
        const free = payments.filter((one) => !play.isFixed(level, game, one));
        game = play.match(level, play.searchAgain(game), free);
      }
      if (game.phase !== 'verdict') game = play.accuse(level, { ...game, reason });
      if (!play.canContinue(level, JSON.parse(JSON.stringify(game)))) throw new Error('not saved');
    }
    const { proven, cents, falseOnes, wrongReasons } = play.tally(level, game);
    return {
      ...game,
      counted: [proven.size, cents, falseOnes, wrongReasons],
      matched: play.matched(level, game).number,
      bars: play.barsOf(level, game, envelope),
    };
  });
}"""


@pytest.mark.parametrize("where", ["bring-the-receipts", "practice"])
@pytest.mark.parametrize("level", LEVELS)
def test_the_page_counts_as_the_judge(visit, site, level, where):
    page = visit(where=where)
    player, rng = Player(page, site, level, "en", where), Rng("games", level)
    payments = list(player.movements)
    steps = [*player.data["steps"], *(payments if level == "hard" else [])]
    proofs = [(ref.id, error.type) for error in player.answers.errors for ref in error.proof]
    proofs += [(number, "payment_without_invoice") for number, _ in proofs if number in payments]
    proofs = [(step, reason) for step, reason in proofs if step in steps]

    def one_move():
        """Anything, but often something that can be right."""
        step, reason = rng.choice(steps), rng.choice(player.data["reasons"])
        if rng.chance(50):
            step, reason = rng.choice(proofs)
        chosen = rng.sample(payments, rng.integer(0, 2))
        if rng.chance(70):
            chosen = [one for one in payments if step in player.movements[one]["right_steps"]]
        return step, reason, chosen

    games = [
        {"isLate": rng.chance(50), "moves": [one_move() for _ in range(rng.integer(1, 15))]}
        for _ in range(150)
    ]
    for game in page.evaluate(MANY_GAMES, [level, games]):
        said = [
            Accusation(ErrorType(a["reason"]), tuple(a["documents"])) for a in game["accusations"]
        ]
        score = player.judge.score(said, player.answers)
        money_found = int(score.money_found * 100)
        assert game["counted"] == [len(score.found), money_found, score.false, score.wrong_type]
        false, proven = {}, {}  # Where each thing was accused for the first time
        for made, one in zip(said, game["accusations"], strict=True):
            verdict, about = player.judge.weigh(made)
            if verdict.error:
                proven.setdefault(verdict.error, one["step"])
            elif verdict.result == "not_proven":
                false.setdefault((made.type, about), one["step"])
        check_the_bars(player, game, score, set(false.values()))
        check_the_matches(player, game, set(proven.values()))


def check_the_bars(player, game, score, false):
    """The bars of the picture to share: one for each thing that is reviewed."""
    bars, every = Counter(game["bars"]), player.data["bars"]
    assert bars.total() == len(every)
    assert (bars["proven"], bars["missed"]) == (len(score.found), len(score.missed))
    places = {one if one in every else player.movements[one]["right_steps"][0] for one in false}
    assert bars["false"] == len(places - player.errors.keys())


def check_the_matches(player, game, proven):
    """How many payments are right, counted in another way: by invoices, and not by payments."""
    used = [payment for payments in game["pairs"].values() for payment in payments]
    assert len(used) == len(set(used))  # Each one is only in one invoice
    right = 0
    for step, payments in game["pairs"].items():
        fine = [one for one in payments if step in player.movements[one]["right_steps"]]
        right += min(len(fine), len(player.own_payments(step)))
    alone = proven & player.movements.keys() - set(used)  # It proved an error without its invoice
    right += sum(bool(player.movements[one]["right_steps"]) for one in alone)
    if player.level == "hard":
        assert game["matched"] == right


# Other ways to play


@pytest.mark.parametrize("size", [(320, 568), (390, 664), (844, 390), (1140, 720)], ids=str)
def test_other_sizes(visit, site, size):
    """A very small phone, an iPhone with the bars of Safari, a phone on its side and a laptop."""
    page = visit(size, "?lang=es", "practice")
    check(page)
    player = Player(page, site, "hard", "es", "practice").start()
    for _ in range(3):
        player.review(player.game["step"])
    player.press("bring the receipts")
    player = Player(page, site, "normal", "es", "practice").start()
    player.fall_into_the_traps()
    for step in player.data["steps"]:
        if step in player.errors or step in player.traps:
            # The list of every step is only on a computer. The game goes on if the window changes.
            resize(page, "computer")
            player.press(step)
            resize(page, size)
            page.evaluate("scrollTo(0, 0)")
            player.review(step)


def use_keyboard(page, name):
    """Only with the Tab and Enter keys. What comes next is always near."""
    for _ in range(14):
        page.keyboard.press("Tab")
        if page.evaluate("document.activeElement.textContent").startswith(name):
            page.keyboard.press("Enter")
            return
    raise AssertionError(f"{name} is too far")


def test_the_keyboard_is_enough(visit, site):
    page = visit()
    player, t = Player(page, site, "easy"), TEXTS["en"]
    use_keyboard(page, t["levels"]["easy"])
    page.wait_for_selector(".desk")
    while (game := player.game)["phase"] != "finished":
        if reason := player.errors.get(game["step"]):
            use_keyboard(page, t["no"])
            use_keyboard(page, t["reasons"][reason])
            use_keyboard(page, t["accuse"])
            use_keyboard(page, t["next"])
        else:
            use_keyboard(page, t["yes"])
    use_keyboard(page, t["open_envelope"])
    page.wait_for_selector(".results")
    assert not player.check_the_score().missed
    use_keyboard(page, t["share"])
    page.wait_for_selector(".share")
    page.keyboard.press("Escape")
    assert page.locator(".share").count() == 0
    assert page.evaluate("document.activeElement.textContent") == t["share"]


# The language, the photos and what is saved


def test_the_language(visit):
    def title(**options):
        page = visit(**options)
        return page, page.locator("h1").inner_text()

    spanish, english = TEXTS["es"]["headline"], TEXTS["en"]["headline"]
    assert title(query="", locale="es-MX")[1] == spanish
    assert title(query="", locale="en-GB")[1] == title(query="", locale="fr-FR")[1] == english
    page, first = title(query="?lang=en", locale="en-US")
    assert first == english
    page.get_by_role("button", name="Español").click()
    assert page.locator("h1").inner_text() == spanish
    assert page.url.endswith("?lang=es") and page.evaluate("document.documentElement.lang") == "es"
    page.goto(page.url.split("?")[0])
    assert page.locator("h1").inner_text() == spanish  # It remembers it


def test_each_photo_is_downloaded_when_it_is_needed(visit, site):
    page = visit("phone")
    photos = []
    page.on("request", lambda asked: asked.url.endswith(".jpg") and photos.append(asked.url))
    player = Player(page, site, "easy").start()
    player.review(player.game["step"])
    assert photos == []
    step = player.game["step"]
    player.press("see_invoice")
    image = page.get_by_role("dialog").locator("img")
    image.evaluate("(image) => image.decode()")
    check(page)
    assert [Path(url).stem for url in photos] == [step]
    assert step in image.get_attribute("alt")
    assert page.locator(".front[inert]").count() == 1  # Nothing behind it can be used
    player.press("close")
    assert page.get_by_role("dialog").count() == page.locator(".front[inert]").count() == 0
    assert page.evaluate("document.activeElement.textContent") == TEXTS["en"]["see_invoice"]


def test_a_browser_that_does_not_save(visit, site):
    page = visit()
    page.add_init_script(
        "Object.defineProperty(window, 'localStorage', { get() { throw new Error('no'); } });"
    )
    page.reload()
    page.wait_for_selector("h1")
    player = Player(page, site, "easy").start()
    player.press("yes")
    assert page.locator(".ask span").inner_text() == "2 of 6"
    player.press("bring the receipts")
    assert TEXTS["en"]["continue"] in page.locator(".level").first.inner_text()
    player.start()
    assert page.locator(".ask span").inner_text() == "2 of 6"


@pytest.mark.parametrize("saved", ["{", "[]", '{"step": "XX-1"}', "an old game"])
def test_a_saved_game_that_is_wrong(visit, site, saved):
    page = visit()
    player = Player(page, site, "easy").start()
    player.press("yes")
    if saved == "an old game":
        saved = json.dumps(player.game | {"seal": "0" * 64})
    page.evaluate("(text) => localStorage.setItem('receipts easy', text)", saved)
    page.reload()
    page.wait_for_selector(".desk")
    assert page.locator(".ask span").inner_text() == "1 of 6"
    player.press("bring the receipts")
    assert "6 invoices" in page.locator(".level").first.inner_text()


def test_play_again(visit, site):
    page = visit()
    player = Player(page, site, "easy").start()
    player.press("finish")
    page.wait_for_selector(".results")
    assert page.locator("h1").inner_text() == TEXTS["en"]["found_none"]
    page.reload()
    page.wait_for_selector(".results")
    player.press("bring the receipts")
    assert TEXTS["en"]["played"] in page.locator(".level").first.inner_text()
    player.start = lambda: page.locator(".level").first.click()
    player.start()
    page.wait_for_selector(".results")
    player.press("play_again")
    assert "6 invoices" in page.locator(".level").first.inner_text()


# The envelope


def test_another_envelope_is_noticed(visit, site):
    """If somebody changes the answers, the seal that was shown at the start is another one."""
    page = visit()
    player = Player(page, site, "easy").start()
    page.route("**/salt.txt", lambda route: route.fulfill(body="another\n"))
    player.press("finish")
    assert page.locator(".seal .red").inner_text() == TEXTS["en"]["seal_is_wrong"]


def test_a_download_that_fails(browser, site):
    """It says so, and it works the next time."""
    site.page("bring-the-receipts")
    page = browser.new_page()
    page.goto(f"{site.address}/bring-the-receipts/?lang=en")
    failed = TEXTS["en"]["failed"]
    for address, name, place in (
        ("**/levels/easy.json", "Easy", ".desk"),
        ("**/envelope.json", TEXTS["en"]["finish"], ".results"),
    ):
        page.route(address, lambda route: route.abort())
        page.get_by_role("button", name=name).click()
        page.get_by_role("alert").wait_for()
        assert page.get_by_role("alert").inner_text() == failed
        page.unroute(address)
        page.get_by_role("button", name=name).click()
        page.wait_for_selector(place)
    page.context.close()


# To know what is written in a picture
WRITTEN = """() => {
  const pen = CanvasRenderingContext2D.prototype;
  const { fillText } = pen;
  window.written = [];
  pen.fillText = function (words, ...more) {
    window.written.push(words);
    return fillText.call(this, words, ...more);
  };
}"""


@pytest.mark.parametrize("level", ["normal", "hard"])
def test_the_picture_to_share(visit, site, level, tmp_path):
    """After a game with one error proven, a false accusation and the rest missed."""
    page, t = visit(where="practice"), TEXTS["en"]
    player = Player(page, site, level, "en", "practice").start()
    while len(player.accusations) < 2:
        step = player.game["step"]
        if step in player.errors or player.accusations:
            player.review(step)
            continue
        if level == "hard":
            player.find_payments(step)
        player.accuse("wrong_tax")
        player.press("next")
    player.press("finish")
    page.wait_for_selector(".results")
    score = player.check_the_score()
    page.evaluate(WRITTEN)
    player.press("share")
    page.wait_for_selector(".share img")
    page.locator(".share img").evaluate("(image) => image.decode()")
    check(page)

    words = page.evaluate("window.written")
    after = dict(zip(words, words[1:], strict=False))
    assert after[t["errors_proven"]] == f"1 of {len(player.errors)}"
    assert after[t["money_found"]] == money(score.money_found)
    assert after[t["false_accusations"]] == "1"
    if level == "hard":
        assert after[t["payments_matched"]] == player.rows()[t["payments_matched"]]
    else:
        assert after[t["wrong_reasons"]] == "0"
    assert words[-2:] == [t["challenge"], "laloc64.github.io/bring-the-receipts"]
    with page.expect_download() as download:
        page.get_by_role("link", name=TEXTS["en"]["download"]).click()
    assert download.value.suggested_filename == "bring-the-receipts.png"
    download.value.save_as(tmp_path / "receipt.png")
    picture = Image.open(tmp_path / "receipt.png").convert("RGB")
    assert picture.size == (1080, 1350)
    colours = dict((colour, count) for count, colour in picture.getcolors(1 << 24))
    for colour in ("FFC72E", "FFFFFF", "17130A", "1C3FD1", "C2181F"):  # Also a proven and a false
        assert colours[tuple(bytes.fromhex(colour))] > 300
    # It never says which errors there were.
    words += [page.locator(".share").inner_text()]
    words += [page.locator(".share img").get_attribute("alt")]
    secrets = [*player.errors, *(t["reasons"][kind] for kind in player.errors.values())]
    assert not [secret for secret in secrets if secret in " ".join(words)]


def test_sharing_from_a_phone(visit, site, browser):
    if browser.browser_type.name == "firefox":
        pytest.skip("here it does not say that it is a phone")
    page = visit("phone", where="practice")
    page.add_init_script(
        """navigator.canShare = ({ files }) => files.length === 1;
        navigator.share = async ({ files: [file], text }) => {
          window.shared = [file.name, file.type, text];
        };"""
    )
    page.reload()
    page.wait_for_selector("h1")
    player = Player(page, site, "easy", "en", "practice").start()
    resize(page, "computer")
    player.press("finish")
    player.press("share")
    page.get_by_role("button", name=TEXTS["en"]["share_now"], exact=True).click()
    page.wait_for_function("window.shared")
    name, kind, text = page.evaluate("window.shared")
    assert (name, kind) == ("bring-the-receipts.png", "image/png")
    assert text == f"{TEXTS['en']['challenge']} {SITE['address']}"


# The command


def test_the_command_to_play(browser, tmp_path):
    """It creates the page and opens it: here, BROWSER only writes its address."""
    settings = practice_settings(tmp_path, Size.TINY)
    command = [sys.executable, WEB / "build.py", "--open", "--folder", tmp_path]
    command += ["--settings", settings, "--out", tmp_path / "page"]
    game = subprocess.Popen(
        command, stdout=subprocess.PIPE, text=True, env=os.environ | {"BROWSER": "echo %s"}
    )
    try:
        address = next(filter(None, (re.search(r"http://[\w.:]+/", line) for line in game.stdout)))
        page = browser.new_page()
        page.goto(address[0])
        page.locator(".level").first.click()
        page.wait_for_selector(".desk img")
        page.locator(".desk img").first.evaluate("(image) => image.decode()")
        page.close()
    finally:
        game.terminate()
        game.wait(timeout=20)
