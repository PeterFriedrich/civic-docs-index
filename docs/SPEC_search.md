# SPEC: search (v1)

Status: **approved 2026-11-28 and built** (decisions at the end). Read this before building or changing
`src/build_index.py`, `src/search.py`, or the index schema.

This builds what `docs/SCOPE.md` §"What it does" items 3 and 4 commit to, inside
locked rows of `docs/DECISIONS.md`:
- 2026-11-16: the text files and manifest are the source of truth, and search is
  a SQLite FTS5 index rebuilt from them and gitignored.
- 2026-11-27: the MCP comes after search ships, over the same index.

Nothing here reopens those rows.

## Convention followed

- **Search module first, transport second.** The box's one search service,
  `open-data-search` (`edmonton-open-data-landscape`), puts the logic in
  `src/search.py`. Its `src/mcp_server.py` is a thin wrapper that imports it. v1
  builds only the module and a JSON command line, so the later MCP (2026-11-27
  row) wraps it the same way.
- **FTS5 the standard way:** one virtual table per searchable text, `bm25()`
  ranking, and `snippet()` for passages, rebuilt from scratch rather than
  updated in place. Unverified: the claim that Datasette's FTS5 search ranks the
  same way. It is the closest comparable tool, so check it before quoting it.

## Inputs (all read-only; the private repo, `data/raw/private/`)

| Input | What it holds | Size on 2026-11-28 |
|---|---|---|
| `manifest.csv` | one row per acquired document: scanned, word_per_line, pages | 19 rows |
| `text/<id>.txt` | page text, `=== page N ===` blocks | 17 files |
| `catalogue/titles_2017-2025.jsonl` | every agenda attachment link: meeting, date, DocumentId, title | 58,932 links, 37,028 distinct ids, 449 meetings with no links |
| `catalogue/titles_2026.jsonl` (added 2026-12-02; every `catalogue/titles_*.jsonl` is read) | the same, for 2026 meetings, crawled 2026-12-02 | 7,554 links, 3,777 distinct ids, 44 meetings with no links |

The catalogue crawler (`TODO.md`) replaces the jsonl later. It adds agenda
items, minutes text and the years before 2017. The schema below keeps
meetings and documents separate so the crawler only adds rows.

## Index: `data/processed/index.sqlite` (gitignored, derived)

- `documents(document_id PK, title, status, pages, word_per_line, in_catalogue, ocr_confirmed, source_url)`
  - `document_id` is an eSCRIBE DocumentId, or a slug for a document from
    outside eSCRIBE (`edmonton-annual-report-2022`); `source_url` is the URL
    that document was fetched from, null for eSCRIBE
    (`docs/SPEC_other_sources.md`).
  - `status` is one of `text`, `ocr`, `scan` or `not_acquired`, from the
    manifest's `text_source` (`pdf`, `ocr`, `none`; 2026-11-28).
  - `ocr_confirmed` is null until the owner has checked an OCR text against its
    PDF, then that check's date (`docs/WANTED.md` §"confirm requested").
  - Every catalogue id gets a row. 5 of the 19 manifest documents are not in the
    2017–2025 catalogue (the 2026 ones and the 2011 report 42331). They get a
    row with `in_catalogue=0`, so they are flagged, not dropped.
- `appearances(document_id, meeting_id, date, meeting)`, one row per distinct
  document and meeting (37,052). It is a separate table because a document can
  be posted at more than one meeting, for example a committee report re-posted
  for Council; that is 24 of the 37,028 ids so far, and the crawler adds more.
  - The jsonl lists most links twice: 21,879 of its 58,932 link lines are exact
    duplicates (the proposal misread these as 21,885 multi-meeting ids). The
    build counts them in `catalogue_duplicate_lines` and keeps one.
- `report_numbers(report, document_id)`. Report numbers are parsed from titles,
  for example `FCS00406`, `CR_6605` or `OCA03356`, and stored without the
  underscore or space (`CR6605`); lookups are normalised the same way. The
  prefixes are the 16 seen at least 10 times in 2017–2025 titles (`PREFIXES` in
  `src/build_index.py`). CR numbers have 4 digits and the rest 5, so the length
  is fixed per prefix: a longer run is a number fused with a year
  (`CR_44442017…` is CR4444), and 4 digits after a 5-digit prefix is a year
  (`OCA 2018`), not a report. 15,340 rows.
  - Exact lookup goes through this table, not FTS. With the `unicode61`
    tokenizer, `CR_6605` would split into `cr` and `6605`.
- `pages_fts(text, document_id UNINDEXED, page UNINDEXED)`, one row per
  `=== page N ===` block. A plain FTS5 table rather than external content: at
  350 pages the duplicate copy costs nothing.
  - **No whitespace collapse.** The proposal planned one so phrase search would
    work on the 4 one-word-per-line files (286947, 295437, 9778, 78486). Testing
    showed it isn't needed: FTS5 positions are token positions, so a newline is
    no different from a space. Every 4-word phrase in 286947 matched, and 50
    random ones in each of the others, except 2 that cross a page break. Only
    the snippets are tidied for display. Re-extraction on the laptop changes
    nothing here; `scripts/check_records.py` checks the manifest's
    `word_per_line` flag against the text, so a re-extracted file must update it.
- `titles_fts(title, document_id UNINDEXED)`, one row per document. One id
  carries two titles (a "(1).pdf" re-upload); the first is indexed and the
  build counts it in `catalogue_ids_with_variant_titles`.
- `meta`: build time and the read and written counts.

**Tokenizer:** `porter unicode61 remove_diacritics 1` (the proposal's
`remove_diacritics 2` needs SQLite 3.27 and fails to build here). Porter stemming lets
"assessments" find "assessment", and quoted phrases still match in order.
SQLite here is 3.26, so the `trigram` tokenizer (3.34+) is unavailable;
substring search is out.

**Rebuild:** `src/build_index.py` writes a temporary file and renames it over
the old index, so a failed build leaves the old index in place. It counts what
it read and what it wrote, and fails on any gap: a malformed catalogue line, a
manifest row whose text is missing, a duplicate or malformed manifest row, a
text file with no manifest row, text without page markers or with text before
the first one, or a table whose row count differs from what was read.
The real build takes 1.1 s.

## Command line: `python -m src.search`

```
python -m src.search "lower of the two rates" [--limit 10] [--titles-only]
python -m src.search --id 130904
python -m src.search --report FCS00406
```

Callers run `~/civic-docs-index/bin/search ...` (same arguments) from their own
session, in any folder. The wrapper runs from the repo, because `python -m`
puts the caller's folder first on `sys.path` and other projects have their own
`src/` package (2026-12-02). Data paths resolve from the module's location, not
the working directory, and can be overridden with `--root` and `--index`.

The output is a single JSON object:

```json
{"query": "...", "index_built": "2026-11-28T10:00:00",
 "hits": [{"document_id": "130904", "title": "...", "source": "text", "page": 1,
           "snippet": "... [lower] of the two [rates] ...", "rank": -7.2,
           "status": "text", "ocr_confirmed": null, "meetings": [{"meeting_id": "...", "date": "2022/02/22", "meeting": "City Council"}]}],
 "title_only": [{"document_id": "9739", "title": "...", "status": "scan"},
                {"document_id": "<id>", "title": "...", "status": "not_acquired"}]}
```

- Hits from text come first, ranked by `bm25`.
- `title_only` lists documents whose title matched but whose text didn't, with
  their status.
- Every hit and title-only entry carries `source_url`: null for an eSCRIBE
  document, the URL it came from otherwise. A document from outside eSCRIBE
  has no meetings and `in_catalogue=0`.
- Every hit and title-only entry carries `ocr_confirmed`. A hit with `status:
  ocr` and `ocr_confirmed: null` is unchecked OCR: check the numbers you use
  against the PDF, or ask for a confirm. `text_hits_total` and `title_only_total` give the uncut counts,
  so a list cut by `--limit` is visibly cut.
- The query is FTS5 syntax. One FTS5 can't parse, such as `off-highway`, is
  retried with each word quoted, and `query_mode` says `quoted` if either the
  text or the title search needed that. Other SQLite errors are not retried;
  they come back as `{"error": ...}` with exit 1, like a failed build. A document without text is reported as `scan` or
  `not_acquired`, never left out (SCOPE item 4). This also closes the `TODO.md`
  item "report scans as `no_text: scan`".
- `--id` and `--report` return the document row, its meetings, and the path
  to its text file if it has one.
- **Stale index:** `search` rebuilds first if `manifest.csv`, `text/`, a text
  file or the catalogue changed since the last build, so a `git pull` of new
  text is picked up with no extra step. The build stamps the newest input mtime
  it saw *before* reading, and the root it read, in `meta`; a file written
  during a build, a different `--root`, or an index whose `meta.schema` is not
  `build_index.SCHEMA` (built by older code) triggers the next rebuild. `index_rebuilt_now` says when it did. The build
  takes 1.1 s, so this stays.

## Guards (tests before the build is called done)

- **Counts:** documents, appearances and pages each match their source counts.
  The test fails when one input row is skipped (a fixture with one malformed
  line).
- **Known answers on real data** (skip without the private repo):
  - a phrase from `text/130904.txt` page 1 finds 130904 page 1;
  - the phrase "Negotiation Commitments" finds 9778, a one-word-per-line file;
  - `--id 295439` reports `ocr`, `ocr_confirmed` null, with a text path;
  - `--report FCS00406` returns 130904;
  - an acquired id outside the catalogue (42331) is returned with
    `in_catalogue=0`.
- **No silent drop:** a title-only match on a document with no text appears in
  `title_only`.
- Each guard is broken deliberately once (see the `verification` skill) before
  the build PR.

## Not in v1

- The MCP server, the `requests` table and the `WANTED.md` generator. These
  are the next step, per the 2026-11-27 row.
- Minutes text, agenda items and pre-2017 meetings, which wait on the crawler.
- Embeddings and semantic search (`docs/SCOPE.md`).
- ~~OCR. A scan is listed with `status: scan` until the OCR trial decides.~~
  Added 2026-11-28: OCR text is indexed with `status: ocr` (`docs/ACQUISITION_TESTS.md` §"OCR").

## Decisions (owner, 2026-11-28)

1. **Tokenizer:** Porter stemming.
2. **Stale index:** rebuild automatically on search.
3. **Whitespace collapse:** the owner accepted it if it is easy to go back on.
   Testing showed it isn't needed, so it was dropped (see `pages_fts` above).
4. **Two new modules,** `src/build_index.py` and `src/search.py`: approved.

Guards: `tests/test_search.py`; the `word_per_line` check is in
`tests/test_check_records.py`.
