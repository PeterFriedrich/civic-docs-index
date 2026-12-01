# SCOPE — what this project deliberately does not do

The one hand-kept input to the Claude web brief (`scripts/make_brief.py`, setup
in `docs/CLAUDE_WEB.md`). Everything else in the brief is generated from files
the repo already maintains; this is the list an outside reviewer can't derive —
ideas that were considered and turned down, so they stop coming back as
recommendations.

One bullet each: **the thing**, then why not, and a pointer if a decision row
or doc holds the argument. A turned-down idea that has a locked decision needs
no bullet here — the brief already carries `docs/DECISIONS.md`.

## What it does (confirmed by the owner 2026-11-16)

Evidence and probe results: `docs/ACQUISITION_TESTS.md`. Decision rows:
`docs/DECISIONS.md`.

1. **Catalogue**, crawled on the server from the portal's open endpoints
   (calendar JSON, agenda HTML, minutes HTML): meetings from 2012 on, agenda
   items, attachment file names, DocumentIds, report numbers, minutes text.
2. **Attachment text**, per DocumentId during the route tests and then by
   whole agenda for meetings a project needs. The PDF is
   acquired off the server by whichever route `docs/ACQUISITION_TESTS.md`
   picks, text is extracted per page, and the text plus a manifest row (sha256,
   bytes, pages, route, date) is committed to the private data repo.
3. **Search**: SQLite FTS5 over the catalogue and extracted text, plus exact
   lookup by DocumentId and report number. The index is derived and gitignored.
4. **Civic documents from other sources** (owner, 2026-12-01): documents
   published by a municipality, a provincial ministry or agency, or a
   municipal corporation that a project on the box downloaded or asks for
   (annual reports, advisories, bylaws, rate tables). Added one at a time
   under a slug id with the URL they came from; loose copies elsewhere on the
   box are handed over and then deleted. `docs/SPEC_other_sources.md`.
5. **A JSON command line** other sessions call from their own repo. A hit
   carries DocumentId, meeting, item, page and a passage. A DocumentId without
   text is reported as such, never left out: `scan` when the PDF was acquired
   but has no text layer, `not_acquired` otherwise.

## Out of scope

- **Getting past the Cloudflare challenge on PDFs from the server** (challenge
  solvers, fingerprint spoofing, proxies or other exit IPs). The owner has not
  asked for it; PDFs are acquired off the server. `docs/ACQUISITION_TESTS.md`.
- **Mirroring every attachment.** Text is acquired for the documents and
  meetings sessions ask for. PDF and text sizes are unmeasured, and the server disk is small.
- **Publishing document text or PDFs.** Extracted text lives in the private
  data repo. Names, titles and ids are public and may appear here.
- **Embeddings or semantic search first.** Keyword search and ID lookup answer
  the known questions; embedding is slow on this server. Revisit after FTS5 is
  in use.
- **Answering questions or summarising.** The index returns passages with
  their source; the calling session reads them.
- **A web page or hosted service.** The callers are sessions on this server.
- **A hosted database as the store, for now.** The text files are the source
  of truth, so loading them elsewhere later is one script. A free-tier hosted
  database is to be tested (`TODO.md`).
- **Structured table extraction, for now.** OCR is in (2026-11-28): scans get
  OCR text marked `ocr`, unconfirmed until the owner checks it on request
  (`docs/DECISIONS.md`).
- **Crawling any source but eSCRIBE.** Other civic documents come in one at
  a time (item 4 above), not by crawling another portal or site.
- **Statistical tables, boundary files and pipeline datasets** (StatCan
  tables, Open Data CSVs a project parses), and personal files. They are data
  for the projects that use them, not documents to search.
