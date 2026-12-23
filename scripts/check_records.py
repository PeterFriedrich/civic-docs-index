"""Records guard: manifest.csv, text/, pdfs/ and docs/WANTED.md agree about each document.

    python scripts/check_records.py [--root data/raw/private] [--wanted docs/WANTED.md]

``src/ingest_pdf.py`` writes the manifest row, the text file and the PDF in one
run, but the WANTED.md status is edited by hand afterwards, so the two drift
apart silently. The main record is ``manifest.csv``; everything is checked
against it:

  1. A manifest row has ``text/<id>.txt`` exactly when its ``text_source`` is
     ``pdf`` or ``ocr``, and ``text_source=pdf`` exactly when ``scanned=0``.
  2. Every ``text/<id>.txt`` has a manifest row.
  3. A WANTED row whose status is ``fetched ...`` is in the manifest. If the
     status says ``no text (scan)`` the manifest says ``text_source=none``;
     otherwise the status names ``text/<id>.txt``.
  4. A WANTED row still ``wanted`` or ``later`` is NOT in the manifest (it was
     fetched and the status never updated).
  5. A text file's ``word_per_line`` flag matches its text, re-measured with
     ``src.ingest_pdf.word_per_line``. A hand-replaced or re-extracted file with a
     stale flag fails, so the one-word-per-line TODO closes only on the data.
  6. Each PDF in ``pdfs/`` (gitignored) matches its manifest row's sha256. The
     laptop is the one long-term home for PDFs (``pdfs/`` there holds a PDF of
     a route the server doesn't ingest): every PDF must be there, except that a
     missing route ``S`` or ``U`` PDF, which the server ingested, is a warning
     with the command that adds it. Elsewhere (the server) such a PDF is kept
     only until the laptop has it, so each one held is a warning naming that step.
  7. An ``ocr_confirmed`` date belongs to an OCR row and is the newest date of
     that id's rows in ``ocr_checks.md`` (what the owner compared), so a
     confirmation always has its record. A WANTED status ``confirm requested``
     names an OCR document; until it is confirmed that is a warning (the owner
     owes the check), and once confirmed the status must say ``confirmed``.
  8. Each row's id, ``source`` and ``source_url`` belong together
     (``src.ingest_pdf.id_problem``).
  9. ``handover.csv`` lists documents another project holds on the server
     (docs/SPEC_other_sources.md). Once one is ingested, its sha256 and
     source_url match the handover row, unless ``mismatch_accepted`` holds the
     date the owner accepted a different file; until it is ingested, and until
     its holder is ``told``, that is a warning.
 10. A row's ``extractor`` fits its ``text_source`` and ``extractor_commit`` is a
     commit (``src.ingest_pdf.extractor_problem``); both empty is a row from
     before 2026-12-11. A manifest without the two columns yet is a warning.

 11. A PDF named in the private repo's ``.gitignore`` as ``!pdfs/<id>.pdf`` is an
     important document, committed there so it has a copy off the laptop. It has
     a manifest row, and once it is on ``origin/main`` every clone holds it; until
     then that is a warning with the laptop's command. A PDF on ``origin/main``
     that isn't named fails. These say nothing about which machine this is, so
     rule 6 leaves them out when it decides, and asks nobody to delete them.

 12. ``manifest.csv`` has one row per ``document_id``. The other rules check the
     first row only, so a second one fails here (as in ``src/build_index.py``).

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
import shlex
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.ingest_pdf import ANY_ID, OCR_CHECKS, extractor_problem, id_problem, ocr_check_dates, word_per_line  # noqa: E402

# id -> (rule, why). Each is a TODO.md item; remove the entry when it is fixed.
KNOWN: dict[str, tuple[str, str]] = {}

ROW = re.compile(rf"^\| ({ANY_ID}) \|.*\| ([^|]*) \|$")
# Routes the server ingests; the PDF then moves to the laptop. S: fetched by the server (web documents
# only). U: downloaded in the owner's browser, put in the server's inbox, ingested there.
SERVER_ROUTES = {"S", "U"}
ESCRIBE_FILE = "https://pub-edmonton.escribemeetings.com/filestream.ashx?DocumentId={}"
HANDOVER = "handover.csv"
KEPT = re.compile(rf"^!/?pdfs/({ANY_ID})\.pdf$", re.M)
HANDOVER_FIELDS = ["document_id", "title", "source_url", "server_path", "holder", "sha256", "bytes",
                   "mismatch_accepted", "told"]


def wanted_rows(md: str) -> dict[str, str]:
    """id -> status cell, for every table row in WANTED.md (the status is the last cell)."""
    rows = {}
    for line in md.splitlines():
        m = ROW.match(line.strip())
        if m:
            rows[m.group(1)] = m.group(2).strip()
    return rows


def kept_pdfs(root: Path) -> tuple[set[str], set[str]]:
    """Ids whose PDF .gitignore says to commit, and ids whose PDF is on origin/main (pushed, not only committed)."""
    ignore = root / ".gitignore"
    named = set(KEPT.findall(ignore.read_text(encoding="utf-8"))) if ignore.exists() else set()
    if not (root / ".git").exists():  # a plain folder: git would answer for the public repo around it
        return named, set()
    out = subprocess.run(["git", "-C", str(root), "ls-tree", "-r", "--name-only", "origin/main", "pdfs/"],
                         capture_output=True, text=True, check=True).stdout
    return named, {Path(line).stem for line in out.splitlines()}


def check(root: Path, wanted_md: str) -> tuple[list[str], list[str]]:
    errors, warnings = [], []
    with (root / "manifest.csv").open(newline="", encoding="utf-8") as f:
        rows = csv.DictReader(f)
        for col in ("text_source", "source", "source_url"):
            if col not in (rows.fieldnames or []):
                return [f"manifest.csv has the header from before {col}: run python -m src.ingest_pdf --recheck"], []
        manifest = {}
        for r in rows:
            if r["document_id"] in manifest:
                errors.append(f"manifest.csv line {rows.line_num}: duplicate document_id {r['document_id']}")
            else:
                manifest[r["document_id"]] = r
        if "extractor" not in rows.fieldnames:
            warnings.append("manifest.csv has no extractor columns yet: the next ingest adds them, blank for these rows")
    texts = {p.stem for p in (root / "text").glob("*.txt")} if (root / "text").is_dir() else set()
    seen_known = set()

    log = root / OCR_CHECKS
    checks = ocr_check_dates(log.read_text(encoding="utf-8")) if log.exists() else {}
    for doc_id, r in manifest.items():
        if problem := id_problem(doc_id, r["source"] or "", r["source_url"] or ""):
            errors.append(f"{doc_id}: {problem}")
        if problem := extractor_problem(r):
            errors.append(f"{doc_id}: {problem}")
        has_text, source = doc_id in texts, r["text_source"]
        if source not in ("pdf", "ocr", "none"):
            errors.append(f"{doc_id}: manifest text_source={source!r}")
            continue
        if (source == "pdf") != (r["scanned"] == "0"):
            errors.append(f"{doc_id}: manifest text_source={source} but scanned={r['scanned']}")
        if source != "none" and not has_text:
            errors.append(f"{doc_id}: manifest text_source={source} but no text/{doc_id}.txt")
        if source == "none" and has_text:
            errors.append(f"{doc_id}: manifest text_source=none but text/{doc_id}.txt exists")
        if r["ocr_confirmed"]:
            if source != "ocr":
                errors.append(f"{doc_id}: ocr_confirmed={r['ocr_confirmed']} on a text_source={source} row")
            elif r["ocr_confirmed"] != max(checks.get(doc_id, [""])):
                errors.append(f"{doc_id}: ocr_confirmed={r['ocr_confirmed']} is not the newest {OCR_CHECKS} "
                              f"row for it ({max(checks.get(doc_id, ['none']))})")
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
                if manifest[doc_id]["text_source"] != "none":
                    if KNOWN.get(doc_id, ("",))[0] == "scan":
                        seen_known.add(doc_id)
                    else:
                        errors.append(f"{doc_id}: WANTED.md says scan, manifest says "
                                      f"text_source={manifest[doc_id]['text_source']}")
            elif f"text/{doc_id}.txt" not in status:
                errors.append(f"{doc_id}: WANTED.md fetched status doesn't name text/{doc_id}.txt")
            if "told" not in status.replace("not yet told", ""):
                warnings.append(f"{doc_id}: fetched but the requester isn't told yet")
            if "confirm requested" in status:
                r = manifest[doc_id]
                if r["text_source"] != "ocr":
                    errors.append(f"{doc_id}: WANTED.md asks for an OCR confirm, manifest says text_source={r['text_source']}")
                elif not r["ocr_confirmed"]:
                    warnings.append(f"{doc_id}: OCR confirm requested, not done yet (owner: log it in {OCR_CHECKS}, "
                                    f"then python -m src.ingest_pdf --confirm-ocr {doc_id})")
                elif f"confirmed {r['ocr_confirmed']}" not in status:
                    errors.append(f"{doc_id}: OCR confirmed {r['ocr_confirmed']} but WANTED.md doesn't say so "
                                  f"(add 'confirmed {r['ocr_confirmed']}' and tell the requester)")
        elif doc_id in manifest:
            errors.append(f"{doc_id}: in manifest.csv but WANTED.md still says {status!r}")

    for doc_id in sorted(set(KNOWN) - seen_known):
        errors.append(f"{doc_id}: KNOWN exception no longer occurs; remove it ({KNOWN[doc_id][1]})")

    handover_errors, handover_warnings = check_handover(root, manifest)
    errors += handover_errors
    warnings += handover_warnings

    pdfs = root / "pdfs"
    named, pushed = kept_pdfs(root)
    for doc_id in sorted(named - set(manifest)):
        errors.append(f"{doc_id}: .gitignore keeps pdfs/{doc_id}.pdf but it is not in manifest.csv")
    for doc_id in sorted(pushed - named):
        errors.append(f"{doc_id}: pdfs/{doc_id}.pdf is on origin/main but .gitignore doesn't name it")
    for doc_id in sorted(named & set(manifest) - pushed):
        warnings.append(f"{doc_id}: important PDF has no copy off the laptop yet (owner, on the laptop, in {root}: "
                        f"git add pdfs/{doc_id}.pdf, commit, push)")
    for doc_id in sorted(named & pushed & set(manifest)):
        if not (pdfs / f"{doc_id}.pdf").exists():
            errors.append(f"{doc_id}: pdfs/{doc_id}.pdf is on origin/main but not here: pull or restore it")
    if pdfs.is_dir():
        here = {i for i in manifest if (pdfs / f"{i}.pdf").exists()}
        laptop = any(manifest[i]["route"] not in SERVER_ROUTES for i in here - pushed)
        for doc_id, r in manifest.items():
            p = pdfs / f"{doc_id}.pdf"
            if r["source_url"]:
                add = (f"download {r['source_url']}, then python -m src.ingest_pdf FILE --id {doc_id} "
                       f"--url {shlex.quote(r['source_url'])}")
            else:  # eSCRIBE: a DocumentId takes no --url, and only a browser gets past the 403
                add = f"download {ESCRIBE_FILE.format(doc_id)} in a browser, then python -m src.ingest_pdf FILE --id {doc_id}"
            if doc_id in here:
                if hashlib.sha256(p.read_bytes()).hexdigest() != r["sha256"]:
                    errors.append(f"{doc_id}: pdfs/{doc_id}.pdf sha256 differs from manifest.csv")
                elif not laptop and doc_id not in pushed:
                    warnings.append(f"{doc_id}: PDF held on the server until the laptop has it (owner, on the "
                                    f"laptop: {add}; then delete pdfs/{doc_id}.pdf on the server)")
            elif doc_id in named & pushed:
                continue  # reported above
            elif laptop and r["route"] in SERVER_ROUTES:
                warnings.append(f"{doc_id}: ingested on the server, PDF not on the laptop yet ({add})")
            elif laptop:
                errors.append(f"{doc_id}: no pdfs/{doc_id}.pdf")
    return errors, warnings


def check_handover(root: Path, manifest: dict[str, dict]) -> tuple[list[str], list[str]]:
    path = root / HANDOVER
    if not path.exists():
        return [], []
    errors, warnings = [], []
    with path.open(newline="", encoding="utf-8") as f:
        rows = csv.DictReader(f)
        if rows.fieldnames != HANDOVER_FIELDS:
            return [f"{HANDOVER} header is {rows.fieldnames}, expected {HANDOVER_FIELDS}"], []
        rows = list(rows)
    seen = set()
    for h in rows:
        doc_id = h["document_id"]
        if doc_id in seen:
            errors.append(f"{doc_id}: listed twice in {HANDOVER}")
            continue
        seen.add(doc_id)
        if problem := id_problem(doc_id, "web", h["source_url"] or ""):
            errors.append(f"{doc_id}: {HANDOVER}: {problem}")
            continue
        r = manifest.get(doc_id)
        if r is None:
            if h["mismatch_accepted"] or h["told"]:
                errors.append(f"{doc_id}: {HANDOVER} has mismatch_accepted/told but it is not in manifest.csv")
            else:
                warnings.append(f"{doc_id}: handed over, not ingested yet (owner, on the laptop: download "
                                f"{h['source_url']}, then python -m src.ingest_pdf FILE --id {doc_id} "
                                f"--url {shlex.quote(h['source_url'])} --title {shlex.quote(h['title'])})")
            continue
        if r["source_url"] != h["source_url"]:
            errors.append(f"{doc_id}: manifest source_url {r['source_url']} is not {HANDOVER}'s {h['source_url']}")
        if r["sha256"] != h["sha256"] and not h["mismatch_accepted"]:
            errors.append(f"{doc_id}: the ingested file (sha256 {r['sha256'][:12]}) is not the server copy "
                          f"{h['server_path']} ({h['sha256'][:12]}); keep it only if the owner accepts it, and "
                          f"then write the date in mismatch_accepted")
        elif r["sha256"] == h["sha256"] and h["mismatch_accepted"]:
            errors.append(f"{doc_id}: mismatch_accepted is set but the sha256 matches; clear it")
        if not h["told"]:
            warnings.append(f"{doc_id}: ingested, but {h['holder']} isn't told yet (then server deletes "
                            f"{h['server_path']}; write the date in told)")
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
