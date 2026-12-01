# SPEC: documents from sources other than eSCRIBE

**Status: approved by the owner 2026-12-01 and built** (`docs/DECISIONS.md`
row of that date). `docs/SCOPE.md` §"What it does" item 4.

## Why

The owner, 2026-12-01: this project becomes the one private collection of the
civic documents on the box. Projects stop keeping loose PDFs in `~/research/`
and their own data folders, and look them up here. The trigger was `server`
turning `~/research/` into a git repo without downloaded originals.

## Scope change

`docs/SCOPE.md` currently has "Other portals and non-council documents, for
now" as out of scope. Proposed replacement:

- **In:** documents published by a municipality, a provincial ministry or
  agency, or a municipal corporation (e.g. Calgary Housing Company) that a
  project on the box downloaded or asks for: annual reports, advisories,
  bylaws, rate tables.
- **Out:** statistical tables and boundary files (StatCan), datasets a
  pipeline parses as data, and personal files.
- eSCRIBE stays the only **crawled** source. Other documents are added one at
  a time, when a project has one or asks for one.

## Manifest

Decisions searched for: "manifest", "document_id", "route", "DocumentId".
The 2026-11-24 row (PDF kept as `pdfs/<id>.pdf`, a changed file under a known id
refused) and the 2026-11-28 OCR row both hold unchanged; nothing found that
this contradicts.

- **Two columns appended:** `source` (`escribe` or `web`) and `source_url`
  (the exact URL fetched; a Wayback `id_` URL when that is what was fetched).
  eSCRIBE rows get `escribe` and an empty URL, since the portal URL follows
  from the DocumentId. The upgrade works like the 2026-11-28 one: the header
  check accepts the previous header, and `--recheck` rewrites it.
- **IDs:** eSCRIBE documents keep their numeric DocumentId. A web document
  gets a slug matching `^[a-z][a-z0-9-]*$`, built as
  `<publisher>-<kind>-<year>`, e.g. `edmonton-annual-report-2022`. A slug can't
  be all digits, so the two kinds never collide.
- **`src/ingest_pdf.py`:** `--id` takes a DocumentId, or a slug together with
  a required `--url`. New route letter `W`: a direct download on the laptop
  from `source_url`.
- **Search:** it already indexes a manifest document that isn't in the
  catalogue, under its manifest title, with `in_catalogue` 0 and no meetings
  (`src/build_index.py`). The changes are `source_url` in the hits and the
  `--id` output, and `--id` accepting a slug.

Convention: keep the publisher's own identifier where one exists, and a short
readable key plus the original URL where none does. Zotero (item key + URL
field) and Internet Archive (readable item slugs) do this. That's from general
knowledge; I haven't checked their docs for it.

Rejected:
- **Prefixing every id (`escribe:263222`).** It renames the 19 committed text
  files and every id callers already hold (`edmonton-tax-viz` holds 295439).
- **A manifest per source.** Every check would have to run twice.
- **Reusing another project's `.txt` extract.** Text is re-extracted with
  `src/ingest_pdf.py`, so the whole index comes from one extractor, with its
  word-per-line repair and OCR.

## Moving a document here

1. **Server: hash the copy.** This session writes one row per document to
   `handover.csv` in the private repo once its source URL is known:
   `document_id, title, source_url, server_path, holder, sha256, bytes,
   mismatch_accepted, told`. `holder` is the session that downloaded it.
2. **Laptop: download and ingest.** The owner downloads `source_url` and runs
   `src/ingest_pdf.py FILE --id <slug> --url <source_url> --title <title>`
   (route defaults to `W` with `--url`). `scripts/check_records.py` prints
   that command for every handover row not yet ingested. Copying the server
   file to the laptop instead (`scp`) gives the same bytes for certain; the
   URL is still recorded.
3. **Guard:** `scripts/check_records.py` errors when an ingested document's
   sha256 differs from its `handover.csv` row. A mismatch means a Wayback
   capture or a publisher reissue gave different bytes. The owner decides
   whether to keep the new file; its date goes in `mismatch_accepted`.
4. **Tell, then delete.** The project that held the file is told the id by
   `SendMessage`. It changes its references to `--id <slug>`. The owner of the
   folder deletes the copy: `server` for `~/research/`, the project for its own
   `data/`. The date the holder was told goes in `told`; until then
   `scripts/check_records.py` warns.

## First batch: 15 documents, 39 MB on the server

All 15 have a row in the private repo's `handover.csv` (2026-12-01): 12 from
`alberta-regional-viz` (annual reports for Edmonton 2007, 2009, 2021 and 2022
and Calgary 2009, 2016 and 2022 to 2025, Calgary Housing Company 2022, the
Alberta FCSS 2008 overview, and two Municipal Affairs *Advisory Aspects*
issues), and the City of Edmonton historical tax-rate table from
`edmonton-tax-viz`.

How the source URLs were pinned:
- **14 are Wayback `id_` URLs at a capture whose bytes equal the server
  copy.** The capture's SHA-1 digest in the Wayback CDX index equals the
  server file's SHA-1. `alberta-regional-viz` found 10 of them; this session
  re-checked those 10 and found the other 4 (2026-12-01). Each URL is a
  matching capture, not necessarily the one first fetched. A bare-year URL
  such as `2012id_` would have been unsafe: for Calgary 2009, only the 2017
  capture matches.
- **The tax-rate table has its live URL** (`edmonton-tax-viz` fetched it
  2026-11-24), and there is no 2026 Wayback capture. The City updates this
  file, so a new download may differ. Copy the server file instead, or accept
  the newer one with `mismatch_accepted`.

Not in this batch: the StatCan reference guide in
`q1_boundary_audit_2026-10-03/` (outside the scope above).

## Open questions for the owner

1. **The 30 equalized assessment reports** (`alberta-regional-viz/data/raw/equalized/`,
   39 MB). They fit the scope, but that project's `src/fetch_equalized.py`
   downloads them and `src/parse_equalized.py` reads pdfplumber word boxes
   from them, which plain text can't replace. `alberta-regional-viz`'s view
   (2026-12-01): it keeps its own PDFs; this index may hold a text copy for
   search, under the same URLs and sha256. That would be index only, with
   nothing deleted. The owner decides.
2. ~~Missing URLs~~: all found 2026-12-01 (above).

## Guards

Each was checked by breaking the code it guards and watching it fail (2026-12-01).
- `test_web_document_is_ingested_with_its_slug_url_and_route_w`,
  `test_id_and_url_that_do_not_belong_together_are_refused`: `src/ingest_pdf.py`.
- `test_recheck_upgrades_the_pre_source_header`, `test_ocr_check_rows_are_read_for_slug_ids`.
- `test_web_document_is_found_by_text_title_and_slug_with_its_url`,
  `test_id_source_and_url_that_disagree_fail_the_build`,
  `test_escribe_row_with_a_url_fails_the_build`: build and search.
- `test_ingested_file_that_differs_from_the_server_copy_fails_until_accepted`,
  `test_ingested_url_that_differs_from_the_handover_fails`,
  `test_handed_over_document_not_ingested_warns_with_the_laptop_command`,
  `test_handed_over_document_matching_the_server_copy_passes_and_waits_on_told`,
  `test_web_row_with_an_escribe_id_fails`, `test_wanted_rows_with_slug_ids_are_read`:
  `scripts/check_records.py`.
