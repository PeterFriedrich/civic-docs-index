"""Tests for scripts/check_records.py: manifest, text, PDFs and WANTED.md can't drift apart silently."""

import hashlib
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import check_records as cr  # noqa: E402

FIELDS = "document_id,title,sha256,bytes,pages,text_bytes,scanned,word_per_line,route,obtained,ingested,text_source,ocr_confirmed,source,source_url,extractor,extractor_commit\n"
PDF = b"%PDF-1.4 fixture"
SHA = hashlib.sha256(PDF).hexdigest()
REAL_KNOWN = dict(cr.KNOWN)


def _wanted(*rows: tuple[str, str]) -> str:
    head = "| Id | Title | Requester | Why | Asked | Status |\n|---|---|---|---|---|---|\n"
    return head + "".join(f"| {i} | T | `r` | why | 2026-11-27 | {s} |\n" for i, s in rows)


GOOD = _wanted(("1", "fetched 2026-11-27, `text/1.txt`; told 2026-11-28"),
               ("2", "fetched 2026-11-27, no text (scan); told 2026-11-28"),
               ("3", "later"))


def _row(i, scanned, source=None, confirmed=""):
    source = source or ("pdf" if scanned == "0" else "none")
    return f"{i},T,{SHA},1,1,1,{scanned},0,C,d,d,{source},{confirmed},escribe,\n"


def _root(tmp_path, rows=(("1", "0"), ("2", "1")), texts=("1",), pdfs=None):
    root = tmp_path / "private"
    (root / "text").mkdir(parents=True)
    (root / "manifest.csv").write_text(FIELDS + "".join(_row(*r) for r in rows))
    for t in texts:
        (root / "text" / f"{t}.txt").write_text("=== page 1 ===\nx\n")
    if pdfs is not None:
        (root / "pdfs").mkdir()
        for i, data in pdfs.items():
            (root / "pdfs" / f"{i}.pdf").write_bytes(data)
    return root


@pytest.fixture(autouse=True)
def no_known(monkeypatch):
    monkeypatch.setattr(cr, "KNOWN", {})


def test_consistent_records_pass(tmp_path):
    assert cr.check(_root(tmp_path), GOOD) == ([], [])


def test_duplicate_manifest_id_fails(tmp_path):
    errors, _ = cr.check(_root(tmp_path, rows=(("1", "0"), ("2", "1"), ("1", "0"))), GOOD)
    assert errors == ["manifest.csv line 4: duplicate document_id 1"]


def test_unscanned_row_without_text_fails(tmp_path):
    errors, _ = cr.check(_root(tmp_path, texts=()), GOOD)
    assert errors == ["1: manifest text_source=pdf but no text/1.txt"]


def test_scanned_row_with_text_fails(tmp_path):
    errors, _ = cr.check(_root(tmp_path, texts=("1", "2")), GOOD)
    assert errors == ["2: manifest text_source=none but text/2.txt exists"]


def test_text_without_manifest_row_fails(tmp_path):
    errors, _ = cr.check(_root(tmp_path, texts=("1", "9")), GOOD)
    assert errors == ["9: text/9.txt has no manifest row"]


def test_fetched_but_not_in_manifest_fails(tmp_path):
    md = GOOD + "| 4 | T | `r` | why | d | fetched 2026-11-27, `text/4.txt`; told 2026-11-28 |\n"
    errors, _ = cr.check(_root(tmp_path), md)
    assert errors == ["4: WANTED.md says fetched, but it is not in manifest.csv"]


def test_ingested_but_still_later_fails(tmp_path):
    errors, _ = cr.check(_root(tmp_path, rows=(("1", "0"), ("2", "1"), ("3", "0")), texts=("1", "3")), GOOD)
    assert errors == ["3: in manifest.csv but WANTED.md still says 'later'"]


def test_scan_status_against_unscanned_manifest_fails(tmp_path):
    errors, _ = cr.check(_root(tmp_path, rows=(("1", "0"), ("2", "0")), texts=("1", "2")), GOOD)
    assert errors == ["2: WANTED.md says scan, manifest says text_source=pdf"]


def test_fetched_status_must_name_its_text(tmp_path):
    md = GOOD.replace("`text/1.txt`", "`text/11.txt`")
    errors, _ = cr.check(_root(tmp_path), md)
    assert errors == ["1: WANTED.md fetched status doesn't name text/1.txt"]


def test_not_yet_told_warns_only(tmp_path):
    md = GOOD.replace("`text/1.txt`; told 2026-11-28", "`text/1.txt`; not yet told")
    assert cr.check(_root(tmp_path), md) == ([], ["1: fetched but the requester isn't told yet"])


def test_known_exception_suppresses_its_disagreement(tmp_path, monkeypatch):
    monkeypatch.setattr(cr, "KNOWN", {"2": ("scan", "why")})
    assert cr.check(_root(tmp_path, rows=(("1", "0"), ("2", "0")), texts=("1", "2")), GOOD) == ([], [])


def test_stale_known_exception_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(cr, "KNOWN", {"2": ("scan", "why")})
    errors, _ = cr.check(_root(tmp_path), GOOD)
    assert errors == ["2: KNOWN exception no longer occurs; remove it (why)"]


WORD_PER_LINE_TEXT = "=== page 1 ===\n" + "".join(f"word{i}\n \n" for i in range(20))


def test_stale_word_per_line_flag_fails(tmp_path):
    root = _root(tmp_path)
    (root / "text" / "1.txt").write_text(WORD_PER_LINE_TEXT)
    errors, _ = cr.check(root, GOOD)
    assert errors == ["1: manifest word_per_line=0 but the text measures 1"]


def test_re_extracted_text_with_flag_still_set_fails(tmp_path):
    root = _root(tmp_path)
    m = root / "manifest.csv"
    m.write_text(m.read_text().replace(",0,0,C", ",0,1,C", 1))
    errors, _ = cr.check(root, GOOD)
    assert errors == ["1: manifest word_per_line=1 but the text measures 0"]


def test_matching_pdfs_pass(tmp_path):
    assert cr.check(_root(tmp_path, pdfs={"1": PDF, "2": PDF}), GOOD) == ([], [])


def test_missing_pdf_fails(tmp_path):
    errors, _ = cr.check(_root(tmp_path, pdfs={"1": PDF}), GOOD)
    assert errors == ["2: no pdfs/2.pdf"]


def test_pdf_hash_mismatch_fails(tmp_path):
    errors, _ = cr.check(_root(tmp_path, pdfs={"1": PDF, "2": PDF + b"x"}), GOOD)
    assert errors == ["2: pdfs/2.pdf sha256 differs from manifest.csv"]


def test_missing_private_repo_skips(tmp_path, capsys):
    assert cr.main(["--root", str(tmp_path / "absent"), "--wanted", str(tmp_path / "x.md")]) == 0
    assert "SKIP" in capsys.readouterr().out


def test_real_records_agree(monkeypatch):
    root = Path(__file__).resolve().parent.parent / "data" / "raw" / "private"
    if not (root / "manifest.csv").exists():
        pytest.skip("private repo not cloned")
    wanted = (root.parent.parent.parent / "docs" / "WANTED.md").read_text(encoding="utf-8")
    monkeypatch.setattr(cr, "KNOWN", REAL_KNOWN)
    errors, _ = cr.check(root, wanted)
    assert errors == []


OCR_WANTED = "| 1 | t | r | w | d | fetched 2026-11-24; text/1.txt; told 2026-11-25 |\n" \
             "| 2 | t | r | w | d | fetched 2026-11-27, OCR text: text/2.txt; told 2026-11-28{extra} |\n"


def _ocr_root(tmp_path, confirmed="", log=None):
    root = _root(tmp_path, rows=(("1", "0"), ("2", "1", "ocr", confirmed)), texts=("1", "2"))
    if log is not None:
        (root / "ocr_checks.md").write_text(log)
    return root


def test_ocr_row_with_its_text_passes(tmp_path):
    assert cr.check(_ocr_root(tmp_path), OCR_WANTED.format(extra="")) == ([], [])


def test_ocr_row_without_text_fails(tmp_path):
    root = _ocr_root(tmp_path)
    (root / "text" / "2.txt").unlink()
    assert cr.check(root, OCR_WANTED.format(extra=""))[0] == ["2: manifest text_source=ocr but no text/2.txt"]


def test_text_source_disagreeing_with_scanned_fails(tmp_path):
    root = _root(tmp_path, rows=(("1", "0", "ocr"), ("2", "1")))
    assert cr.check(root, GOOD)[0] == ["1: manifest text_source=ocr but scanned=0"]


def test_confirmation_without_its_log_row_fails(tmp_path):
    root = _ocr_root(tmp_path, confirmed="2026-11-28")
    assert cr.check(root, OCR_WANTED.format(extra=""))[0] == [
        "2: ocr_confirmed=2026-11-28 is not the newest ocr_checks.md row for it (none)"]


def test_confirmation_with_its_log_row_passes(tmp_path):
    root = _ocr_root(tmp_path, confirmed="2026-11-28", log="| 2 | 2026-11-20 | p1 | - | r |\n| 2 | 2026-11-28 | p2 | - | r |\n")
    assert cr.check(root, OCR_WANTED.format(extra="")) == ([], [])


def test_confirmation_on_a_text_layer_row_fails(tmp_path):
    root = _root(tmp_path, rows=(("1", "0", "pdf", "2026-11-28"), ("2", "1")))
    assert cr.check(root, GOOD)[0] == ["1: ocr_confirmed=2026-11-28 on a text_source=pdf row"]


def test_requested_confirm_is_a_warning_until_done(tmp_path):
    errors, warnings = cr.check(_ocr_root(tmp_path), OCR_WANTED.format(extra="; confirm requested 2026-11-29"))
    assert errors == [] and len(warnings) == 1 and "--confirm-ocr 2" in warnings[0]


def test_done_confirm_must_be_written_into_wanted(tmp_path):
    log = "| 2 | 2026-11-30 | p1 | - | r |\n"
    root = _ocr_root(tmp_path, confirmed="2026-11-30", log=log)
    errors, _ = cr.check(root, OCR_WANTED.format(extra="; confirm requested 2026-11-29"))
    assert errors == ["2: OCR confirmed 2026-11-30 but WANTED.md doesn't say so "
                      "(add 'confirmed 2026-11-30' and tell the requester)"]
    assert cr.check(root, OCR_WANTED.format(extra="; confirm requested 2026-11-29, confirmed 2026-11-30")) == ([], [])


def test_confirm_requested_for_a_text_layer_document_fails(tmp_path):
    wanted = "| 1 | t | r | w | d | fetched 2026-11-24; text/1.txt; told 2026-11-25; confirm requested 2026-11-29 |\n"
    errors, _ = cr.check(_root(tmp_path), wanted)
    assert errors == ["1: WANTED.md asks for an OCR confirm, manifest says text_source=pdf"]


H_URL = "https://www.calgary.ca/content/dam/www/cfod/finance/documents/Finance-2023-Annual-Report.pdf"
H_ID = "calgary-annual-report-2023"


def _handover(tmp_path, ingested_sha=SHA, server_sha=SHA, accepted="", told="", url=H_URL, ingested=True):
    root = _root(tmp_path)
    if ingested:
        with (root / "manifest.csv").open("a") as f:
            f.write(f"{H_ID},T,{ingested_sha},1,1,1,0,0,W,d,d,pdf,,web,{url}\n")
        (root / "text" / f"{H_ID}.txt").write_text("=== page 1 ===\nx\n")
    (root / cr.HANDOVER).write_text(",".join(cr.HANDOVER_FIELDS) + "\n"
                                    f"{H_ID},Calgary 2023,{H_URL},/home/opc/research/x.pdf,alberta-regional-viz,"
                                    f"{server_sha},1,{accepted},{told}\n")
    return cr.check(root, GOOD)


def test_handed_over_document_matching_the_server_copy_passes_and_waits_on_told(tmp_path):
    errors, warnings = _handover(tmp_path)
    assert errors == [] and warnings == [f"{H_ID}: ingested, but alberta-regional-viz isn't told yet "
                                         "(then server deletes /home/opc/research/x.pdf; write the date in told)"]
    assert _handover(tmp_path / "b", told="2026-12-02") == ([], [])


def test_handed_over_document_not_ingested_warns_with_the_laptop_command(tmp_path):
    errors, [w] = _handover(tmp_path, ingested=False)
    assert errors == [] and f"--id {H_ID} --url {H_URL} --title 'Calgary 2023'" in w
    errors, _ = _handover(tmp_path / "b", ingested=False, told="2026-12-02")
    assert errors == [f"{H_ID}: {cr.HANDOVER} has mismatch_accepted/told but it is not in manifest.csv"]


def test_ingested_file_that_differs_from_the_server_copy_fails_until_accepted(tmp_path):
    errors, _ = _handover(tmp_path, server_sha="0" * 64)
    assert len(errors) == 1 and "is not the server copy" in errors[0]
    assert _handover(tmp_path / "b", server_sha="0" * 64, accepted="2026-12-02", told="2026-12-02") == ([], [])
    errors, _ = _handover(tmp_path / "c", accepted="2026-12-02", told="2026-12-02")
    assert errors == [f"{H_ID}: mismatch_accepted is set but the sha256 matches; clear it"]


def test_ingested_url_that_differs_from_the_handover_fails(tmp_path):
    errors, _ = _handover(tmp_path, url=H_URL.replace("2023", "2024"), told="2026-12-02")
    assert len(errors) == 1 and "manifest source_url" in errors[0]


def test_web_row_with_an_escribe_id_fails(tmp_path):
    root = _root(tmp_path)
    with (root / "manifest.csv").open("a") as f:
        f.write(f"7,T,{SHA},1,1,1,1,0,W,d,d,none,,web,{H_URL}\n")
    errors, _ = cr.check(root, GOOD)
    assert errors == ["7: a web document's id is a slug like edmonton-annual-report-2022, got '7'"]


def test_wanted_rows_with_slug_ids_are_read():
    assert cr.wanted_rows(_wanted((H_ID, "later"))) == {H_ID: "later"}


def test_laptop_command_survives_an_apostrophe_in_the_title(tmp_path):
    root, title = _root(tmp_path), "City of Edmonton's 2009 Report"
    url = "https://web.archive.org/web/20120508233632id_/http://www.edmonton.ca/x(1).pdf"
    (root / cr.HANDOVER).write_text(",".join(cr.HANDOVER_FIELDS) + "\n"
                                    f'{H_ID},"{title}",{url},/p.pdf,h,{SHA},1,,\n')
    _, [w] = cr.check(root, GOOD)
    argv = shlex.split(w[w.index("python -m"):].rstrip(")"))
    assert argv[argv.index("--title") + 1] == title and argv[argv.index("--url") + 1] == url


def test_header_without_source_url_asks_for_recheck(tmp_path):
    root = _root(tmp_path)
    m = root / "manifest.csv"
    m.write_text(m.read_text().replace(",source_url,", ",", 1))
    assert cr.check(root, GOOD) == (["manifest.csv has the header from before source_url: run python -m src.ingest_pdf --recheck"], [])


def _server_route(root, doc_id, route="S"):
    m = root / "manifest.csv"
    m.write_text("".join(l.replace(",C,", f",{route},") if l.startswith(f"{doc_id},") else l
                         for l in m.read_text().splitlines(keepends=True)))
    return root


def test_server_holding_a_route_s_pdf_warns_until_the_laptop_has_it(tmp_path):
    root = _server_route(_root(tmp_path, pdfs={"2": PDF}), "2")
    errors, warnings = cr.check(root, GOOD)
    assert errors == []
    assert len(warnings) == 1 and warnings[0].startswith("2: PDF held on the server until the laptop has it")


def test_laptop_missing_a_route_s_pdf_warns_with_the_command(tmp_path):
    root = _server_route(_root(tmp_path, pdfs={"1": PDF}), "2")
    errors, warnings = cr.check(root, GOOD)
    assert errors == []
    assert len(warnings) == 1 and "PDF not on the laptop yet" in warnings[0] and "--id 2" in warnings[0]


def test_server_holding_a_route_u_pdf_warns_and_other_pdfs_are_not_owed(tmp_path):
    root = _server_route(_root(tmp_path, pdfs={"2": PDF}), "2", "U")
    errors, warnings = cr.check(root, GOOD)
    assert errors == []
    assert len(warnings) == 1 and warnings[0].startswith("2: PDF held on the server until the laptop has it")


def test_laptop_missing_a_route_u_pdf_warns_with_the_escribe_link(tmp_path):
    root = _server_route(_root(tmp_path, pdfs={"1": PDF}), "2", "U")
    errors, warnings = cr.check(root, GOOD)
    assert errors == []
    assert len(warnings) == 1 and "PDF not on the laptop yet" in warnings[0]
    assert "filestream.ashx?DocumentId=2 " in warnings[0]
    argv = shlex.split(warnings[0][warnings[0].index("python -m"):].rstrip(")"))
    assert argv[argv.index("--id") + 1] == "2" and "--url" not in argv  # a DocumentId refuses --url


def test_laptop_missing_a_laptop_route_pdf_fails(tmp_path):
    root = _root(tmp_path, rows=(("1", "0"), ("2", "1"), ("4", "1")), pdfs={"1": PDF})
    root = _server_route(root, "2")
    errors, _ = cr.check(root, GOOD)
    assert errors == ["4: no pdfs/4.pdf"]


def test_route_s_pdf_hash_mismatch_fails(tmp_path):
    root = _server_route(_root(tmp_path, pdfs={"2": PDF + b"x"}), "2")
    errors, _ = cr.check(root, GOOD)
    assert errors == ["2: pdfs/2.pdf sha256 differs from manifest.csv"]


def test_extractor_that_does_not_fit_text_source_fails(tmp_path):
    root = _root(tmp_path)
    m = root / "manifest.csv"
    m.write_text(m.read_text().replace("pdf,,escribe,\n", "pdf,,escribe,,ocr_pdf," + "a" * 40 + "\n", 1))
    assert cr.check(root, GOOD)[0] == ["1: extractor='ocr_pdf' doesn't fit text_source=pdf"]


def test_manifest_without_extractor_columns_is_a_warning_not_an_error(tmp_path):
    root = _root(tmp_path)
    m = root / "manifest.csv"
    m.write_text(m.read_text().replace(",extractor,extractor_commit\n", "\n", 1))
    errors, warnings = cr.check(root, GOOD)
    assert errors == [] and any("no extractor columns yet" in w for w in warnings)


def _private_git(root, named=(), pushed=()):
    """Make root a git repo whose origin/main holds the pushed PDFs and whose .gitignore names the kept ones."""
    def git(*args):
        subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)
    (root / ".gitignore").write_text("pdfs/*\n" + "".join(f"!pdfs/{i}.pdf\n" for i in named))
    git("init", "-q")
    git("add", ".gitignore", "manifest.csv", *(["-f", *(f"pdfs/{i}.pdf" for i in pushed)] if pushed else []))
    git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "--no-verify", "-m", "x")
    git("update-ref", "refs/remotes/origin/main", "HEAD")
    return root


def test_kept_pdf_pulled_to_the_server_does_not_make_it_the_laptop(tmp_path):
    # 1 is a route C PDF pulled from git; 4 is a route C PDF that only the laptop owes.
    root = _root(tmp_path, rows=(("1", "0"), ("2", "1"), ("4", "1")), pdfs={"1": PDF})
    assert cr.check(_private_git(root, named=("1",), pushed=("1",)), GOOD) == ([], [])


def test_kept_route_s_pdf_is_not_asked_to_be_deleted(tmp_path):
    root = _server_route(_root(tmp_path, pdfs={"2": PDF}), "2")
    assert cr.check(_private_git(root, named=("2",), pushed=("2",)), GOOD) == ([], [])


def test_kept_pdf_not_pushed_yet_warns(tmp_path):
    root = _private_git(_root(tmp_path), named=("1",))
    errors, warnings = cr.check(root, GOOD)
    assert errors == []
    assert len(warnings) == 1 and warnings[0].startswith("1: important PDF has no copy off the laptop yet")


def test_pushed_kept_pdf_missing_here_fails(tmp_path):
    root = _private_git(_root(tmp_path, pdfs={"1": PDF}), named=("1",), pushed=("1",))
    (root / "pdfs" / "1.pdf").unlink()
    assert cr.check(root, GOOD) == (["1: pdfs/1.pdf is on origin/main but not here: pull or restore it"], [])


def test_kept_pdf_hash_mismatch_fails(tmp_path):
    root = _private_git(_root(tmp_path, pdfs={"1": PDF + b"x"}), named=("1",), pushed=("1",))
    assert cr.check(root, GOOD) == (["1: pdfs/1.pdf sha256 differs from manifest.csv"], [])


def test_pushed_pdf_not_named_fails(tmp_path):
    root = _private_git(_root(tmp_path, pdfs={"1": PDF}), pushed=("1",))
    assert cr.check(root, GOOD) == (["1: pdfs/1.pdf is on origin/main but .gitignore doesn't name it"], [])


def test_kept_id_without_manifest_row_fails(tmp_path):
    root = _private_git(_root(tmp_path), named=("9",))
    assert cr.check(root, GOOD) == (["9: .gitignore keeps pdfs/9.pdf but it is not in manifest.csv"], [])
