# SPEC: documents from sources other than eSCRIBE

**Status: proposed 2026-12-01, waiting on the owner's review. Nothing is built.**
When it is approved, the build PR changes `docs/SCOPE.md`, adds the
`docs/DECISIONS.md` row with its guards, and updates `docs/SPEC_search.md`.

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

1. **Server: hash the copy.** The `server` session writes one row per
   document to `handover.csv` in the private repo: id, title, source_url,
   server_path, sha256, bytes.
2. **Laptop: download and ingest.** The owner downloads `source_url` and runs
   `src/ingest_pdf.py --id <slug> --url <source_url> --route W`.
3. **Guard:** `scripts/check_records.py` errors when an ingested document's
   sha256 differs from its `handover.csv` row. A mismatch means a Wayback
   capture or a publisher reissue gave different bytes. The owner decides
   whether to keep the new file, and the row records that.
4. **Tell, then delete.** The project that held the file is told the id by
   `SendMessage`. It changes its references to `--id <slug>`. The owner of the
   folder deletes the copy: `server` for `~/research/`, the project for its own
   `data/`.

## First batch: 15 documents, 39 MB on the server

| Id (proposed) | Server copy | Source URL |
|---|---|---|
| `edmonton-annual-report-2007` | `research/alberta-regional-viz/spending_jumps_2026-10-10/edm_2007_annual.pdf` | Wayback of `www.edmonton.ca/city_government/documents/2007-Annual-Report.pdf`; **timestamp not recorded** |
| `edmonton-annual-report-2021`, `-2022` | same folder, `edm_<year>_annual.pdf` | Wayback of `www.edmonton.ca/sites/default/files/public-files/<year>FinancialAnnualReport.pdf`; **timestamp not recorded** |
| `edmonton-annual-report-2009` | `research/alberta-regional-viz/edmonton_2009_annual_report.pdf` | `web.archive.org/web/2011id_/http://www.edmonton.ca/city_government/documents/2009_Financial_and_Operational_Annual_Report(1).pdf` |
| `calgary-annual-report-2009` | `research/alberta-regional-viz/calgary_2009_annual_report.pdf` | `web.archive.org/web/2012id_/http://www.calgary.ca/CA/fs/Documents/Plans-Budgets-and-Financial-Reports/Annual-Reports/Annual-Report-2009.pdf` |
| `calgary-annual-report-2016`, `-2022` to `-2025` | `spending_jumps_2026-10-10/cal_<year>_annual.pdf` | calgary.ca; path patterns in that folder's README, **host prefix abbreviated** |
| `chc-annual-report-2022` | `spending_jumps_2026-10-10/chc_2022_annual.pdf` | **not recorded** |
| `alberta-fcss-overview-2008` | `spending_jumps_2026-10-10/fcss_2008_overview.pdf` | open.alberta.ca, **exact URL not recorded** |
| `alberta-ma-advisory-1998-issue2`, `alberta-ma-advisory-1999-issue6` | `research/alberta-regional-viz/equalization_basis_2026-11-20/src/ma_advisory_aspects_issue*.pdf` | **not checked yet** |
| `edmonton-historical-tax-rates-2026` | `research/edmonton-tax-viz/human_verification/sources/COE_Historical_Tax_Rates_2026-11-24.pdf` | **not checked yet** |

Wayback URLs with a year-only timestamp (`2011id_`) resolve to the nearest
capture. That may not be the capture the server fetched, so step 3's hash
check may flag those files.

Not in this batch: the StatCan reference guide in
`q1_boundary_audit_2026-10-03/` (outside the scope above).

## Open questions for the owner

1. **The 30 equalized assessment reports** (`alberta-regional-viz/data/raw/equalized/`,
   39 MB). They fit the scope, but that project's `src/fetch_equalized.py`
   downloads them and `src/parse_equalized.py` reads them from that folder.
   Moving them means its pipeline fetches from here. Proposed: a second
   batch, after asking `alberta-regional-viz`.
2. **Missing URLs** (CHC, FCSS, the Calgary host, the Edmonton Wayback
   timestamps, the 3 unchecked files): ask the sessions that downloaded them
   before the laptop step. Any URL they can't supply is found by searching on
   the laptop.

## Tests the build adds

- `src/ingest_pdf.py` refuses a slug without `--url`, and an id that is
  neither digits nor a valid slug.
- `scripts/check_records.py` errors when an ingested document's sha256 differs
  from its `handover.csv` row.
- Search finds a `web` document by text and title, and `--id <slug>` shows its
  `source_url`.
- `--recheck` upgrades a manifest with the pre-2026-12 header.
