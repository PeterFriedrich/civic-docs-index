"""Tests for src/build_index.py and src/search.py (docs/SPEC_search.md §Guards)."""
import csv
import json
import os
import sqlite3
from pathlib import Path

import pytest

from src import build_index, search

FIELDS = "document_id,title,sha256,bytes,pages,text_bytes,scanned,word_per_line,route,obtained,ingested,text_source,ocr_confirmed,source,source_url,extractor,extractor_commit\n"
REAL = build_index.ROOT


def _line(doc, title, meeting="m1", date="2022/02/16", name="Executive Committee"):
    return json.dumps({"meeting_id": meeting, "date": date, "meeting": name, "document_id": doc, "title": title}) + "\n"


def _root(tmp_path, extra_catalogue=""):
    root = tmp_path / "private"
    (root / "text").mkdir(parents=True)
    (root / "catalogue").mkdir()
    (root / build_index.CATALOGUE / "titles_2017-2025.jsonl").write_text(
        _line("1", "REPORT - FCS00406 - Leduc Assessment")
        + _line("1", "REPORT - FCS00406 - Leduc Assessment")  # the crawl's exact duplicate
        + _line("1", "REPORT - FCS00406 - Leduc Assessment", meeting="m2", date="2022/02/22", name="City Council")
        + _line("2", "Signed Bylaw - Leduc tax")
        + _line("3", "CR_6605 Leduc annexation update")
        + _line(None, None, meeting="m3")
        + extra_catalogue)
    (root / "manifest.csv").write_text(FIELDS + "1,T1,s,1,2,1,0,0,C,d,d,pdf,,escribe,\n2,T2,s,1,1,0,1,0,C,d,d,none,,escribe,\n9,Outside the catalogue,s,1,1,1,0,1,C,d,d,pdf,,escribe,\n")
    (root / "text" / "1.txt").write_text("=== page 1 ===\nthe lower of the two rates\n\n=== page 2 ===\nforgiveness of taxes\n")
    (root / "text" / "9.txt").write_text("=== page 1 ===\n" + "".join(f"{w}\n \n" for w in "Negotiation Commitments for annexed land".split()))
    return root


def _db(index):
    return sqlite3.connect(index)


def test_counts_match_sources(tmp_path):
    out = build_index.build(_root(tmp_path), tmp_path / "i.sqlite")
    assert out["read"] == {"catalogue_files": 1, "catalogue_lines": 6, "catalogue_links": 5, "catalogue_duplicate_lines": 1,
                           "catalogue_meetings_without_links": 1, "manifest_rows": 3, "text_files": 2,
                           "catalogue_ids_with_variant_titles": 0}
    assert out["written"] == {"documents": 4, "documents_not_in_catalogue": 1, "appearances": 4,
                              "report_numbers": 2, "pages": 3, "titles": 4}


def test_malformed_catalogue_line_fails_and_keeps_old_index(tmp_path):
    index = tmp_path / "i.sqlite"
    build_index.build(_root(tmp_path), index)
    before = index.read_bytes()
    with pytest.raises(build_index.BuildError, match="catalogue line 7"):
        build_index.build(_root(tmp_path / "b", extra_catalogue='{"meeting_id": "m4"\n'), index)
    assert index.read_bytes() == before
    assert list(tmp_path.glob(".index-*")) == []


def test_missing_text_fails(tmp_path):
    root = _root(tmp_path)
    (root / "text" / "1.txt").unlink()
    with pytest.raises(build_index.BuildError, match="1: manifest text_source=pdf but no text/1.txt"):
        build_index.build(root, tmp_path / "i.sqlite")


def test_text_without_page_markers_fails(tmp_path):
    root = _root(tmp_path)
    (root / "text" / "9.txt").write_text("no markers")
    with pytest.raises(build_index.BuildError, match="9: text/9.txt has no"):
        build_index.build(root, tmp_path / "i.sqlite")


def test_phrase_finds_page_and_meetings(tmp_path):
    index = tmp_path / "i.sqlite"
    build_index.build(_root(tmp_path), index)
    out = search.search(_db(index), '"lower of the two rates"', 10, False)
    assert [(h["document_id"], h["page"]) for h in out["hits"]] == [("1", 1)]
    assert [m["meeting"] for m in out["hits"][0]["meetings"]] == ["Executive Committee", "City Council"]


def test_phrase_matches_one_word_per_line_text(tmp_path):
    index = tmp_path / "i.sqlite"
    build_index.build(_root(tmp_path), index)
    out = search.search(_db(index), '"negotiation commitment"', 10, False)
    assert [h["document_id"] for h in out["hits"]] == ["9"]


def test_title_match_without_text_is_listed_with_status(tmp_path):
    index = tmp_path / "i.sqlite"
    build_index.build(_root(tmp_path), index)
    out = search.search(_db(index), "leduc", 10, False)
    assert out["hits"] == []
    assert sorted((t["document_id"], t["status"]) for t in out["title_only"]) == [
        ("1", "text"), ("2", "scan"), ("3", "not_acquired")]
    assert out["title_only_total"] == 3


def test_limit_cuts_lists_but_not_totals(tmp_path):
    index = tmp_path / "i.sqlite"
    build_index.build(_root(tmp_path), index)
    out = search.search(_db(index), "leduc", 1, False)
    assert len(out["title_only"]) == 1 and out["title_only_total"] == 3


def test_unparseable_query_is_retried_quoted(tmp_path):
    index = tmp_path / "i.sqlite"
    build_index.build(_root(tmp_path), index)
    out = search.search(_db(index), "forgiveness-of", 10, False)
    assert out["query_mode"] == "quoted"
    assert [(h["document_id"], h["page"]) for h in out["hits"]] == [("1", 2)]


def test_report_lookup_normalises(tmp_path):
    index = tmp_path / "i.sqlite"
    root = _root(tmp_path)
    build_index.build(root, index)
    assert [d["document_id"] for d in search.lookup_report(_db(index), "cr6605", root)["documents"]] == ["3"]
    assert [d["document_id"] for d in search.lookup_report(_db(index), "FCS_00406", root)["documents"]] == ["1"]


def test_id_lookup_reports_scan_and_outside_catalogue(tmp_path):
    index = tmp_path / "i.sqlite"
    root = _root(tmp_path)
    build_index.build(root, index)
    db = _db(index)
    assert search.lookup_id(db, "2", root)["status"] == "scan"
    assert search.lookup_id(db, "2", root)["text_path"] is None
    nine = search.lookup_id(db, "9", root)
    assert (nine["status"], nine["in_catalogue"]) == ("text", 0)
    assert search.lookup_id(db, "404", root) == {"id": "404", "found": False}


def test_stale_index_is_rebuilt(tmp_path):
    index = tmp_path / "i.sqlite"
    root = _root(tmp_path)
    assert search.ensure_index(root, index) is True
    assert search.ensure_index(root, index) is False
    t = root / "text" / "1.txt"
    t.write_text(t.read_text() + "=== page 3 ===\nmill rate\n")
    later = index.stat().st_mtime + 5
    os.utime(t, (later, later))
    assert search.ensure_index(root, index) is True
    assert [h["page"] for h in search.search(_db(index), '"mill rate"', 10, False)["hits"]] == [3]


def test_cli_prints_one_json_object(tmp_path, capsys):
    root = _root(tmp_path)
    assert search.main(["--root", str(root), "--index", str(tmp_path / "i.sqlite"), "leduc"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["index_rebuilt_now"] is True and out["title_only_total"] == 3


def test_cli_without_data_reports_failure(tmp_path, capsys):
    assert search.main(["--root", str(tmp_path / "none"), "--index", str(tmp_path / "i.sqlite"), "x"]) == 1
    assert "index build failed" in capsys.readouterr().out


def test_report_numbers_take_the_prefix_length_and_skip_years():
    assert build_index.report_numbers("Report CR 4259 Attachment") == {"CR4259"}
    assert build_index.report_numbers("CR_44442017EdmontonNorthlands") == {"CR4444"}
    assert build_index.report_numbers("FCS0040612 and OCA 2018 Annual Plan and ES2021") == {"FCS00406"}
    assert build_index.report_numbers("UFCSD00123 EXTCO01234 IIS01330rev") == {"UFCSD00123", "EXTCO01234", "IIS01330"}


def test_duplicate_manifest_id_fails(tmp_path):
    root = _root(tmp_path)
    m = root / "manifest.csv"
    m.write_text(m.read_text() + "1,T1 again,s,1,1,0,1,0,C,d,d\n")
    with pytest.raises(build_index.BuildError, match="manifest.csv line 5: duplicate document_id 1"):
        build_index.build(root, tmp_path / "i.sqlite")


def test_bad_manifest_value_is_a_json_error_not_a_traceback(tmp_path, capsys):
    root = _root(tmp_path)
    m = root / "manifest.csv"
    m.write_text(m.read_text().replace("1,T1,s,1,2,", "1,T1,s,1,,"))
    assert search.main(["--root", str(root), "--index", str(tmp_path / "i.sqlite"), "x"]) == 1
    assert "bad scanned/word_per_line/pages for 1" in json.loads(capsys.readouterr().out)["error"]


def test_text_before_first_page_marker_fails(tmp_path):
    root = _root(tmp_path)
    (root / "text" / "9.txt").write_text("preamble\n=== page 1 ===\nx\n")
    with pytest.raises(build_index.BuildError, match="text before its first page marker"):
        build_index.build(root, tmp_path / "i.sqlite")


def test_file_changed_during_build_is_rebuilt(tmp_path):
    index = tmp_path / "i.sqlite"
    root = _root(tmp_path)
    build_index.build(root, index)
    stamp = float(dict(_db(index).execute("SELECT key, value FROM meta"))["newest_input"])
    t = root / "text" / "1.txt"
    os.utime(t, (stamp + 0.001, stamp + 0.001))  # newer than what was read, older than the index file
    assert search.ensure_index(root, index) is True


def test_index_from_another_root_is_rebuilt(tmp_path):
    index = tmp_path / "i.sqlite"
    other = _root(tmp_path / "b")
    for f in [*other.rglob("*"), other]:
        os.utime(f, (1, 1))  # older than anything, so only the root check can trigger the rebuild
    build_index.build(_root(tmp_path / "a"), index)
    assert search.ensure_index(other, index) is True


def test_titles_fallback_is_reported_in_query_mode(tmp_path):
    index = tmp_path / "i.sqlite"
    build_index.build(_root(tmp_path), index)
    assert search.search(_db(index), "text:rates", 10, False)["query_mode"] == "quoted"


def test_real_sqlite_error_is_not_retried_as_a_query():
    class Locked:
        calls = 0

        def execute(self, *a):
            self.calls += 1
            if self.calls == 1:
                raise sqlite3.OperationalError("database is locked")
            raise AssertionError("retried a non-syntax error as a quoted query")
    with pytest.raises(sqlite3.OperationalError, match="locked"):
        search._match(Locked(), "SELECT 1", "leduc", ())


def test_sqlite_error_is_a_json_error(tmp_path, capsys):
    index = tmp_path / "i.sqlite"
    root = _root(tmp_path)
    build_index.build(root, index)
    db = _db(index)
    db.execute("DROP TABLE titles_fts")
    db.commit()
    assert search.main(["--root", str(root), "--index", str(index), "leduc"]) == 1
    assert "no such table: titles_fts" in json.loads(capsys.readouterr().out)["error"]


def test_limit_below_one_is_refused(tmp_path):
    with pytest.raises(SystemExit):
        search.main(["--root", str(tmp_path), "--limit", "0", "x"])

# --- known answers on the real data (the private repo; never in CI) ---

real = pytest.mark.skipif(not (REAL / "manifest.csv").exists(), reason="private repo not cloned")


@pytest.fixture(scope="module")
def real_db(tmp_path_factory):
    index = tmp_path_factory.mktemp("real") / "index.sqlite"
    build_index.build(REAL, index)
    return sqlite3.connect(index)


@real
def test_real_counts_match_an_independent_count(real_db):
    ids, pairs = set(), set()
    for line in (l for f in build_index.catalogue_files(REAL) for l in f.read_text(encoding="utf-8").splitlines()):
        d = json.loads(line)
        if d["document_id"]:
            ids.add(d["document_id"])
            pairs.add((d["document_id"], d["meeting_id"]))
    with (REAL / "manifest.csv").open(newline="", encoding="utf-8") as f:
        manifest = list(csv.DictReader(f))
    pages = sum(int(r["pages"]) for r in manifest if r["text_source"] != "none")
    q = lambda sql: real_db.execute(sql).fetchone()[0]  # noqa: E731
    assert q("SELECT count(*) FROM documents") == len(ids | {r["document_id"] for r in manifest})
    assert q("SELECT count(*) FROM appearances") == len(pairs)
    assert q("SELECT count(*) FROM pages_fts") == pages


@real
def test_real_phrase_from_130904_page_1(real_db):
    out = search.search(real_db, '"considerations to approve forgiveness of taxes"', 10, False)
    assert ("130904", 1) in [(h["document_id"], h["page"]) for h in out["hits"]]


@real
def test_real_one_word_per_line_phrase_finds_9778(real_db):
    out = search.search(real_db, '"Negotiation Commitments"', 10, False)
    assert "9778" in [h["document_id"] for h in out["hits"]]


@real
def test_real_scan_and_report_and_outside_catalogue(real_db):
    d = search.lookup_id(real_db, "295439", REAL)
    assert (d["status"], d["ocr_confirmed"]) == ("ocr", "2026-12-23") and d["text_path"]
    assert "130904" in [d["document_id"] for d in search.lookup_report(real_db, "FCS00406", REAL)["documents"]]
    assert search.lookup_id(real_db, "42331", REAL)["in_catalogue"] == 0


def _with_ocr_doc(tmp_path, confirmed=""):
    root = _root(tmp_path)
    with (root / "manifest.csv").open("a") as f:
        f.write(f"4,Scanned bylaw,s,1,1,0,1,0,C,d,d,ocr,{confirmed},escribe,\n")
    (root / "text" / "4.txt").write_text("=== page 1 ===\nthe mill rate schedule\n")
    index = tmp_path / "i.sqlite"
    build_index.build(root, index)
    return root, _db(index)


def test_ocr_text_is_searchable_and_marked_unconfirmed(tmp_path):
    root, db = _with_ocr_doc(tmp_path)
    [hit] = search.search(db, '"mill rate"', 10, False)["hits"]
    assert (hit["document_id"], hit["status"], hit["ocr_confirmed"]) == ("4", "ocr", None)
    d = search.lookup_id(db, "4", root)
    assert (d["status"], d["ocr_confirmed"]) == ("ocr", None) and d["text_path"].endswith("4.txt")
    assert search.search(db, '"lower of"', 10, False)["hits"][0]["ocr_confirmed"] is None  # every hit carries it


def test_confirmed_ocr_carries_its_date(tmp_path):
    root, db = _with_ocr_doc(tmp_path, confirmed="2026-11-28")
    assert search.search(db, '"mill rate"', 10, False)["hits"][0]["ocr_confirmed"] == "2026-11-28"


@pytest.mark.parametrize("row, why", [
    ("4,T,s,1,1,0,1,0,C,d,d,pdf,,escribe,\n", "a scan cannot have a text layer source"),
    ("4,T,s,1,1,0,0,0,C,d,d,ocr,,escribe,\n", "a text-layer file is not OCR"),
    ("4,T,s,1,1,0,0,0,C,d,d,pdf,2026-11-28,escribe,\n", "only OCR text is confirmed"),
    ("4,T,s,1,1,0,1,0,C,d,d,,,escribe,\n", "text_source is required"),
])
def test_inconsistent_text_source_fails_the_build(tmp_path, row, why):
    root = _root(tmp_path)
    with (root / "manifest.csv").open("a") as f:
        f.write(row)
    (root / "text" / "4.txt").write_text("=== page 1 ===\nx\n")
    with pytest.raises(build_index.BuildError, match="bad text_source/ocr_confirmed for 4"):
        build_index.build(root, tmp_path / "i.sqlite")


def test_previous_manifest_header_fails_the_build_with_the_fix(tmp_path):
    root = _root(tmp_path)
    old = FIELDS.replace(",text_source,ocr_confirmed", "")
    (root / "manifest.csv").write_text(old + "1,T1,s,1,2,1,0,0,C,d,d\n")
    with pytest.raises(build_index.BuildError, match="run python -m src.ingest_pdf --recheck"):
        build_index.build(root, tmp_path / "i.sqlite")


def test_title_only_ocr_result_carries_ocr_confirmed(tmp_path):
    root, db = _with_ocr_doc(tmp_path, confirmed="2026-11-28")
    [d] = [t for t in search.search(db, "scanned", 10, False)["title_only"] if t["document_id"] == "4"]
    assert (d["status"], d["ocr_confirmed"]) == ("ocr", "2026-11-28")


WEB_URL = "https://www.calgary.ca/content/dam/www/cfod/finance/documents/Finance-2023-Annual-Report.pdf"


def _with_web_doc(tmp_path, row=None):
    root = _root(tmp_path)
    with (root / "manifest.csv").open("a") as f:
        f.write(row or f"calgary-annual-report-2023,City of Calgary 2023 Annual Report,s,1,1,1,0,0,W,d,d,pdf,,web,{WEB_URL}\n")
    (root / "text" / "calgary-annual-report-2023.txt").write_text("=== page 1 ===\nconsolidated statement of operations\n")
    return root


def test_web_document_is_found_by_text_title_and_slug_with_its_url(tmp_path):
    root, index = _with_web_doc(tmp_path), tmp_path / "i.sqlite"
    build_index.build(root, index)
    db = _db(index)
    [hit] = search.search(db, '"statement of operations"', 10, False)["hits"]
    assert (hit["document_id"], hit["source_url"], hit["meetings"]) == ("calgary-annual-report-2023", WEB_URL, [])
    [t] = search.search(db, "Calgary", 10, True)["title_only"]
    assert (t["document_id"], t["source_url"]) == ("calgary-annual-report-2023", WEB_URL)
    d = search.lookup_id(db, "calgary-annual-report-2023", root)
    assert (d["status"], d["in_catalogue"], d["source_url"]) == ("text", 0, WEB_URL)
    assert search.lookup_id(db, "1", root)["source_url"] is None
    assert search.main(["--id", "calgary-annual-report-2023", "--root", str(root), "--index", str(index)]) == 0


@pytest.mark.parametrize("row, why", [
    (f"calgary-annual-report-2023,T,s,1,1,1,0,0,W,d,d,pdf,,escribe,\n", "an eSCRIBE id is a numeric DocumentId"),
    (f"calgary-annual-report-2023,T,s,1,1,1,0,0,W,d,d,pdf,,web,\n", "needs the URL it was fetched from"),
    (f"calgary-annual-report-2023,T,s,1,1,1,0,0,W,d,d,pdf,,,{WEB_URL}\n", "source is escribe or web"),
])
def test_id_source_and_url_that_disagree_fail_the_build(tmp_path, row, why):
    with pytest.raises(build_index.BuildError, match=why):
        build_index.build(_with_web_doc(tmp_path, row), tmp_path / "i.sqlite")


def test_escribe_row_with_a_url_fails_the_build(tmp_path):
    root = _root(tmp_path)
    m = root / "manifest.csv"
    m.write_text(m.read_text().replace("pdf,,escribe,\n", f"pdf,,escribe,{WEB_URL}\n", 1))
    with pytest.raises(build_index.BuildError, match="an eSCRIBE document has no source_url"):
        build_index.build(root, tmp_path / "i.sqlite")


def test_index_from_older_code_is_rebuilt(tmp_path):
    root, index = _root(tmp_path), tmp_path / "i.sqlite"
    build_index.build(root, index)
    db = _db(index)
    db.execute("DELETE FROM meta WHERE key='schema'")  # what an index built before the schema key looks like
    db.commit()
    db.close()
    assert search.ensure_index(root, index) is True
    assert search.ensure_index(root, index) is False


def test_short_manifest_row_is_a_build_error_not_a_crash(tmp_path):
    root = _with_web_doc(tmp_path, "calgary-annual-report-2023,T,s,1,1,1,0,0,W,d,d,pdf,,web\n")
    with pytest.raises(build_index.BuildError, match="needs the URL it was fetched from"):
        build_index.build(root, tmp_path / "i.sqlite")


def test_second_crawl_file_is_read_and_triggers_rebuild(tmp_path):
    root, index = _root(tmp_path), tmp_path / "i.sqlite"
    build_index.build(root, index)
    (root / build_index.CATALOGUE / "titles_2026.jsonl").write_text(
        _line("50", "Report - FCS09999 2026 budget", meeting="m9", date="2026/03/02"))
    assert search.ensure_index(root, index) is True
    db = _db(index)
    assert db.execute("SELECT in_catalogue FROM documents WHERE document_id='50'").fetchone() == (1,)
    assert db.execute("SELECT date FROM appearances WHERE document_id='50'").fetchone() == ("2026/03/02",)
    assert json.loads(db.execute("SELECT value FROM meta WHERE key='read'").fetchone()[0])["catalogue_files"] == 2


def test_no_catalogue_file_fails(tmp_path):
    root = _root(tmp_path)
    (root / build_index.CATALOGUE / "titles_2017-2025.jsonl").unlink()
    with pytest.raises(build_index.BuildError, match="no catalogue/titles_"):
        build_index.build(root, tmp_path / "i.sqlite")


def test_bin_search_runs_from_another_project_folder(tmp_path):
    # A caller's own src/search.py must not shadow ours.
    import subprocess
    root, index = _root(tmp_path), tmp_path / "i.sqlite"
    caller = tmp_path / "other-project"
    (caller / "src").mkdir(parents=True)
    (caller / "src" / "__init__.py").write_text("")
    (caller / "src" / "search.py").write_text("print('DECOY')\n")
    out = subprocess.run([str(Path(__file__).resolve().parent.parent / "bin" / "search"),
                          "--root", str(root), "--index", str(index), "--id", "1"],
                         cwd=caller, capture_output=True, text=True, check=True).stdout
    assert json.loads(out)["document_id"] == "1"


# The interface tutoring-sources and knowledge-distillery reuse (docs/DECISIONS.md 2026-12-10).
TELL = "changes the interface sibling projects reuse: tell tutoring-sources and knowledge-distillery first, then update this test"
SEARCH_OPTIONS = {"query", "id", "report", "limit", "titles_only", "root", "index"}
RESULT = {"document_id", "meetings", "ocr_confirmed", "source_url", "status", "title"}
DOCUMENT = RESULT | {"found", "in_catalogue", "pages", "report_numbers", "text_path", "word_per_line"}
STAMP = {"index_built", "index_rebuilt_now"}
SHAPES = {
    ("rates",): (STAMP | {"hits", "query", "query_mode", "text_hits_total", "title_only", "title_only_total"},
                 {"hits": RESULT | {"page", "rank", "snippet", "source"}}),
    ("leduc", "--titles-only"): (STAMP | {"query", "query_mode", "title_only", "title_only_total"},
                                 {"title_only": RESULT}),
    ("--id", "1"): (STAMP | DOCUMENT, {"meetings": {"date", "meeting", "meeting_id"}}),
    ("--report", "FCS00406"): (STAMP | {"documents", "report"}, {"documents": DOCUMENT}),
}


def test_sibling_interface_is_frozen(tmp_path, capsys, monkeypatch):
    import argparse
    import inspect
    from src import ocr_pdf
    seen = {}
    real_parse = argparse.ArgumentParser.parse_args
    monkeypatch.setattr(argparse.ArgumentParser, "parse_args",
                        lambda self, a=None, ns=None: seen.setdefault("ns", real_parse(self, a, ns)))
    root = _root(tmp_path)
    for args, (top, lists) in SHAPES.items():
        seen.clear()
        search.main(["--root", str(root), "--index", str(tmp_path / "i.sqlite"), *args])
        out = json.loads(capsys.readouterr().out)
        assert set(vars(seen["ns"])) == SEARCH_OPTIONS, f"search options {TELL}"
        assert set(out) == top, f"search {args} JSON keys {TELL}"
        for key, fields in lists.items():
            assert out[key] and set(out[key][0]) == fields, f"search {args} {key}[] keys {TELL}"
    assert list(inspect.signature(ocr_pdf.ocr).parameters) == ["file", "pages"], f"src.ocr_pdf.ocr {TELL}"
    assert 'python -m src.ocr_pdf FILE' in ocr_pdf.__doc__, f"src.ocr_pdf command line {TELL}"


def test_extractor_that_does_not_fit_fails_the_build(tmp_path):
    root = _root(tmp_path)
    with (root / "manifest.csv").open("a") as f:
        f.write("4,T,s,1,1,0,0,0,C,d,d,pdf,,escribe,,ingest_pdf,not-a-commit\n")
    (root / "text" / "4.txt").write_text("=== page 1 ===\nx\n")
    with pytest.raises(build_index.BuildError, match="line 5: extractor_commit='not-a-commit'"):
        build_index.build(root, tmp_path / "i.sqlite")


def test_manifest_without_extractor_columns_still_builds(tmp_path):
    root = _root(tmp_path)
    m = root / "manifest.csv"
    m.write_text(m.read_text().replace(",extractor,extractor_commit\n", "\n", 1))
    build_index.build(root, tmp_path / "i.sqlite")  # the next ingest adds the columns; search keeps working until then
