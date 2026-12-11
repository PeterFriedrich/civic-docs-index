"""Build the search index from the private data repo: catalogue, manifest and page text.

    python -m src.build_index [--root data/raw/private] [--index data/processed/index.sqlite]

The index is derived and gitignored (docs/DECISIONS.md 2026-11-16); it is rebuilt
from scratch into a temporary file and renamed over the old one, so a failed build
leaves the old index in place. Schema and reasons: docs/SPEC_search.md.

Every input row is accounted for. The build fails (exit 1, nothing replaced) on a
malformed catalogue line, a manifest row whose text is missing, a text file with no
manifest row, or text without page markers. Exact duplicate catalogue lines (the
crawl lists most links twice) are counted and reported, not silently merged.

Prints one JSON object: what was read and what was written.
"""
import argparse
import csv
import datetime
import json
import os
import re
import sqlite3
import sys
import tempfile
from pathlib import Path

from src.ingest_pdf import extractor_problem, id_problem

REPO = Path(__file__).resolve().parent.parent
ROOT = REPO / "data" / "raw" / "private"
INDEX = REPO / "data" / "processed" / "index.sqlite"
CATALOGUE = Path("catalogue")
# One file per crawl (titles_2017-2025.jsonl, titles_2026.jsonl, ...), read in name order.
CATALOGUE_GLOB = "titles_*.jsonl"

# remove_diacritics 2 needs SQLite 3.27; this box has 3.26.
TOKENIZE = "porter unicode61 remove_diacritics 1"
# Bump when the tables change, so src/search.py rebuilds an index built by older code.
SCHEMA = "2"  # 2: documents.source_url (2026-12-01)
# manifest text_source -> documents.status. "ocr" stays distinct so callers know the
# numbers came from OCR, unconfirmed until ocr_confirmed has a date.
SOURCES = {"pdf": "text", "ocr": "ocr", "none": "scan"}

# Prefixes seen at least 10 times in the 2017-2025 titles; longer first so EXTCO wins over EXT.
# CR numbers have 4 digits, the rest 5 (7,322 and ~8,000 titles). Longer runs are a number
# fused with a year ("CR_44442017..."), so a fixed length takes the number; a 4-digit run
# after a 5-digit prefix is a year ("OCA 2018"), not a report.
PREFIXES = ["UFCSD", "EXTCO", "EFRS", "FCS", "UPE", "OCC", "IIS", "OCM", "OCA", "EXT", "ELS", "CS", "CO", "CE", "ES"]
REPORT = re.compile(r"(?<![A-Za-z0-9])(?:(CR)[_ ]?(\d{4})|(" + "|".join(PREFIXES) + r")[_ ]?(\d{5}))")
PAGE = re.compile(r"^=== page (\d+) ===$", re.M)


class BuildError(Exception):
    pass


def norm_report(s: str) -> str:
    """CR_6605, cr6605 and CR6605 are one report."""
    return s.upper().replace("_", "").replace(" ", "")


def report_numbers(title: str) -> set[str]:
    return {a + b + c + d for a, b, c, d in REPORT.findall(title or "")}


def split_pages(text: str) -> list[tuple[int, str]]:
    marks = list(PAGE.finditer(text))
    return [(int(m.group(1)), text[m.end(): marks[i + 1].start() if i + 1 < len(marks) else len(text)].strip())
            for i, m in enumerate(marks)]


def catalogue_files(root: Path) -> list[Path]:
    return sorted((root / CATALOGUE).glob(CATALOGUE_GLOB))


def input_paths(root: Path) -> list[Path]:
    """Every file the index is built from; search compares their mtimes with the index."""
    # The folder too, so a new crawl file triggers a rebuild.
    paths = [root / "manifest.csv", root / CATALOGUE, *catalogue_files(root)]
    if (root / "text").is_dir():
        paths += [root / "text", *sorted((root / "text").glob("*.txt"))]
    return paths


def read_inputs(root: Path) -> tuple[list[dict], dict[str, dict], dict[str, str], dict]:
    errors, counts = [], {}
    cat_lines, seen = [], set()
    dupes = no_links = 0
    files = catalogue_files(root)
    if not files:
        raise BuildError(f"no {CATALOGUE}/{CATALOGUE_GLOB} under {root}")
    n_lines = 0
    for path in files:
        lines = path.read_text(encoding="utf-8").splitlines()
        n_lines += len(lines)
        for n, line in enumerate(lines, 1):
            try:
                d = json.loads(line)
                key = (d["meeting_id"], d["date"], d["meeting"], d["document_id"], d["title"])
            except (json.JSONDecodeError, KeyError, TypeError) as e:
                errors.append(f"catalogue line {n} ({path.name}): {e.__class__.__name__}: {e}")
                continue
            if d["document_id"] is None:
                no_links += 1
            elif key in seen:
                dupes += 1
            else:
                seen.add(key)
                cat_lines.append(d)
    counts["catalogue_files"] = len(files)
    counts["catalogue_lines"] = n_lines
    counts["catalogue_links"] = len(cat_lines) + dupes
    counts["catalogue_duplicate_lines"] = dupes
    counts["catalogue_meetings_without_links"] = no_links

    manifest = {}
    with (root / "manifest.csv").open(newline="", encoding="utf-8") as f:
        rows = csv.DictReader(f)
        for col in ("text_source", "source", "source_url", "extractor"):
            if col not in (rows.fieldnames or []):
                raise BuildError(f"manifest.csv has the header from before {col}: "
                                 "run python -m src.ingest_pdf --recheck to upgrade it")
        for n, r in enumerate(rows, 2):
            if r["document_id"] in manifest:
                errors.append(f"manifest.csv line {n}: duplicate document_id {r['document_id']}")
            elif r["scanned"] not in ("0", "1") or r["word_per_line"] not in ("0", "1") or not r["pages"].isdigit():
                errors.append(f"manifest.csv line {n}: bad scanned/word_per_line/pages for {r['document_id']}")
            elif r.get("text_source") not in SOURCES or (r["text_source"] == "pdf") != (r["scanned"] == "0") \
                    or (r["ocr_confirmed"] and r["text_source"] != "ocr"):
                errors.append(f"manifest.csv line {n}: bad text_source/ocr_confirmed for {r['document_id']}")
            elif problem := id_problem(r["document_id"], r["source"] or "", r["source_url"] or ""):
                errors.append(f"manifest.csv line {n}: {problem}")
            elif problem := extractor_problem(r):
                errors.append(f"manifest.csv line {n}: {problem}")
            else:
                manifest[r["document_id"]] = r
    texts = {p.stem: p.read_text(encoding="utf-8") for p in (root / "text").glob("*.txt")} if (root / "text").is_dir() else {}
    for doc_id, r in manifest.items():
        if r["text_source"] != "none" and doc_id not in texts:
            errors.append(f"{doc_id}: manifest text_source={r['text_source']} but no text/{doc_id}.txt")
    for doc_id in sorted(set(texts) - set(manifest)):
        errors.append(f"{doc_id}: text/{doc_id}.txt has no manifest row")
    for doc_id, t in texts.items():
        first = PAGE.search(t)
        if not first:
            errors.append(f"{doc_id}: text/{doc_id}.txt has no '=== page N ===' markers")
        elif t[:first.start()].strip():
            errors.append(f"{doc_id}: text/{doc_id}.txt has text before its first page marker")
    counts["manifest_rows"] = len(manifest)
    counts["text_files"] = len(texts)
    if errors:
        raise BuildError("; ".join(errors))
    return cat_lines, manifest, texts, counts


def newest_input(root: Path) -> float:
    return max((p.stat().st_mtime for p in input_paths(root) if p.exists()), default=0.0)


def build(root: Path = ROOT, index: Path = INDEX) -> dict:
    # Taken before reading, so a file changed during the build is newer than the stamp.
    newest = newest_input(root)
    cat_lines, manifest, texts, counts = read_inputs(root)

    titles: dict[str, str] = {}
    appearances: dict[tuple[str, str], tuple[str, str]] = {}
    variants = set()
    for d in cat_lines:
        if titles.setdefault(d["document_id"], d["title"] or "") != (d["title"] or ""):
            variants.add(d["document_id"])
        appearances.setdefault((d["document_id"], d["meeting_id"]), (d["date"], d["meeting"]))
    in_catalogue = set(titles)
    # One id can carry two titles (seen once: a "(1).pdf" re-upload); the first is indexed.
    counts["catalogue_ids_with_variant_titles"] = len(variants)
    for doc_id, r in manifest.items():
        titles.setdefault(doc_id, r["title"])

    index.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=index.parent, prefix=".index-", suffix=".sqlite")
    os.close(fd)
    try:
        db = sqlite3.connect(tmp)
        db.executescript(f"""
            CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
            CREATE TABLE documents(document_id TEXT PRIMARY KEY, title TEXT, status TEXT NOT NULL,
                                   pages INTEGER, word_per_line INTEGER, in_catalogue INTEGER NOT NULL,
                                   ocr_confirmed TEXT, source_url TEXT);
            CREATE TABLE appearances(document_id TEXT, meeting_id TEXT, date TEXT, meeting TEXT,
                                     PRIMARY KEY(document_id, meeting_id));
            CREATE TABLE report_numbers(report TEXT, document_id TEXT, PRIMARY KEY(report, document_id));
            CREATE VIRTUAL TABLE pages_fts USING fts5(text, document_id UNINDEXED, page UNINDEXED, tokenize='{TOKENIZE}');
            CREATE VIRTUAL TABLE titles_fts USING fts5(title, document_id UNINDEXED, tokenize='{TOKENIZE}');
        """)
        for doc_id, title in titles.items():
            r = manifest.get(doc_id)
            status = "not_acquired" if r is None else SOURCES[r["text_source"]]
            db.execute("INSERT INTO documents VALUES (?,?,?,?,?,?,?,?)",
                       (doc_id, title, status, int(r["pages"]) if r else None,
                        int(r["word_per_line"]) if r else None, int(doc_id in in_catalogue),
                        (r["ocr_confirmed"] or None) if r else None, (r["source_url"] or None) if r else None))
            db.execute("INSERT INTO titles_fts VALUES (?,?)", (title, doc_id))
            db.executemany("INSERT OR IGNORE INTO report_numbers VALUES (?,?)",
                           [(rep, doc_id) for rep in report_numbers(title)])
        db.executemany("INSERT INTO appearances VALUES (?,?,?,?)",
                       [(doc, mid, date, mtg) for (doc, mid), (date, mtg) in appearances.items()])
        page_rows = 0
        for doc_id, t in texts.items():
            pages = split_pages(t)
            db.executemany("INSERT INTO pages_fts VALUES (?,?,?)", [(text, doc_id, p) for p, text in pages])
            page_rows += len(pages)

        written = {
            "documents": db.execute("SELECT count(*) FROM documents").fetchone()[0],
            "documents_not_in_catalogue": db.execute("SELECT count(*) FROM documents WHERE in_catalogue=0").fetchone()[0],
            "appearances": db.execute("SELECT count(*) FROM appearances").fetchone()[0],
            "report_numbers": db.execute("SELECT count(*) FROM report_numbers").fetchone()[0],
            "pages": db.execute("SELECT count(*) FROM pages_fts").fetchone()[0],
            "titles": db.execute("SELECT count(*) FROM titles_fts").fetchone()[0],
        }
        expected = {"documents": len(titles), "appearances": len(appearances), "pages": page_rows, "titles": len(titles)}
        gaps = {k: (v, written[k]) for k, v in expected.items() if written[k] != v}
        if gaps:
            raise BuildError(f"read/written mismatch (expected, written): {gaps}")
        built = datetime.datetime.now().isoformat(timespec="seconds")
        db.executemany("INSERT INTO meta VALUES (?,?)",
                       [("built", built), ("root", str(root.resolve())), ("newest_input", repr(newest)), ("schema", SCHEMA),
                        ("read", json.dumps(counts)), ("written", json.dumps(written))])
        db.commit()
        db.close()
        os.replace(tmp, index)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return {"status": "built", "index": str(index), "built": built, "read": counts, "written": written}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--index", type=Path, default=INDEX)
    args = ap.parse_args(argv)
    try:
        out = build(args.root, args.index)
    except Exception as e:  # callers read stdout as JSON; a traceback there is unreadable
        print(json.dumps({"status": "failed", "error": f"{e.__class__.__name__}: {e}"}))
        return 1
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
