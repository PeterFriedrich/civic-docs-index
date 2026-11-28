# SPEC: search (v1)

Status: **proposed 2026-11-28, not approved.** Read this before building or changing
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

The catalogue crawler (`TODO.md`) replaces the jsonl later. It adds agenda
items, minutes text and the years before 2017. The schema below keeps
meetings and documents separate so the crawler only adds rows.

## Index: `data/processed/index.sqlite` (gitignored, derived)

- `documents(document_id PK, title, status, pages, word_per_line, in_catalogue)`
  - `status` is one of `text`, `scan` or `not_acquired`, from the manifest.
  - Every catalogue id gets a row. 5 of the 19 manifest documents are not in the
    2017–2025 catalogue (the 2026 ones and the 2011 report 42331). They get a
    row with `in_catalogue=0`, so they are flagged, not dropped.
- `appearances(document_id, meeting_id, date, meeting)`. This is a separate
  table because 21,885 of the 37,028 ids are posted at more than one meeting,
  for example a committee report re-posted for Council.
- `report_numbers(report, document_id)`. Report numbers are parsed from titles,
  for example `FCS00406`, `CR_6605` or `OCA03356`. The common prefixes are CR,
  FCS, UPE, CS, OCC, CO, IIS, OCM, OCA, EXT and UFCSD, and 23,667 titles carry
  one.
  - Exact lookup goes through this table, not FTS. With the `unicode61`
    tokenizer, `CR_6605` would split into `cr` and `6605`.
- `pages(document_id, page, text)`, plus `pages_fts` (an FTS5 external-content
  table over `text`).
  - Whitespace runs are collapsed to one space at index time. This makes phrase
    search work on the 4 one-word-per-line files (286947, 295437, 9778, 78486)
    without touching `text/`. It removes the search symptom; the extraction
    TODO still owns the cause.
- `titles_fts`, an FTS5 table over the distinct titles.

**Tokenizer:** `porter unicode61 remove_diacritics 2`. Porter stemming lets
"assessments" find "assessment", and quoted phrases still match in order.
SQLite here is 3.26, so the `trigram` tokenizer (3.34+) is unavailable;
substring search is out.

**Rebuild:** `src/build_index.py` writes a temporary file and renames it over
the old index, so a failed build leaves the old index in place. It counts what
it read and what it wrote, and fails on any gap: every manifest row, every text
file, and every catalogue link.

## Command line: `python -m src.search`

```
python -m src.search "lower of the two rates" [--limit 10] [--titles-only]
python -m src.search --id 130904
python -m src.search --report FCS00406
```

Callers run `cd /home/opc/civic-docs-index && .venv/bin/python -m src.search ...`
from their own session. Data paths resolve from the module's location, not the
working directory, and can be overridden with `--root` and `--index`.

The output is a single JSON object:

```json
{"query": "...", "index_built": "2026-11-28T10:00:00",
 "hits": [{"document_id": "130904", "title": "...", "source": "text", "page": 1,
           "snippet": "... [lower] of the two [rates] ...", "rank": -7.2,
           "status": "text", "meetings": [{"meeting_id": "...", "date": "2022/02/22", "meeting": "City Council"}]}],
 "title_only": [{"document_id": "9739", "title": "...", "status": "scan"},
                {"document_id": "<id>", "title": "...", "status": "not_acquired"}]}
```

- Hits from text come first, ranked by `bm25`.
- `title_only` lists documents whose title matched but whose text didn't, with
  their status. A document without text is reported as `scan` or
  `not_acquired`, never left out (SCOPE item 4). This also closes the `TODO.md`
  item "report scans as `no_text: scan`".
- `--id` and `--report` return the document row, its meetings, and the path
  to its text file if it has one.
- **Stale index:** `search` rebuilds first if `manifest.csv`, `text/` or the
  catalogue is newer than the index, so a `git pull` of new text is picked up
  with no extra step. The build time is unmeasured. If it turns out to take
  more than a few seconds, switch to telling the caller to rebuild.

## Guards (tests before the build is called done)

- **Counts:** documents, appearances and pages each match their source counts.
  The test fails when one input row is skipped (a fixture with one malformed
  line).
- **Known answers on real data** (skip without the private repo):
  - a phrase from `text/130904.txt` page 1 finds 130904 page 1;
  - the phrase "Negotiation Commitments" finds 9778, a one-word-per-line file,
    which shows the whitespace collapse works;
  - `--id 295439` reports `scan`;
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
- OCR. A scan is listed with `status: scan` until the OCR trial decides.

## Decisions for the owner before building

1. **Tokenizer:** Porter stemming (recommended) or exact words only.
2. **Stale index:** rebuild automatically on search (recommended) or require an
   explicit build step.
3. **Whitespace collapse at index time** (recommended), so the 4 one-word-per-line
   files are searchable now instead of after re-extraction.
4. **Two new modules,** `src/build_index.py` and `src/search.py`. CLAUDE.md
   needs a plan for a new module; this doc is that plan.
