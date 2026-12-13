"""Ingest one acquired PDF into the private data repo: check, keep, extract, record.

    python -m src.ingest_pdf FILE --id DOCUMENT_ID [--title T] [--route C] [--obtained YYYY-MM-DD]
                             [--root data/raw/private]
    python -m src.ingest_pdf FILE --id SLUG --url URL [--title T] [--route W] ...
    python -m src.ingest_pdf --recheck [--root data/raw/private]
    python -m src.ingest_pdf --confirm-ocr DOCUMENT_ID [--root data/raw/private]

Writes, under --root:
  pdfs/<id>.pdf     a copy of the file (gitignored in the private repo; kept for re-extraction)
  text/<id>.txt     extracted text, one "=== page N ===" block per page; for a scan,
                    OCR text (src/ocr_pdf.py) when tesseract is installed, else none
  manifest.csv      one row per document

text_source says where the text came from: pdf (the text layer), ocr, or none
(a scan with no OCR yet). ocr_confirmed is empty until the owner has checked an
OCR text against its PDF; it holds that check's date, and the check itself is a
row in ocr_checks.md under --root (what was compared, what was wrong).
--confirm-ocr copies the newest ocr_checks.md date for the id into the manifest,
so a confirmation cannot exist without its log row.

source says where the document comes from (docs/SPEC_other_sources.md):
escribe, with the numeric DocumentId as its id and no source_url, or web, with
a slug id (edmonton-annual-report-2022) and the exact URL fetched as source_url.
A slug id needs --url; a DocumentId refuses one.

The id is passed in because the browser saves under the attachment title, so it
cannot be read from the file name. A file that fails src/check_pdf is refused
and nothing is written. A scanned file still gets its manifest row (scanned=1),
so it is flagged, not dropped. Re-ingesting an id with the same sha256 is a
no-op, except that it keeps the PDF when pdfs/<id>.pdf is missing (how the
laptop takes a route S or U PDF the server ingested); with a different sha256 it is
refused. Text that comes out one word per
line is repaired (_join_split_words for space-only lines between words,
_rejoin_by_baseline for bare ones); if it still is, it is kept but flagged
(word_per_line=1). A manifest whose header is not FIELDS
is refused rather than appended to with misaligned columns.

--recheck re-runs the check and extraction on every kept pdfs/<id>.pdf after a
change to either: it rewrites the derived columns (pages, text_bytes, scanned,
word_per_line) and text/<id>.txt, deleting the text of a row that is now a scan.
Title, route and dates stay. A row with no kept PDF, or whose PDF no longer
matches its sha256, is reported and left as it is; so is an OCR row when
tesseract is missing, rather than losing its text. If an OCR text changes, its
ocr_confirmed is cleared: the check was of the old text. One JSON line per
changed or skipped row. A manifest with the previous header (before
text_source and ocr_confirmed, or before source and source_url) is upgraded by
--recheck: text_source from scanned, ocr_confirmed empty, source escribe,
extractor and extractor_commit empty.

extractor names the step that wrote text/<id>.txt (ingest_pdf for the text
layer, ocr_pdf for OCR, empty when there is no text), and extractor_commit the
commit of this repo that ran it, with -dirty when the extraction code had
uncommitted edits. Sibling projects compare them with docs/METHOD_CHANGES.md.
Rows from before 2026-12-11 leave both empty. Ingesting into a manifest with
the header from just before them adds the two columns, blank, to every row
(no --recheck needed, so no scan is re-OCR'd); --recheck fills them for a row
whose text it rewrites or re-extracts unchanged from a kept PDF, and an
unchanged row that already has them keeps its commit.

Exit codes: 0 ingested or already present; 1 refused (2 is argparse's).
"""
import argparse
import csv
import datetime
import importlib.metadata
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

from pypdf import PdfReader

from src import ocr_pdf
from src.check_pdf import check

FIELDS = ["document_id", "title", "sha256", "bytes", "pages", "text_bytes", "scanned", "word_per_line", "route", "obtained",
          "ingested", "text_source", "ocr_confirmed", "source", "source_url", "extractor", "extractor_commit"]
PREVIOUS_FIELDS = FIELDS[:11]  # before 2026-11-28; --recheck upgrades it
PRE_SOURCE_FIELDS = FIELDS[:13]  # before 2026-12-01; --recheck upgrades it
PRE_EXTRACTOR_FIELDS = FIELDS[:15]  # before 2026-12-11; --recheck upgrades it
OLD_HEADERS = (PREVIOUS_FIELDS, PRE_SOURCE_FIELDS, PRE_EXTRACTOR_FIELDS)
EXTRACTORS = {"pdf": "ingest_pdf", "ocr": "ocr_pdf", "none": ""}  # text_source -> extractor
REPO = Path(__file__).resolve().parent.parent
# What decides the text: a dirty edit to one of these makes the commit not describe the code that ran.
EXTRACTION_FILES = ["src/ingest_pdf.py", "src/ocr_pdf.py", "src/check_pdf.py", "requirements.txt"]
COMMIT = re.compile(r"[0-9a-f]{40}(-dirty)?(-unmerged)?")
OCR_CHECKS = "ocr_checks.md"
DOCUMENT_ID = re.compile(r"[0-9]+")
# <publisher>-<kind>-<year>: at least one hyphen, none doubled or trailing, so a plain word is never an id.
SLUG_PATTERN = r"[a-z][a-z0-9]*(?:-[a-z0-9]+)+"
SLUG = re.compile(SLUG_PATTERN)
ANY_ID = r"[0-9]+|" + SLUG_PATTERN


def id_problem(doc_id: str, source: str, url: str) -> str | None:
    """Why an id, source and source_url don't belong together, or None."""
    if source == "escribe":
        if not DOCUMENT_ID.fullmatch(doc_id):
            return f"an eSCRIBE id is a numeric DocumentId, got {doc_id!r}"
        if url:
            return "an eSCRIBE document has no source_url: the portal URL follows from the DocumentId"
    elif source == "web":
        if not SLUG.fullmatch(doc_id):
            return f"a web document's id is a slug like edmonton-annual-report-2022, got {doc_id!r}"
        if not url.startswith(("https://", "http://")):
            return f"a web document needs the URL it was fetched from, got {url!r}"
    else:
        return f"source is escribe or web, got {source!r}"
    return None

# Space-only lines per line of text: 1.05 and 1.09 on 286947 and 295437, at most 0.15 on the 4 good files.
WORD_PER_LINE_RATIO = 0.5


# Share of text lines holding a single word: 1.00 on 189695, 226114, 236514, 236515; at most 0.67 (164273,
# a table) on the other 34 texts, 2026-12-13. A short page of one-word lines (a title, a list) is not enough.
ONE_WORD_LINE_SHARE = 0.9
ONE_WORD_MIN_LINES = 20


def _space_line_form(text: str) -> bool:
    """A space-only line between every word (Skia, seen 2026-11-25)."""
    lines = text.splitlines()
    spaces = sum(1 for line in lines if line and not line.strip())
    words = sum(1 for line in lines if line.strip())
    return words > 0 and spaces / words >= WORD_PER_LINE_RATIO


def _bare_line_form(text: str) -> bool:
    """Every word on a line of its own with no space-only lines between (iText, seen 2026-12-13)."""
    lines = [line for line in text.splitlines() if line.strip() and not line.startswith("=== page ")]
    one = sum(1 for line in lines if len(line.split()) == 1)
    return len(lines) >= ONE_WORD_MIN_LINES and one / len(lines) >= ONE_WORD_LINE_SHARE


def word_per_line(text: str) -> bool:
    """True when the text comes out one word per line, in either form pypdf has produced."""
    return _space_line_form(text) or _bare_line_form(text)


def _rejoin_by_baseline(page, plain: str) -> str:
    """Rebuild a page whose every word pypdf put on its own line, keeping plain mode's word order.

    iText draws each word in its own BT/ET block from a flipped matrix with a Td inside, and pypdf's
    plain mode starts a line at each. The words still carry their baseline: a word on the same baseline
    as the one before it, and to its right, joins it with a space; anything else starts a line. Unlike
    layout mode (rejected 2026-11-28) nothing is reordered. If the rebuilt words differ from plain's in
    any way, plain is kept.
    """
    words = []

    def visit(text, cm, tm, font, size):
        if text.strip():
            x = tm[4] * cm[0] + tm[5] * cm[2] + cm[4]
            y = tm[4] * cm[1] + tm[5] * cm[3] + cm[5]
            words.append((text.strip("\n"), x, y, size))

    page.extract_text(visitor_text=visit)
    out, prev = [], None
    for text, x, y, size in words:
        if prev is not None:
            same_line = abs(y - prev[1]) <= 0.3 * max(size, prev[2], 1) and x > prev[0]
            out.append(" " if same_line else "\n")
        out.append(text)
        prev = (x, y, size)
    rebuilt = "".join(out)
    return rebuilt if rebuilt.split() == plain.split() else plain


def _join_split_words(page: str) -> str:
    """Rejoin a page whose words pypdf split onto lines of their own.

    Some renderers (Google Docs' Skia; an iText file too) draw every word and every
    space glyph in its own BT/ET block, each restarting from a flipped matrix, and
    pypdf's plain mode starts a line at each. A space then extracts as a line holding
    one space. Joining those back keeps plain mode's word order; layout mode was
    tried and drops or reorders text on 78486 and the good files (2026-11-28).
    Only for flagged files: in good ones the same line is a real paragraph break.
    """
    return page.replace("\n \n", " ")


def _pypdf_matches_pin() -> bool:
    pin = re.search(r"^pypdf==(\S+)", (REPO / "requirements.txt").read_text(encoding="utf-8"), re.M)
    return bool(pin) and importlib.metadata.version("pypdf") == pin.group(1)


def extractor_commit() -> str:
    """HEAD of this repo, so siblings can place the text against docs/METHOD_CHANGES.md. Raises if git can't say.

    -dirty: the commit doesn't describe what ran (uncommitted edits to the extraction files, or an
    installed pypdf other than the pinned one). -unmerged: HEAD isn't on origin/master, so the commit
    may exist only on this machine or a branch.
    """
    def git(*args: str, check: bool = True) -> subprocess.CompletedProcess:
        return subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, text=True, check=check)
    head = git("rev-parse", "HEAD").stdout.strip()
    dirty = git("status", "--porcelain", "--", *EXTRACTION_FILES).stdout.strip() or not _pypdf_matches_pin()
    merged = git("merge-base", "--is-ancestor", "HEAD", "origin/master", check=False).returncode == 0
    return head + ("-dirty" if dirty else "") + ("" if merged else "-unmerged")


def extractor_problem(row: dict) -> str | None:
    """Why a row's extractor and extractor_commit don't fit its text_source, or None. Both empty is an old row."""
    extractor, commit = row.get("extractor") or "", row.get("extractor_commit") or ""
    if not extractor and not commit:
        return None
    if extractor != EXTRACTORS.get(row.get("text_source"), ""):
        return f"extractor={extractor!r} doesn't fit text_source={row.get('text_source')}"
    if not extractor:
        return f"extractor_commit={commit!r} on a row with no text (text_source={row.get('text_source')})"
    if not COMMIT.fullmatch(commit):
        return f"extractor_commit={commit!r} is not a 40-character commit (with optional -dirty, -unmerged)"
    return None


def _read_manifest(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _extract(file: Path, doc_id: str, root: Path, result: dict) -> dict:
    """Write or delete text/<id>.txt from a checked file; return the derived manifest columns."""
    scanned = result["status"] != "ok"
    txt = root / "text" / f"{doc_id}.txt"
    wpl = False
    if scanned and not ocr_pdf.available():
        txt.unlink(missing_ok=True)
        source = "none"
    else:
        if scanned:
            pages, source = ocr_pdf.ocr(file), "ocr"
        else:
            reader = PdfReader(file)
            pages, source = [p.extract_text() or "" for p in reader.pages], "pdf"
            if _space_line_form("\n".join(pages)):
                pages = [_join_split_words(t) for t in pages]
            # Per page, unlike the join above (T-12): a rebuilt page keeps exactly plain's words, so a miss costs nothing.
            pages = [_rejoin_by_baseline(p, t) if _bare_line_form(t) else t for p, t in zip(reader.pages, pages)]
        text = "".join(f"=== page {i} ===\n{t.rstrip()}\n\n" for i, t in enumerate(pages, 1))
        wpl = word_per_line(text)
        txt.parent.mkdir(parents=True, exist_ok=True)
        txt.write_text(text, encoding="utf-8")
    return {"pages": result["pages"], "text_bytes": result["text_bytes"], "scanned": int(scanned), "word_per_line": int(wpl),
            "text_source": source}


def recheck(root: Path) -> list[dict]:
    manifest = root / "manifest.csv"
    with manifest.open(newline="", encoding="utf-8") as f:
        header = next(csv.reader(f), [])
    if header != FIELDS and header not in OLD_HEADERS:
        return [{"status": "refused", "reason": [f"manifest header is {header}, expected {FIELDS}"]}]
    try:
        commit = extractor_commit()
    except (OSError, subprocess.CalledProcessError) as e:
        return [{"status": "refused", "reason": [f"git can't name this repo's commit for extractor_commit: {e}"]}]
    rows, report = _read_manifest(manifest), []
    if header != FIELDS:
        for row in rows:
            row.setdefault("text_source", "none" if row["scanned"] == "1" else "pdf")
            row.setdefault("ocr_confirmed", "")
            if header != PRE_EXTRACTOR_FIELDS:
                row["source"], row["source_url"] = "escribe", ""
            row["extractor"], row["extractor_commit"] = "", ""
        report.append({"status": "upgraded", "reason": [f"manifest gained {', '.join(FIELDS[len(header):])}"]})
    for row in rows:
        pdf = root / "pdfs" / f"{row['document_id']}.pdf"
        if not pdf.exists():
            report.append({"document_id": row["document_id"], "status": "skipped", "reason": ["no kept PDF"]})
            continue
        result = check(pdf)
        if result["status"] == "fail" or result["sha256"] != row["sha256"]:
            why = result["failures"] or [f"kept PDF sha256 {result['sha256'][:12]} is not the manifest's {row['sha256'][:12]}"]
            report.append({"document_id": row["document_id"], "status": "skipped", "reason": why})
            continue
        if row["text_source"] == "ocr" and not ocr_pdf.available():
            report.append({"document_id": row["document_id"], "status": "skipped",
                           "reason": ["OCR text kept: pdftoppm or tesseract is not installed here"]})
            continue
        txt = root / "text" / f"{row['document_id']}.txt"
        before = txt.read_text(encoding="utf-8") if txt.exists() else None
        new = {k: str(v) for k, v in _extract(pdf, row["document_id"], root, result).items()}
        after = txt.read_text(encoding="utf-8") if txt.exists() else None
        if row["ocr_confirmed"] and (new["text_source"] != "ocr" or after != before):
            new["ocr_confirmed"] = ""
        new["extractor"] = EXTRACTORS[new["text_source"]]
        if after != before or not row["extractor"] or new["extractor"] != row["extractor"]:
            new["extractor_commit"] = commit if new["extractor"] else ""
        else:
            new["extractor_commit"] = row["extractor_commit"]  # same text from the same step: its commit still holds
        changed = {k: [row[k], v] for k, v in new.items() if row[k] != v}
        if changed:
            row.update(new)
            report.append({"document_id": row["document_id"], "status": "changed", "changed": changed})
    with manifest.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    return report


def _write_manifest(path: Path, rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)  # a row missing a column (an older header) gets it blank
        w.writeheader()
        w.writerows(rows)


def ingest(file: Path, doc_id: str, root: Path, title: str, route: str, obtained: str, today: str,
           source_url: str = "") -> dict:
    source = "web" if source_url else "escribe"
    problem = id_problem(doc_id, source, source_url)
    if problem:
        return {"document_id": doc_id, "status": "refused", "reason": [problem]}
    result = check(file)
    if result["status"] == "fail":
        return {"document_id": doc_id, "status": "refused", "reason": result["failures"]}

    manifest = root / "manifest.csv"
    header = FIELDS
    if manifest.exists():
        with manifest.open(newline="", encoding="utf-8") as f:
            header = next(csv.reader(f), [])
        if header not in (FIELDS, PRE_EXTRACTOR_FIELDS):  # the latter gains two blank columns below
            why = f"manifest header is {header}, expected {FIELDS}"
            if header in OLD_HEADERS:
                why += "; run --recheck once to upgrade it"
            return {"document_id": doc_id, "status": "refused", "reason": [why]}
    rows = _read_manifest(manifest)
    prior = [r for r in rows if r["document_id"] == doc_id]
    if prior:
        if prior[0]["sha256"] == result["sha256"]:
            if prior[0].get("source_url", "") != source_url:
                return {"document_id": doc_id, "status": "refused",
                        "reason": [f"already ingested from {prior[0]['source_url']!r}, not {source_url!r}"]}
            kept = root / "pdfs" / f"{doc_id}.pdf"
            if not kept.exists():  # text came from the server (route S or U); the laptop keeps the PDF
                kept.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(file, kept)
                return {"document_id": doc_id, "status": "pdf added"}
            return {"document_id": doc_id, "status": "already ingested"}
        return {
            "document_id": doc_id,
            "status": "refused",
            "reason": [f"sha256 differs from the manifest ({prior[0]['sha256'][:12]} vs {result['sha256'][:12]})"],
        }

    try:
        commit = extractor_commit()
    except (OSError, subprocess.CalledProcessError) as e:
        return {"document_id": doc_id, "status": "refused",
                "reason": [f"git can't name this repo's commit for extractor_commit: {e}"]}
    (root / "pdfs").mkdir(parents=True, exist_ok=True)
    shutil.copyfile(file, root / "pdfs" / f"{doc_id}.pdf")
    row = {
        "document_id": doc_id,
        "title": title,
        "sha256": result["sha256"],
        "bytes": result["bytes"],
        **_extract(file, doc_id, root, result),
        "route": route,
        "obtained": obtained,
        "ingested": today,
        "ocr_confirmed": "",
        "source": source,
        "source_url": source_url,
    }
    row["extractor"] = EXTRACTORS[row["text_source"]]
    row["extractor_commit"] = commit if row["extractor"] else ""
    scanned, wpl = bool(row["scanned"]), bool(row["word_per_line"])
    out = {"document_id": doc_id, "status": "ingested", "scanned": bool(scanned), "word_per_line": wpl,
           "text_source": row["text_source"], "pages": result["pages"]}
    if header == PRE_EXTRACTOR_FIELDS:  # blank columns for the old rows; not --recheck, which would re-OCR scans
        _write_manifest(manifest, rows + [row])
        out["manifest"] = "gained extractor, extractor_commit"
        return out
    new = not manifest.exists()
    with manifest.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if new:
            w.writeheader()
        w.writerow(row)
    return out


def ocr_check_dates(md: str) -> dict[str, list[str]]:
    """id -> dates of its rows in ocr_checks.md (table rows "| <id> | YYYY-MM-DD | ...")."""
    dates: dict[str, list[str]] = {}
    for line in md.splitlines():
        m = re.match(rf"^\| ({ANY_ID}) \| (\d{{4}}-\d{{2}}-\d{{2}}) \|", line.strip())
        if m:
            dates.setdefault(m.group(1), []).append(m.group(2))
    return dates


def confirm_ocr(root: Path, doc_id: str) -> dict:
    manifest = root / "manifest.csv"
    rows = _read_manifest(manifest)
    row = next((r for r in rows if r["document_id"] == doc_id), None)
    if row is None or row.get("text_source") != "ocr":
        return {"document_id": doc_id, "status": "refused", "reason": ["not an OCR document in manifest.csv"]}
    log = root / OCR_CHECKS
    dates = ocr_check_dates(log.read_text(encoding="utf-8")).get(doc_id) if log.exists() else None
    if not dates:
        return {"document_id": doc_id, "status": "refused",
                "reason": [f"no row for {doc_id} in {OCR_CHECKS}: write what you compared there first"]}
    row["ocr_confirmed"] = max(dates)
    with manifest.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    return {"document_id": doc_id, "status": "confirmed", "ocr_confirmed": row["ocr_confirmed"]}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("file", type=Path, nargs="?")
    ap.add_argument("--id", help="eSCRIBE DocumentId, or a slug for a web document (needs --url)")
    ap.add_argument("--url", default="", help="the exact URL a web document was fetched from")
    ap.add_argument("--recheck", action="store_true", help="re-check every kept PDF and update its manifest row")
    ap.add_argument("--confirm-ocr", metavar="ID", help=f"record the owner's check of an OCR text (needs its {OCR_CHECKS} row)")
    ap.add_argument("--title", help="attachment title (default: the file name without .pdf)")
    ap.add_argument("--route", help="acquisition route, docs/ACQUISITION_TESTS.md (default C; W with --url)")
    today = datetime.date.today().isoformat()
    ap.add_argument("--obtained", default=today, help="date the file was downloaded")
    ap.add_argument("--root", type=Path, default=Path("data/raw/private"))
    args = ap.parse_args(argv)
    if args.confirm_ocr:
        out = confirm_ocr(args.root, args.confirm_ocr)
        print(json.dumps(out))
        return 1 if out["status"] == "refused" else 0
    if args.recheck:
        if args.file or args.id:
            ap.error("--recheck takes no FILE or --id")
        report = recheck(args.root)
        for r in report:
            print(json.dumps(r))
        return 1 if any(r["status"] == "refused" for r in report) else 0
    if not (args.file and args.id):
        ap.error("FILE and --id are required (or use --recheck)")
    problem = id_problem(args.id, "escribe" if DOCUMENT_ID.fullmatch(args.id) else "web", args.url)
    if problem:
        ap.error(problem)
    route = args.route or ("W" if args.url else "C")
    out = ingest(args.file, args.id, args.root, args.title or args.file.stem, route, args.obtained, today, args.url)
    print(json.dumps(out))
    return 1 if out["status"] == "refused" else 0


if __name__ == "__main__":
    sys.exit(main())
