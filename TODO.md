# TODO

The source of truth for what's left. Read first every session; update in place.

**Format contract** (`tools/todo_archive.py` depends on it): top-level items are
`- [ ]` / `- [x]` lines directly under `## Open work`; `###` sub-headings may
group them; closed items are moved to `docs/TODO_archive.md` by the tool, which
leaves a one-line stub under `## Done`. An open item can be stale — reproduce the
symptom and re-measure the stated cause before acting on it.

## Open work

### Waiting on the owner

### Session work
- [ ] **Tell the requesters about the OCR text** (2026-11-28): `edmonton-tax-viz` for 295439 (it uses 295437; the OCR is a cross-check) and `alberta-regional-viz` for 9739 (the OIC; it said 9739 doesn't block it). Say it is `status: ocr`, unconfirmed, and how to ask for a confirm (`docs/WANTED.md` §"confirm requested"). Neither was reachable from the laptop (Remote Control off). Then mark both `WANTED.md` rows told. Done when both are told.
- [ ] **Run the acquisition route tests on the laptop** (`docs/ACQUISITION_TESTS.md`): route C (the owner's own browser, Firefox) first, then A and B (approved 2026-11-16). The checker exists (`src/check_pdf.py`). 2026-11-24: A and B blocked (403 challenge); C got 7 of 7, results table in the doc. Text for all 7 ingested on the laptop (`src/ingest_pdf.py`, private repo `f7680ea`). Left: the owner chooses a route (C now, D for batches?) and it gets a `docs/DECISIONS.md` row; the batch test. Done when a route is chosen.
- [ ] **`scripts/check_records.py` keeps the last of two manifest rows with one `document_id`** (code review of the search-v1 PR, 2026-11-28; pre-existing). Its dict comprehension drops the earlier row without a word, so its checks see one row. `src/build_index.py` now fails on a duplicate (`test_duplicate_manifest_id_fails`); give the records guard the same error and a test.
- [ ] **Catalogue crawler** (plan first, it is a new module): meetings 2012 on from the calendar endpoint, agenda and minutes HTML, attachment links. Years before 2012 are unprobed. Count check against the calendar's own totals.
- [ ] **Test a free-tier hosted database as a second home for the index** (owner's ask, 2026-11-16). First confirm the Oracle Always Free database exists and its limits; that is from memory, unchecked. Done when the same text is loaded and queried there and the result is compared with on-box SQLite: setup, credentials each caller needs, query time.
- [ ] **An MCP for requests and status, built with search** (owner idea 2026-11-25; timing decided 2026-11-27, `docs/DECISIONS.md`). Not before search ships. One server: `search`, `request_document`, `request_status`; requests in a table in the SQLite index; `docs/WANTED.md` generated from it. Until then requests stay direct messages. It would be a long-running service like `open-data-search`, so ports and the unit are the `server` session's to arrange. Plan first.
- [ ] **Fill `data/DATA.md`** for the portal source when the crawler lands (endpoints, record keys, the report-number prefix change).

## Done

Closed items moved out of `## Open work` live in **`docs/TODO_archive.md`** — one line each below, reasoning there.

- [x] **Try OCR on the laptop** — CLOSED 2026-11-28 · `docs/TODO_archive.md`

- [x] **Extracted text has one word per line in 2 of 6 files: 286947 and 295437** — CLOSED 2026-11-28 · `docs/TODO_archive.md`

- [x] **Build search v1** — CLOSED 2026-11-28 · `docs/TODO_archive.md`
- [x] **The command line reports scans as `no_text: scan`** — CLOSED 2026-11-28 · `docs/TODO_archive.md`

- [x] **Guard: no document text in tracked files.** — CLOSED 2026-11-28 · `docs/TODO_archive.md`

- [x] **Scan detection misses scans with stamped header text.** — CLOSED 2026-11-27 · `docs/TODO_archive.md`

- [x] **Owner runs:** — 2026-11-25 · `docs/TODO_archive.md`
- [x] **Owner runs:** — 2026-11-25 · `docs/TODO_archive.md`

- [x] Owner confirmed the scope and answered the six open questions (2026-11-16); rows in `docs/DECISIONS.md`.
