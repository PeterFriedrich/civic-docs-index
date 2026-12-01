"""Search the civic documents index; one JSON object on stdout.

    python -m src.search "lower of the two rates" [--limit 10] [--titles-only]
    python -m src.search --id 130904
    python -m src.search --id edmonton-annual-report-2022   (a document from outside eSCRIBE)
    python -m src.search --report FCS00406
    (all take --root and --index; defaults resolve from this file, not the working dir)

From another session: cd /home/opc/civic-docs-index && .venv/bin/python -m src.search ...

The query is FTS5 syntax (bare words are ANDed, "quoted phrases" match in order,
OR / NOT / prefix*). A query FTS5 can't parse (e.g. "off-highway") is retried with
each word quoted, and the output says so in "query_mode".

A document with no text is reported with its status ("scan" or "not_acquired"),
never left out: title matches without a text hit go in "title_only". Totals are
given alongside the limited lists, so a cut list is visibly cut. Text read by OCR
has status "ocr", and every result carries "ocr_confirmed": null until the owner
has checked that text against the PDF, then the check's date. Check the numbers
you use from an unconfirmed OCR document against the PDF, or ask for a confirm.
"source_url" is the URL a document from outside eSCRIBE was fetched from, and
null for an eSCRIBE document (docs/SPEC_other_sources.md).

The index is rebuilt first when any input is newer than it (src/build_index.py).
Schema and reasons: docs/SPEC_search.md.
"""
import argparse
import json
import re
import sqlite3
import sys
from pathlib import Path

from src import build_index

TEXT_DIR = "text"


def ensure_index(root: Path, index: Path) -> bool:
    """Rebuild when the index is missing, built from another root or by code with another schema, or an input
    changed since. True when it rebuilt."""
    if not (root / "manifest.csv").exists():
        raise FileNotFoundError(f"no {root}/manifest.csv (private repo not cloned?)")
    if index.exists():
        try:
            meta = dict(sqlite3.connect(f"file:{index}?mode=ro", uri=True).execute("SELECT key, value FROM meta"))
        except sqlite3.Error:
            meta = {}
        if meta.get("root") == str(root.resolve()) and meta.get("schema") == build_index.SCHEMA and build_index.newest_input(root) <= float(meta.get("newest_input", "inf")):
            return False
    build_index.build(root, index)
    return True


def _meetings(db, doc_id: str) -> list[dict]:
    return [{"meeting_id": m, "date": d, "meeting": n} for m, d, n in db.execute(
        "SELECT meeting_id, date, meeting FROM appearances WHERE document_id=? ORDER BY date", (doc_id,))]


def _doc(db, doc_id: str) -> dict | None:
    keys = ["document_id", "title", "status", "pages", "word_per_line", "in_catalogue", "ocr_confirmed", "source_url"]
    row = db.execute(f"SELECT {', '.join(keys)} FROM documents WHERE document_id=?", (doc_id,)).fetchone()
    if row is None:
        return None
    return dict(zip(keys, row))


# The messages FTS5 gives for a query it can't parse; anything else is a real error.
SYNTAX = ("fts5: syntax error", "no such column", "unterminated string", "unknown special query")


def _match(db, sql: str, query: str, args: tuple) -> tuple[list, str]:
    try:
        return db.execute(sql, (query, *args)).fetchall(), "fts5"
    except sqlite3.OperationalError as e:
        if not str(e).startswith(SYNTAX):
            raise
        quoted = " ".join('"' + w.replace('"', '""') + '"' for w in re.findall(r"\w+", query))
        if not quoted:
            return [], "empty"
        return db.execute(sql, (quoted, *args)).fetchall(), "quoted"


def search(db, query: str, limit: int, titles_only: bool) -> dict:
    out = {"query": query}
    text_ids: set[str] = set()
    if not titles_only:
        rows, mode = _match(db, "SELECT document_id, page, snippet(pages_fts, 0, '[', ']', ' … ', 24), "
                                "bm25(pages_fts) FROM pages_fts WHERE pages_fts MATCH ? ORDER BY bm25(pages_fts)",
                            query, ())
        out["query_mode"] = mode
        text_ids = {r[0] for r in rows}
        out["text_hits_total"] = len(rows)
        out["hits"] = []
        for doc_id, page, snip, rank in rows[:limit]:
            d = _doc(db, doc_id)
            out["hits"].append({"document_id": doc_id, "title": d["title"], "source": "text", "page": int(page),
                                "snippet": " ".join(snip.split()), "rank": round(rank, 3), "status": d["status"],
                                "ocr_confirmed": d["ocr_confirmed"], "source_url": d["source_url"],
                                "meetings": _meetings(db, doc_id)})
    rows, mode = _match(db, "SELECT document_id FROM titles_fts WHERE titles_fts MATCH ? ORDER BY bm25(titles_fts)",
                        query, ())
    # "fts5" only when both searches ran the query as written.
    if out.get("query_mode", "fts5") == "fts5":
        out["query_mode"] = mode
    title_only = [r[0] for r in rows if r[0] not in text_ids]
    out["title_only_total"] = len(title_only)
    out["title_only"] = []
    for doc_id in title_only[:limit]:
        d = _doc(db, doc_id)
        out["title_only"].append({"document_id": doc_id, "title": d["title"], "status": d["status"],
                                  "ocr_confirmed": d["ocr_confirmed"], "source_url": d["source_url"],
                                  "meetings": _meetings(db, doc_id)})
    return out


def lookup_id(db, doc_id: str, root: Path) -> dict:
    d = _doc(db, doc_id)
    if d is None:
        return {"id": doc_id, "found": False}
    d["found"] = True
    d["meetings"] = _meetings(db, doc_id)
    d["report_numbers"] = [r for (r,) in db.execute(
        "SELECT report FROM report_numbers WHERE document_id=? ORDER BY report", (doc_id,))]
    d["text_path"] = str(root / TEXT_DIR / f"{doc_id}.txt") if d["status"] in ("text", "ocr") else None
    return d


def lookup_report(db, report: str, root: Path) -> dict:
    key = build_index.norm_report(report)
    ids = [i for (i,) in db.execute("SELECT document_id FROM report_numbers WHERE report=? ORDER BY document_id", (key,))]
    return {"report": key, "documents": [lookup_id(db, i, root) for i in ids]}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("query", nargs="?")
    ap.add_argument("--id", help="eSCRIBE DocumentId, or a web document's slug")
    ap.add_argument("--report", help="report number, e.g. FCS00406 or CR_6605")
    ap.add_argument("--limit", type=int, default=10)
    ap.add_argument("--titles-only", action="store_true")
    ap.add_argument("--root", type=Path, default=build_index.ROOT)
    ap.add_argument("--index", type=Path, default=build_index.INDEX)
    args = ap.parse_args(argv)
    if sum(x is not None for x in (args.query, args.id, args.report)) != 1:
        ap.error("give exactly one of QUERY, --id, --report")
    if args.limit < 1:
        ap.error("--limit must be at least 1")
    try:
        rebuilt = ensure_index(args.root, args.index)
    except Exception as e:  # callers read stdout as JSON; a traceback there is unreadable
        print(json.dumps({"error": f"index build failed: {e.__class__.__name__}: {e}"}))
        return 1
    db = sqlite3.connect(f"file:{args.index}?mode=ro", uri=True)
    try:
        if args.id is not None:
            out = lookup_id(db, args.id, args.root)
        elif args.report is not None:
            out = lookup_report(db, args.report, args.root)
        else:
            out = search(db, args.query, args.limit, args.titles_only)
    except sqlite3.Error as e:
        print(json.dumps({"error": f"search failed: {e.__class__.__name__}: {e}"}))
        return 1
    out["index_built"] = db.execute("SELECT value FROM meta WHERE key='built'").fetchone()[0]
    out["index_rebuilt_now"] = rebuilt
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
