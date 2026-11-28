"""Records guard: manifest.csv, text/, pdfs/ and docs/WANTED.md agree about each document.

    python scripts/check_records.py [--root data/raw/private] [--wanted docs/WANTED.md]

``src/ingest_pdf.py`` writes the manifest row, the text file and the PDF in one
run, but the WANTED.md status is edited by hand afterwards, so the two drift
apart silently. The main record is ``manifest.csv``; everything is checked
against it:

  1. A manifest row with ``scanned=0`` has ``text/<id>.txt``; one with
     ``scanned=1`` has none.
  2. Every ``text/<id>.txt`` has a manifest row.
  3. A WANTED row whose status is ``fetched ...`` is in the manifest. If the
     status says ``no text (scan)`` the manifest says ``scanned=1``; otherwise
     the status names ``text/<id>.txt``.
  4. A WANTED row still ``wanted`` or ``later`` is NOT in the manifest (it was
     fetched and the status never updated).
  5. A text file's ``word_per_line`` flag matches its text, re-measured with
     ``src.ingest_pdf.word_per_line``. A hand-replaced or re-extracted file with a
     stale flag fails, so the one-word-per-line TODO closes only on the data.
  6. Where ``pdfs/`` exists (the laptop only; it is gitignored), each manifest
     row's PDF is there and its sha256 matches.

``KNOWN`` lists disagreements already tracked in TODO.md. A known one that no
longer occurs fails too, so the list cannot go stale. A fetched row that is not
yet ``told`` is a warning: the requester still needs a message.

The private repo isn't in CI, so a missing ``--root`` is a skip (exit 0), not a
pass: this runs wherever the data is (the server, the laptop).
"""
import argparse
import csv
import hashlib
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.ingest_pdf import word_per_line  # noqa: E402

# id -> (rule, why). Each is a TODO.md item; remove the entry when it is fixed.
KNOWN: dict[str, tuple[str, str]] = {}

ROW = re.compile(r"^\| (\d+) \|.*\| ([^|]*) \|$")


def wanted_rows(md: str) -> dict[str, str]:
    """id -> status cell, for every table row in WANTED.md (the status is the last cell)."""
    rows = {}
    for line in md.splitlines():
        m = ROW.match(line.strip())
        if m:
            rows[m.group(1)] = m.group(2).strip()
    return rows


def check(root: Path, wanted_md: str) -> tuple[list[str], list[str]]:
    errors, warnings = [], []
    with (root / "manifest.csv").open(newline="", encoding="utf-8") as f:
        manifest = {r["document_id"]: r for r in csv.DictReader(f)}
    texts = {p.stem for p in (root / "text").glob("*.txt")} if (root / "text").is_dir() else set()
    seen_known = set()

    for doc_id, r in manifest.items():
        has_text = doc_id in texts
        if r["scanned"] == "0" and not has_text:
            errors.append(f"{doc_id}: manifest scanned=0 but no text/{doc_id}.txt")
        if r["scanned"] == "1" and has_text:
            errors.append(f"{doc_id}: manifest scanned=1 but text/{doc_id}.txt exists")
    for doc_id in sorted(texts - set(manifest)):
        errors.append(f"{doc_id}: text/{doc_id}.txt has no manifest row")
    for doc_id in sorted(texts & set(manifest)):
        measured = int(word_per_line((root / "text" / f"{doc_id}.txt").read_text(encoding="utf-8")))
        if str(measured) != manifest[doc_id]["word_per_line"]:
            errors.append(f"{doc_id}: manifest word_per_line={manifest[doc_id]['word_per_line']} "
                          f"but the text measures {measured}")

    for doc_id, status in wanted_rows(wanted_md).items():
        if status.startswith("fetched"):
            if doc_id not in manifest:
                errors.append(f"{doc_id}: WANTED.md says fetched, but it is not in manifest.csv")
                continue
            if "no text (scan)" in status:
                if manifest[doc_id]["scanned"] != "1":
                    if KNOWN.get(doc_id, ("",))[0] == "scan":
                        seen_known.add(doc_id)
                    else:
                        errors.append(f"{doc_id}: WANTED.md says scan, manifest says scanned={manifest[doc_id]['scanned']}")
            elif f"text/{doc_id}.txt" not in status:
                errors.append(f"{doc_id}: WANTED.md fetched status doesn't name text/{doc_id}.txt")
            if "told" not in status.replace("not yet told", ""):
                warnings.append(f"{doc_id}: fetched but the requester isn't told yet")
        elif doc_id in manifest:
            errors.append(f"{doc_id}: in manifest.csv but WANTED.md still says {status!r}")

    for doc_id in sorted(set(KNOWN) - seen_known):
        errors.append(f"{doc_id}: KNOWN exception no longer occurs; remove it ({KNOWN[doc_id][1]})")

    pdfs = root / "pdfs"
    if pdfs.is_dir():
        for doc_id, r in manifest.items():
            p = pdfs / f"{doc_id}.pdf"
            if not p.exists():
                errors.append(f"{doc_id}: no pdfs/{doc_id}.pdf")
            elif hashlib.sha256(p.read_bytes()).hexdigest() != r["sha256"]:
                errors.append(f"{doc_id}: pdfs/{doc_id}.pdf sha256 differs from manifest.csv")
    return errors, warnings


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", type=Path, default=Path("data/raw/private"))
    ap.add_argument("--wanted", type=Path, default=Path("docs/WANTED.md"))
    args = ap.parse_args(argv)
    if not (args.root / "manifest.csv").exists():
        print(f"SKIP records guard: no {args.root}/manifest.csv (private repo not cloned; CI never has it)")
        return 0
    errors, warnings = check(args.root, args.wanted.read_text(encoding="utf-8"))
    for w in warnings:
        print(f"WARNING {w}")
    for e in errors:
        print(f"ERROR {e}")
    pdf_note = "" if (args.root / "pdfs").is_dir() else " (no pdfs/ here: PDF hashes not checked)"
    if errors:
        print(f"FAIL records guard: {len(errors)} error(s){pdf_note}")
        return 1
    print(f"OK records guard: manifest, text and WANTED.md agree{pdf_note}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
