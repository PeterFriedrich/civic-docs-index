# Method changes

A dated log of changes to how this repo turns a PDF into text or searches it,
for the sibling projects that reuse the text and the tools (`knowledge-distillery`
and `tutoring-sources`, through knowledge-distillery's `docs/SIBLINGS.md` §3).
Owner's approval: 2026-12-11.

**What gets a line:** a commit that changes `src/ingest_pdf.py`'s extraction
(`_extract`, `_join_split_words`, `word_per_line`), `src/ocr_pdf.py`,
`src/check_pdf.py` (it decides text layer or OCR), the `pypdf` pin in
`requirements.txt`, or the shared search interface (`docs/DECISIONS.md`
2026-12-10). A change that leaves the output text and the interface as they were
doesn't need a line.

**Each line:** date, commit, what changed, and `text: changes` or
`text: same`, meaning whether re-extracting a kept PDF would produce different
text. **When it's `text: changes`, message `knowledge-distillery` and
`chemistry-sim` (owner of `tutoring-sources`)** with the line. A change to the
search interface also needs both messages, and before the change, not after
(`docs/CHANGE_PIPELINE.md` §"When to stop and ask").

**What catches a missed line:** `test_extracted_text_is_unchanged` (in
`tests/test_ingest_pdf.py`) extracts a made-up PDF and compares the result
with stored text. It covers the text layer and the one-word-per-line repair,
but not OCR (tesseract's output differs between machines) or layouts the
fixture doesn't have. Each manifest row's `extractor_commit` names the commit
that wrote its text.

| Date | Commit | Change | Text |
|---|---|---|---|
| 2026-12-11 | `f6b6da5` | Baseline: the log starts here. Extraction is pypdf 7.1.0's text layer, with split words rejoined, or `src/ocr_pdf.py` for a scan. | — |
| 2026-12-11 | `7e52cdb` | Manifest gains `extractor` and `extractor_commit`; the next ingest adds them to an older manifest. `test_extracted_text_is_unchanged` fails on any change to the extracted text. | same |
| 2026-12-13 | `1dbd83a` | A page that is at least 90% one-word lines (at least 20 lines) is rebuilt from pypdf's word baselines, word order unchanged; `word_per_line` also flags that bare form (T-14). | changes: 189695 and pages 2-6 of `edmonton-bylaw-19626-consolidated-2025-09-16` on the server; 226114, 236514, 236515 at the laptop's recheck. Words and their order are the same; only line breaks move. |
| 2026-12-23 | `ecb866d` | pypdf's per-page token limit raised from 2,000,000 to 10,000,000 (`src/check_pdf.py`), so a page that is a dense vector map no longer gets the whole file refused (226108 p. 102). | same |
