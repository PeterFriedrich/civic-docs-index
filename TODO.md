# TODO

The source of truth for what's left. Read first every session; update in place.

**Format contract** (`tools/todo_archive.py` depends on it): top-level items are
`- [ ]` / `- [x]` lines directly under `## Open work`; `###` sub-headings may
group them; closed items are moved to `docs/TODO_archive.md` by the tool, which
leaves a one-line stub under `## Done`. An open item can be stale — reproduce the
symptom and re-measure the stated cause before acting on it.

**Item IDs** (`tools/todo_ids.py`, checked by `tests/test_todo_ids.py`): each
item line starts `- [ ] **T-12. Title.**`. An ID is never reused or renumbered,
and the `## Done` stub keeps it. `python tools/todo_ids.py --next` gives the next
free one; `--assign` numbers items that have none (the check is off until a repo's
first ID). Sub-steps are cited as
"T-12 step 3". `Owner runs:` lines take no ID.

**By-hand actions** only the owner can do (a command a session's permissions
block, a settings change) go under `### Waiting on the owner`, the last group in
`## Open work`, one line each, so they can be collated across repos with
`grep -n '^- \[ \] \*\*Owner runs:'` (anchored, so this example doesn't match):
``- [ ] **Owner runs:** `<command or action>` — why · confirm: `<check>` · urgency · since YYYY-MM-DD``
The SessionStart hook lists the open ones; run each `confirm:` check and tick
the lines that pass.

## Open work

### Session work
- [ ] **T-2. Run the acquisition route tests on the laptop** (`docs/ACQUISITION_TESTS.md`): route C (the owner's own browser, Firefox) first, then A and B (approved 2026-11-16). The checker exists (`src/check_pdf.py`). 2026-11-24: A and B blocked (403 challenge); C got 7 of 7, results table in the doc. Text for all 7 ingested on the laptop (`src/ingest_pdf.py`, private repo `f7680ea`). Left: the owner chooses a route (C now, D for batches?) and it gets a `docs/DECISIONS.md` row; the batch test. Done when a route is chosen.
- [ ] **T-3. `scripts/check_records.py` keeps the last of two manifest rows with one `document_id`** (code review of the search-v1 PR, 2026-11-28; pre-existing). Its dict comprehension drops the earlier row without a word, so its checks see one row. `src/build_index.py` now fails on a duplicate (`test_duplicate_manifest_id_fails`); give the records guard the same error and a test.
- [ ] **T-4. Catalogue crawler** (plan first, it is a new module): meetings 2012 on from the calendar endpoint, agenda and minutes HTML, attachment links. Years before 2012 are unprobed. Count check against the calendar's own totals.
- [ ] **T-5. Test a free-tier hosted database as a second home for the index** (owner's ask, 2026-11-16). First confirm the Oracle Always Free database exists and its limits; that is from memory, unchecked. Done when the same text is loaded and queried there and the result is compared with on-box SQLite: setup, credentials each caller needs, query time.
- [ ] **T-6. An MCP for requests and status, built with search** (owner idea 2026-11-25; timing decided 2026-11-27, `docs/DECISIONS.md`). Not before search ships. One server: `search`, `request_document`, `request_status`; requests in a table in the SQLite index; `docs/WANTED.md` generated from it. Until then requests stay direct messages. It would be a long-running service like `open-data-search`, so ports and the unit are the `server` session's to arrange. Plan first.
- [ ] **T-7. Fill `data/DATA.md`** for the portal source when the crawler lands (endpoints, record keys, the report-number prefix change).
- [ ] **T-8. Crop images for OCR checks, plus a `rotated_pages` manifest column** (owner approved the plan 2026-11-30, then deferred it). `python -m src.ocr_pdf --crop ID --find V1,V2`: locate the rows from tesseract TSV word boxes, crop the band (one row above the first match, so the header is included) at 300 dpi with `pdftoppm -x -y -W -H`, turn it upright with `convert -rotate`, write to gitignored `data/raw/private/crops/` (`--out` overrides), print `file://` links, name any value not found. Rotate only when `tesseract --psm 0` orientation confidence ≥ 5. That threshold comes from 2 PDFs: true calls 13–30, false 180° calls on 9739 pp. 3 and 5 at 1–2; add an `ASSUMPTIONS.md` row. Manifest gains `rotated_pages` (e.g. `10:90;11:90`, empty when none, never a low-confidence guess) for every PDF, not just scans. This changes the data contract, so: the `--recheck` header upgrade, and a `check_records` rule that the listed pages exist. Tests: band calculation from a saved TSV; real-data 295439 crop holds all 5 rates and is upright; 9739 p. 3 not rotated; falsify each. Docs: `ACQUISITION_TESTS.md` §"OCR", a `DECISIONS.md` row. Later, separately: `rotated_pages` in `search --id` output (changes `SPEC_search.md`, a synced file).
- [ ] **T-9. Close the first handover** (`docs/SPEC_other_sources.md`; 15 rows in the private repo's `handover.csv`). After the owner's laptop ingest: run `scripts/check_records.py` (a sha256 that differs from the server copy is an error until the owner accepts it in `mismatch_accepted`), tell `alberta-regional-viz` and `edmonton-tax-viz` the slug ids with `SendMessage` and write the date in `told`, then ask `server` to delete the server copies listed in `server_path`. Done when every row is `told` and the copies are gone.
- [ ] **T-10. The 30 equalized assessment reports: index a text copy?** `alberta-regional-viz` keeps its PDFs (its parser reads pdfplumber word boxes from them) and would accept an index-only copy under the same URLs and sha256 (its `data/raw/equalized/manifest.json`). The owner decides; nothing is deleted either way.
- [ ] **T-11. Utility rates over time for `edmonton-tax-viz`** (owner idea 2026-12-02, plan first: it changes the manifest's meaning and adds a module). Rate pages change in place (EPCOR's "current and historical rates" page shows only 2026), so the history lives in Wayback captures. Proposal: one document per distinct capture, date in the slug, `source_url` the Wayback `id_` URL; a new `src/ingest_web.py` for HTML on the server (route `S`); only captures whose content changed (CDX `collapse=digest`). Probe 2026-12-02: EPCOR water rates page 10 distinct captures since 2025-12, City waste rates page 108 since 2021-07, City PBR page 61 since 2021-08; EPCOR's pre-2025-12 URLs not traced. tax-viz priorities (provisional): (a) EPCOR water/sanitary schedules, every meter size, 2025 on; (b) drainage bylaw and runoff table; (c) waste rates; (d) EDTI/ATCO franchise schedules, not probed. Ingested so far: bylaws 19626 and 19627 and the 2026 waste filing (route `S`). Note: the 19627 copy EPCOR serves is consolidated 2024-01-01, older than the 2026 daily stormwater rate.
- [ ] **T-12. `word_per_line` is measured over the whole file, so a partly affected PDF is neither flagged nor repaired.** `edmonton-bylaw-19626-consolidated-2025-09-16` has 1,448 space-only lines (word-per-line pages, e.g. the definitions) yet `word_per_line=0`. Measure and repair per page instead; reproduce on that file first.

### Waiting on the owner`, the last group in
`## Open work`, one line each, so they can be collated across repos with
`grep -n '^- \[ \] \*\*Owner runs:'` (anchored, so this example doesn't match):
``- [ ] **Owner runs:** `<command or action>` — why · confirm: `<check>` · urgency · since YYYY-MM-DD``
The SessionStart hook lists the open ones; run each `confirm:` check and tick
the lines that pass.

## Open work

### Session work
- [ ] **T-2. Run the acquisition route tests on the laptop** (`docs/ACQUISITION_TESTS.md`): route C (the owner's own browser, Firefox) first, then A and B (approved 2026-11-16). The checker exists (`src/check_pdf.py`). 2026-11-24: A and B blocked (403 challenge); C got 7 of 7, results table in the doc. Text for all 7 ingested on the laptop (`src/ingest_pdf.py`, private repo `f7680ea`). Left: the owner chooses a route (C now, D for batches?) and it gets a `docs/DECISIONS.md` row; the batch test. Done when a route is chosen.
- [ ] **T-3. `scripts/check_records.py` keeps the last of two manifest rows with one `document_id`** (code review of the search-v1 PR, 2026-11-28; pre-existing). Its dict comprehension drops the earlier row without a word, so its checks see one row. `src/build_index.py` now fails on a duplicate (`test_duplicate_manifest_id_fails`); give the records guard the same error and a test.
- [ ] **T-4. Catalogue crawler** (plan first, it is a new module): meetings 2012 on from the calendar endpoint, agenda and minutes HTML, attachment links. Years before 2012 are unprobed. Count check against the calendar's own totals.
- [ ] **T-5. Test a free-tier hosted database as a second home for the index** (owner's ask, 2026-11-16). First confirm the Oracle Always Free database exists and its limits; that is from memory, unchecked. Done when the same text is loaded and queried there and the result is compared with on-box SQLite: setup, credentials each caller needs, query time.
- [ ] **T-6. An MCP for requests and status, built with search** (owner idea 2026-11-25; timing decided 2026-11-27, `docs/DECISIONS.md`). Not before search ships. One server: `search`, `request_document`, `request_status`; requests in a table in the SQLite index; `docs/WANTED.md` generated from it. Until then requests stay direct messages. It would be a long-running service like `open-data-search`, so ports and the unit are the `server` session's to arrange. Plan first.
- [ ] **T-7. Fill `data/DATA.md`** for the portal source when the crawler lands (endpoints, record keys, the report-number prefix change).
- [ ] **T-8. Crop images for OCR checks, plus a `rotated_pages` manifest column** (owner approved the plan 2026-11-30, then deferred it). `python -m src.ocr_pdf --crop ID --find V1,V2`: locate the rows from tesseract TSV word boxes, crop the band (one row above the first match, so the header is included) at 300 dpi with `pdftoppm -x -y -W -H`, turn it upright with `convert -rotate`, write to gitignored `data/raw/private/crops/` (`--out` overrides), print `file://` links, name any value not found. Rotate only when `tesseract --psm 0` orientation confidence ≥ 5. That threshold comes from 2 PDFs: true calls 13–30, false 180° calls on 9739 pp. 3 and 5 at 1–2; add an `ASSUMPTIONS.md` row. Manifest gains `rotated_pages` (e.g. `10:90;11:90`, empty when none, never a low-confidence guess) for every PDF, not just scans. This changes the data contract, so: the `--recheck` header upgrade, and a `check_records` rule that the listed pages exist. Tests: band calculation from a saved TSV; real-data 295439 crop holds all 5 rates and is upright; 9739 p. 3 not rotated; falsify each. Docs: `ACQUISITION_TESTS.md` §"OCR", a `DECISIONS.md` row. Later, separately: `rotated_pages` in `search --id` output (changes `SPEC_search.md`, a synced file).
- [ ] **T-9. Close the first handover** (`docs/SPEC_other_sources.md`; 15 rows in the private repo's `handover.csv`). After the owner's laptop ingest: run `scripts/check_records.py` (a sha256 that differs from the server copy is an error until the owner accepts it in `mismatch_accepted`), tell `alberta-regional-viz` and `edmonton-tax-viz` the slug ids with `SendMessage` and write the date in `told`, then ask `server` to delete the server copies listed in `server_path`. Done when every row is `told` and the copies are gone.
- [ ] **T-10. The 30 equalized assessment reports: index a text copy?** `alberta-regional-viz` keeps its PDFs (its parser reads pdfplumber word boxes from them) and would accept an index-only copy under the same URLs and sha256 (its `data/raw/equalized/manifest.json`). The owner decides; nothing is deleted either way.
- [ ] **T-11. Utility rates over time for `edmonton-tax-viz`** (owner idea 2026-12-02, plan first: it changes the manifest's meaning and adds a module). Rate pages change in place (EPCOR's "current and historical rates" page shows only 2026), so the history lives in Wayback captures. Proposal: one document per distinct capture, date in the slug, `source_url` the Wayback `id_` URL; a new `src/ingest_web.py` for HTML on the server (route `S`); only captures whose content changed (CDX `collapse=digest`). Probe 2026-12-02: EPCOR water rates page 10 distinct captures since 2025-12, City waste rates page 108 since 2021-07, City PBR page 61 since 2021-08; EPCOR's pre-2025-12 URLs not traced. tax-viz priorities (provisional): (a) EPCOR water/sanitary schedules, every meter size, 2025 on; (b) drainage bylaw and runoff table; (c) waste rates; (d) EDTI/ATCO franchise schedules, not probed. Ingested so far: bylaws 19626 and 19627 and the 2026 waste filing (route `S`). Note: the 19627 copy EPCOR serves is consolidated 2024-01-01, older than the 2026 daily stormwater rate.
- [ ] **T-12. `word_per_line` is measured over the whole file, so a partly affected PDF is neither flagged nor repaired.** `edmonton-bylaw-19626-consolidated-2025-09-16` has 1,448 space-only lines (word-per-line pages, e.g. the definitions) yet `word_per_line=0`. Measure and repair per page instead; reproduce on that file first.

- [ ] **T-13. Expansion ideas from `alberta-regional-viz` (2026-12-05); the owner picks which to take.** (1) Alberta municipal tax rate bylaws for the Edmonton- and Calgary-region members; Municipal Affairs' bylaw archive 404s for every pre-2016 year they tried; Calgary's 1998 rate bylaw is their open check A17. (2) Calgary council documents: `pub-calgary.escribemeetings.com` answers 200 (probed 2026-12-05), so the eSCRIBE crawler (T-4) could take a second portal. (3) Edmonton before 2017: City annual reports 2005–2007 (their A8, an FCSS basis change); T-4 reaches 2012, older is unprobed. (4) Ring members' audited financial statements (Spruce Grove 2015, Rocky View police segment note). (5) EMRB and Calgary Metropolitan Region Board documents; annexation Orders in Council (King's Printer). (6) Rate-per-class-per-year tables from the tax bylaw reports. Session's view, sent to the requester as provisional: 2 fits the index best; 1, 3, 4, 5 fit as per-document handovers (`docs/SPEC_other_sources.md`) rather than crawls; 6 is analysis and belongs with the projects that use it.
### Waiting on the owner
- [ ] **Owner runs:** on the laptop, after pulling both repos, add the 3 route S PDFs the server ingested 2026-12-02 (bylaws 19626 and 19627, 2026 waste filing): `python scripts/check_records.py` prints each download URL and command — then tell the server session to delete its copies in `data/raw/private/pdfs/` · confirm: on the server, `python scripts/check_records.py` shows no "PDF held on the server" warning · server disk · since 2026-12-02
- [ ] **Owner runs:** on the laptop, check 295439's five 2026 municipal rates against `pdfs/295439.pdf` (Residential 0.0077419, Farmland 0.0077419, Other Residential 0.0082064, Mature Area Derelict Residential 0.0252216, Non-Residential 0.0252216), add an `ocr_checks.md` row, run `python -m src.ingest_pdf --confirm-ocr 295439`, mark the `WANTED.md` row `confirmed`, then tell `edmonton-tax-viz` — it cites the signed bylaw for Farmland, which Open Data omits · confirm: `.venv/bin/python -m src.search --id 295439` shows `ocr_confirmed` as a date, not null · medium · since 2026-11-30
- [ ] **Owner runs:** on the laptop, after pulling both repos, ingest the 15 handed-over documents: `python scripts/check_records.py` prints each one's download URL and its `src/ingest_pdf.py` command; copying the server file with `scp` instead is fine and gives the same bytes. Then push the private repo. · confirm: `python scripts/check_records.py | grep -c 'not ingested yet'` prints 0 · medium · since 2026-12-01

## Done

Closed items moved out of `## Open work` live in **`docs/TODO_archive.md`** — one line each below, reasoning there.

- [x] **T-1. Tell the requesters about the OCR text** — CLOSED 2026-11-30 · `docs/TODO_archive.md`

- [x] **Try OCR on the laptop** — CLOSED 2026-11-28 · `docs/TODO_archive.md`

- [x] **Extracted text has one word per line in 2 of 6 files: 286947 and 295437** — CLOSED 2026-11-28 · `docs/TODO_archive.md`

- [x] **Build search v1** — CLOSED 2026-11-28 · `docs/TODO_archive.md`
- [x] **The command line reports scans as `no_text: scan`** — CLOSED 2026-11-28 · `docs/TODO_archive.md`

- [x] **Guard: no document text in tracked files.** — CLOSED 2026-11-28 · `docs/TODO_archive.md`

- [x] **Scan detection misses scans with stamped header text.** — CLOSED 2026-11-27 · `docs/TODO_archive.md`

- [x] **Owner runs:** — 2026-11-25 · `docs/TODO_archive.md`
- [x] **Owner runs:** — 2026-11-25 · `docs/TODO_archive.md`

- [x] Owner confirmed the scope and answered the six open questions (2026-11-16); rows in `docs/DECISIONS.md`.
