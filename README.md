# bring-the-receipts

An accounting detective that cannot accuse without proof. It will compare the invoices of a company with the payments of its bank and find the errors.

> **Under construction.** Today you can create cases, seal their answers, reveal them and verify them. A judge says if the documents prove an accusation, and a page lets you play three cases on your computer. The detective does not exist yet.

A case is a month of invented invoices and bank movements, with hidden errors and with traps that only look like errors. Creating one uses no AI and no internet.

## Try a case

[`cases/small-f7adda35`](cases/small-f7adda35) is ready to play, and you do not have to install anything:

1. Read the rules in [`case.json`](cases/small-f7adda35/case.json), and the approved suppliers in [`suppliers.csv`](cases/small-f7adda35/suppliers.csv).
2. Open the PDF files: compare the invoices and the credit notes with the bank statement.
3. Write down each error you find, with the documents that prove it. Some things only look like errors.
4. Only then, compare your list with `answers.json` in [`revealed/small-f7adda35`](revealed/small-f7adda35). **It has all the answers, so do not open it before.** With Python, [the judge](#the-judge) can do it for you and give you a score. Use it at the end too, because it shows the errors that you missed.

Play [`tiny-6f4c5967`](cases/tiny-6f4c5967), the easiest case, and [`small-382f64aa`](cases/small-382f64aa) in the same way. Their answers are in `revealed/` too, in the folder with the same name.

The seal of each case was pushed in a commit before the one of its answers.

## Play on a page

Those three cases are also a game with three levels, in English and in Spanish, for a computer or a phone. You see each invoice next to its payment and say if it is right. If it is not, you accuse, and the judge says if you proved it. At the end you open the envelope with the answers, and the page checks its seal.

It is not published yet. This opens it on your computer:

```
uv run --extra pdf python web/build.py --open
```

The page uses no AI, no trackers and no JavaScript libraries, and asks nothing to other pages. Your game is saved only in your browser.

## Create a case

You need Python 3.11 or later, or [uv](https://docs.astral.sh/uv/getting-started/installation/), which installs it.

```
uv run receipts new --seed 42
```

| Option | What it does |
|---|---|
| `--seed TEXT` | A practice case. The same seed always creates the same files |
| `--sealed` | A case with a secret random seed, which nobody sees until the answers are revealed |
| `--size tiny` | 6 invoices, 3 errors and 1 trap, only of the types that anyone can see without knowing accounting |
| `--size small` | 14 to 18 invoices, 3 or 4 errors and 2 traps (default) |
| `--size large` | 50 to 60 invoices, 9 to 12 errors of all the types and 4 to 6 traps |
| `--clean` | Traps, but no errors. Only the answers say so |
| `--pdf` | The invoices, the credit notes and the bank statement in PDF, like the ones of a real company |

The case is in `cases/`:

| File | What it has |
|---|---|
| `case.json` | The company, the dates and the rules. Read it first |
| `suppliers.csv` | The approved suppliers and their bank accounts |
| `invoices.csv`, `invoice_lines.csv` | The invoices of the month, each one with its order number |
| `credit_notes.csv` | The credit notes |
| `bank.csv` | The bank statement, until the 20th of the next month. Each movement has an operation number, to cite it as proof |
| `seal.txt` | The seal of the answers |

The bank statement is like a real one: it does not say which invoice each payment is for, and only some descriptions have its number.

### With PDF files

![Six invoices of a practice case, each one with another layout. Some are scanned.](docs/invoices.jpg)

```
uv run --extra pdf receipts new --seed 42 --pdf
```

| File | What it has |
|---|---|
| `invoice-001.pdf`, `invoice-002.pdf`... | The invoices, in the order of their dates |
| `credit-note-001.pdf`... | The credit notes |
| `bank-statement.pdf` | The bank statement, with one page in a `tiny` case and several in the others |
| `case.json`, `suppliers.csv`, `seal.txt` | The same as before |

Each supplier has its own logo, colours and layout, always the same. About one of every four invoices is scanned: tilted, with noise, and sometimes with a stamp or a coffee stain.

The CSV files with the data of those documents stay in `private/` until `reveal`. Before a case is saved, the program checks in each PDF that every datum is there, next to its label, and that it can be seen: no text touches another one, a drawing, the edge of the page, a stamp or a stain. The scanned invoices pass this check before they are scanned.

## Errors and traps

| Error | Trap: it looks wrong, but the documents explain it |
|---|---|
| An order invoiced twice, with two invoice numbers | Two equal purchases, with two orders |
| An invoice paid twice | An invoice paid in two parts |
| An amount that is not the total | A refund, with its credit note |
| Two digits swapped | A payment in the next month, before the due date |
| A payment without an invoice | An invoice with no payment, or paid only in part, that is not due yet |
| An overdue invoice without a payment | |
| A bank account that is not the approved one | |
| A supplier with almost the name of another | |
| A wrong tax | |

Each order is invoiced only once, so the order number tells a duplicate invoice from a second purchase. Sales, wages, bank fees and the day of a movement are never an error. `case.json` has all the rules.

Before a case is saved, ordinary code reads its files, without the answers, and must find exactly the errors and traps that were hidden. If it does not, the generator tries another combination, always the same one for the same seed.

## The judge

Nobody can accuse without proof. Write your accusations in a JSON file, with the type of error and the numbers printed on the documents:

```json
{
  "case_id": "small-0123abcd",
  "accusations": [
    {"type": "swapped_digits", "documents": ["AB-1234", "OP-012"]}
  ]
}
```

```
uv run receipts judge small-0123abcd accusations.json
```

Add `--lang es` to read the verdicts in Spanish. `case.json` explains the nine types, and each one needs at least these documents:

| Type | Proof |
|---|---|
| `wrong_amount`, `swapped_digits`, `different_bank_account` | An invoice and a payment |
| `duplicate_payment` | Two payments |
| `duplicate_invoice` | Two invoices |
| `lookalike_supplier`, `wrong_tax`, `unpaid_invoice` | An invoice |
| `payment_without_invoice` | A payment |

A refund is not a payment. If something is missing, the judge says only that, whether there is an error or not.

| Verdict | What it means |
|---|---|
| Proven | The documents prove it. The judge shows which ones, the numbers that it compared and the money at stake |
| Wrong type | There is a problem, but of another type. It does not say which one |
| Not proven | The proof is missing, or the documents are right, and it says why. If it is a trap, it explains it |

An accusation can also have the other documents of the same invoice: its payments, its credit note, its refund and its supplier. If a document is of another invoice, the judge says only that they do not go together.

The judge is ordinary code, with no AI and no internet, and uses the same rules that check each new case. Before the reveal, it does not open the answers and never says how many errors are left.

When the case is revealed, `judge` also gives a score. Each error found adds a point, and each false accusation and each wrong type takes one away, in separate lines. An accusation without its proof is a false one. To accuse the same thing twice counts once. It also shows the errors that were not found and how much money was. `receipts explain small-0123abcd` tells every error and every trap of a revealed case.

## The seal

The answers go to `private/`, which Git ignores, with a salt. The case has only the SHA-256 of both, so the author cannot change the answers later. **If you delete `private/`, a sealed case can never be revealed.**

```
uv run receipts reveal small-0123abcd
uv run receipts verify small-0123abcd
```

`reveal` checks the seal and copies the answers and the salt to `revealed/`. It publishes nothing if they do not match.

`verify` is for everyone else. It never reads `private/`. It checks the seal and the SHA-256 of each document, and then creates the case again from its seed to compare it. It needs the same `generator_version` that made the case. The PDF files are not created again, because each system compresses them in another way: `verify` checks their names and their SHA-256, and creates again the data and the answers. It does not need the PDF libraries. On macOS and Linux, you can also check the seal by hand:

```
cat revealed/small-0123abcd/salt.txt revealed/small-0123abcd/answers.json | sha256sum
cat cases/small-0123abcd/seal.txt
```

The seal proves that the answers did not change. It does not prove when the case was created, or that its author did not look at them. A practice case has a seal too, but its seed is public, so anyone can create its answers.

## Limits

- Every company, invoice and bank account is invented. The accounts start with `FAKE-`.
- The cases are simpler than real accounting: one currency, one tax rate, and one approved account per supplier.
- `verify` does not prove that a PDF shows the data of its CSV file. After `reveal`, anyone can compare them.
- Before the reveal, the judge cannot know if someone changed the data of the PDF files in `private/`, because its SHA-256 is with the answers. `reveal` checks it.
- The judge does not remember the accusations. Before the reveal anyone can try as many as they want, and the score counts only the ones in the file.

## Development

```
uv sync --extra dev --extra pdf --extra browser
uv run ruff check .
uv run ruff format --check .
uv run pytest
```

The tests never use the network. If [Tesseract](https://tesseract-ocr.github.io/) is installed, one of them checks that it can read the scanned invoices. `python scripts/make_image.py` creates the image of this file. To stop commits that have a secret or the answers of a case, run `git config core.hooksPath .githooks` once. After changing the dependencies in `pyproject.toml`, run `uv lock`.

`python web/build.py` creates the page in `web/dist/`, which Git ignores. It accepts only revealed cases. The page has no rules of its own: Python asks the judge for every accusation that a player can make, and the JavaScript only looks for the answer. All its texts are in `web/texts.json` and its settings in `web/site.json`.

With the `browser` extra, the tests also play the page in the Chrome of your computer. In GitHub they play it in Chromium, Firefox and WebKit, the engine of Safari. To do the same:

```
uv run playwright install chromium firefox webkit
BROWSERS="chromium firefox webkit" uv run pytest tests/test_browser.py
```

## License

[MIT](LICENSE)
