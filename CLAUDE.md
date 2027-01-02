# Notes for AI coding assistants

Code, tests and docs are written in English. The project is `bring-the-receipts`, its package `bring_the_receipts` and its command `receipts`.

## Non-negotiable rules

- NEVER open, read, list, search or print `private/`: it has the answers of cases that someone is playing. Do not run the reviewer or `receipts judge` on a sealed case, or give hints about it, before it is revealed. To study a case, create one with `--seed` in a temporary folder with `--folder`.
- The tests use only temporary folders, never `cases/`, `private/` or `revealed/` of the project.
- Never commit `private/`. `.githooks/pre-commit` stops it: turn it on once with `git config core.hooksPath .githooks`.
- All math with amounts uses `decimal.Decimal`, never `float`.
- The generator, the reviewer and the tests use no AI and no network, and the package has no dependencies, except the optional ones of `[pdf]`.
- Every company and person is invented. Bank accounts start with `FAKE-` and emails end with `.example`.

## Design

- The same seed gives the same bytes on every system and version of Python. Take every random choice from `rng.py`, never from `random`, and never depend on the order of a set, the locale or today's date.
- If the same seed gives other files, add 1 to `GENERATOR_VERSION` and add the new hashes to `KNOWN` in `tests/test_store.py`. This includes the texts of `case.json` and the format of `answers.json`.
- `models.py` has the data of a case, and `documents.py` is the only module that knows the format of its data files. With `--pdf`, `pdf.py` draws the invoices, the credit notes and the bank statement, and their CSV files (`REPLACED_BY_PDF`) stay in `private/` until `reveal`. A `Ref` names a document by its kind and id, never by its file.
- `reviewer.py` gets only a `Case` read again from its files. Never give it the answers or the drafts of the generator. `reconcile` puts each movement next to what explains it, and `find` looks for errors and traps there.
- `judge.py` gets only a `Case` too. Its rules are the ones of `reviewer.py` and its sentences are in `phrases.py`: never write a rule or a text in it. `report.py` writes what the commands print.
- A verdict is never a clue. The judge checks three things, always in this order: the documents exist and go together, they are the least proof of that type (`LEAST_PROOF` in `models.py`), and only then, if there is an error. If one of the first two fails, it says only that, with or without an error. Money that came in is not a payment. A `Verdict` has only what the player can see.
- The payments, the credit note, the refund and the supplier of an invoice never spoil an accusation about it, and the proof shows only the documents that are needed. A document of another invoice spoils it.
- `judge` takes from `private/` only the files in `REPLACED_BY_PDF`, never `answers.json` or `salt.txt`. The score and `explain` need `revealed/`, and check its seal first. The score counts wrong types apart from false accusations.
- Every sentence is in English and in Spanish, short, for people who do not know accounting. Its amounts are like the ones of the invoices, 1,725.98: `money` in `phrases.py` writes them. `SENTENCES` in `tests/test_judge.py` has an example of each one.
- A `tiny` case is for people who do not know accounting: only `EASY_ERRORS` and invoices paid in parts, and its bank statement always fits in one page.
- The generator hides everything in drafts, and `finish` sorts and numbers them at the end: invoices, orders and bank operations. Nothing in the case can say where an error is, how many there are, or if the case is `--clean`.
- `RULES` in `documents.py` is the law of the game: each order is invoiced only once, and sales, wages, bank fees and the day of a movement are never an error. The reviewer never accuses what the rules allow. If a rule changes, change both.
- The trap of two equal purchases and the error of a duplicate invoice come from the same function, `add_equal_invoices`. Only the order number tells them apart: never add another difference.
- `ONE_PER_SUPPLIER` in `generator.py` and the limits of the due date in `add_invoice` avoid cases with two valid explanations. Those limits change the payment term, never the day of issue: it would be a clue. A payment of a wrong amount always names its invoice: without it, it could be for something else.
- `tests/test_reviewer.py` uses documents written by hand, never generated: otherwise, the generator and the reviewer could share a mistake.
- The seal is the SHA-256 of `salt.txt` followed by `answers.json`. `answers.json` has the SHA-256 of each document, but not of `seal.txt`, because the seal depends on it.
- `verify` never reads `private/`. It never creates the PDF files again, because their bytes change with the system, and it must work without the `[pdf]` libraries.
- `pdf.py` gets only a `Case` and its own `Rng`, never the answers: the look, the scan and the file name of a document cannot depend on an error. A supplier with almost the same name copies the brand of the real one.
- `pdf_check.py` checks each PDF from the PDF itself: every datum next to its label, no text that touches another one, a drawing or the edge, and no mark over a text. Finding a text in the file does not prove that it can be seen. Never skip this check.
- The logos never have letters, every page says "Fictional document", dates have the month in letters or are ISO, and a scanned page weighs less than 400 KB.
- `float` is only for positions in the page, in `brands.py`, `pdf.py`, `pdf_check.py` and `scan.py`.
- The code must run on Windows, macOS and Linux: use `pathlib`, write bytes, and pass `encoding="utf-8"` when opening text files.

## Before finishing a change

Run `ruff check . && ruff format --check . && pytest`. Do not commit, add a git remote or push unless the owner asks.
