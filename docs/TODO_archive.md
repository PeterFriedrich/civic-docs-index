# TODO — archive of CLOSED items

Closed work moved out of `TODO.md` so the file that is read at the start of **every** session carries only live work. **Nothing here is a to-do.**

`TODO.md`'s `## Done` section keeps a one-line entry for each of these, so the *never redo a closed item without asking* rule still works by grepping there; this file holds the reasoning behind each one.

Items are verbatim as they were closed, newest-moved first in the order they appeared in `TODO.md`. Line numbers and "next up" markers inside them are historical — do not act on them.

---

- [x] **Build search v1** per `docs/SPEC_search.md` (proposed 2026-11-28): `src/build_index.py`, `src/search.py`, the guards listed there. — CLOSED 2026-11-28: owner decided all 4 (spec §Decisions); built with `tests/test_search.py`, each guard broken once and red; real build 1.1 s.

- [x] **The command line reports scans as `no_text: scan`**, separate from "not acquired" (`manifest.csv` `scanned=1`), so a caller knows the PDF exists but has no text. — CLOSED 2026-11-28: search reports `status: scan` vs `not_acquired` (`test_title_match_without_text_is_listed_with_status`); `docs/SCOPE.md` item 4 says so.

- [x] **Guard: no document text in tracked files.** Closed 2026-11-28: `tests/test_no_document_text.py` (tracked files under `data/` and `output/` are placeholders only; the private clone and `output/` are gitignored), cited in the `docs/DECISIONS.md` row. The layout (public code, text in the private repo at `data/raw/private/`) is the owner's decision but has no test yet, so it has no `docs/DECISIONS.md` row. Names, titles and ids are allowed; bodies are not. Done when a test fails on a tracked file under `data/` other than `DATA.md` and `.gitkeep`, and the `docs/DECISIONS.md` row cites it in place of `[unverifiable]`.

- [x] **Scan detection misses scans with stamped header text.** `src/check_pdf.py` calls a PDF scanned only when *no* page has text, so 9739 (13 scanned pages, text is only the eSCRIBE stamp "Attachment #1 Page N of 13 Report: CR_6544", 589 bytes, 45 B/page) was ingested as `scanned=0` with a near-empty `text/9739.txt`. `docs/WANTED.md` already calls it a scan. Fix needs a plan (it changes what `scanned` means in the manifest): e.g. a page counts as scanned below some chars-per-page floor, and the file is scanned when most pages are. Done when 9739 re-checks as scanned, with a test, and the manifest row is corrected. **Closed 2026-11-27:** a page under `SCAN_PAGE_BYTES` (100) is thin and a file is a scan when most pages are (`src/check_pdf.py`; tests `test_scan_with_a_stamped_header_on_every_page_is_scanned`, `test_a_few_thin_pages_do_not_make_a_text_file_a_scan`). `python -m src.ingest_pdf --recheck` corrected 9739 to `scanned=1` and deleted its text; no other row changed.

- [x] **Owner runs:** `git pull` in this repo and in `data/raw/private`, on the laptop — the manifest gained a `word_per_line` column 2026-11-25, and an old `src/ingest_pdf.py` would append rows with shifted columns, unnoticed · confirm: `git merge-base --is-ancestor 56e346e HEAD && git -C data/raw/private merge-base --is-ancestor 0db6e97 HEAD` on the laptop · before the downloads below · since 2026-11-25

- [x] **Owner runs:** download each `wanted` row of `docs/WANTED.md` in Firefox on the laptop (286336 first), then `src/ingest_pdf.py` on it — requesters are waiting, and eSCRIBE answers curl with a 403 challenge · confirm: `grep -c '| wanted |$' docs/WANTED.md` prints 0 · 286336 soon (`edmonton-tax-viz` waiting), the rest no deadline · since 2026-11-25
