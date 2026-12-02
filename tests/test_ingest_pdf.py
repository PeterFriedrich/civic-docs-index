"""src/ingest_pdf.py: check, keep, extract, record. Fixtures are made up."""
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pytest  # noqa: E402

from src import ingest_pdf, ocr_pdf  # noqa: E402
from tests.test_check_pdf import make_pdf, write  # noqa: E402


@pytest.fixture(autouse=True)
def no_ocr(monkeypatch):
    """Tests run as if tesseract were absent unless they say otherwise, so the laptop and CI agree."""
    monkeypatch.setattr(ocr_pdf, "available", lambda: False)


def fake_ocr(monkeypatch, text="OCR words read from the scan"):
    monkeypatch.setattr(ocr_pdf, "available", lambda: True)
    monkeypatch.setattr(ocr_pdf, "ocr", lambda file: [text] * 2)


def run(tmp_path, data: bytes, doc_id="101", name="doc.pdf"):
    src = write(tmp_path, data, name)
    root = tmp_path / "private"
    rc = ingest_pdf.main([str(src), "--id", doc_id, "--root", str(root), "--obtained", "2026-11-24"])
    return rc, root


def manifest(root):
    with (root / "manifest.csv").open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def test_text_pdf_keeps_pdf_writes_text_and_row(tmp_path):
    rc, root = run(tmp_path, make_pdf(["alpha", "beta"]), name="Some Title, Attachment 1.pdf")
    assert rc == 0
    assert (root / "pdfs" / "101.pdf").read_bytes().startswith(b"%PDF-")
    text = (root / "text" / "101.txt").read_text()
    assert "=== page 1 ===\nalpha" in text and "=== page 2 ===\nbeta" in text
    [row] = manifest(root)
    assert row["title"] == "Some Title, Attachment 1"  # comma survives the CSV
    assert (row["pages"], row["scanned"], row["route"], row["obtained"]) == ("2", "0", "C", "2026-11-24")
    assert row["word_per_line"] == "0"


def test_scan_is_recorded_not_dropped(tmp_path):
    rc, root = run(tmp_path, make_pdf(["", ""]))
    assert rc == 0
    assert not (root / "text" / "101.txt").exists()
    assert (root / "pdfs" / "101.pdf").exists()
    [row] = manifest(root)
    assert (row["scanned"], row["text_bytes"], row["text_source"], row["ocr_confirmed"]) == ("1", "0", "none", "")


def test_scan_gets_ocr_text_marked_ocr_and_unconfirmed(tmp_path, monkeypatch, capsys):
    fake_ocr(monkeypatch)
    rc, root = run(tmp_path, make_pdf(["", ""]))
    assert rc == 0
    assert '"text_source": "ocr"' in capsys.readouterr().out
    assert (root / "text" / "101.txt").read_text().startswith("=== page 1 ===\nOCR words read from the scan")
    [row] = manifest(root)
    assert (row["scanned"], row["text_source"], row["ocr_confirmed"]) == ("1", "ocr", "")


def test_text_pdf_is_marked_pdf_and_never_ocred(tmp_path, monkeypatch):
    fake_ocr(monkeypatch)
    rc, root = run(tmp_path, make_pdf(["alpha"]))
    assert "OCR words" not in (root / "text" / "101.txt").read_text()
    assert manifest(root)[0]["text_source"] == "pdf"


def _confirmed_ocr_doc(tmp_path, monkeypatch, capsys):
    fake_ocr(monkeypatch)
    _, root = run(tmp_path, make_pdf(["", ""]))
    (root / ingest_pdf.OCR_CHECKS).write_text("| document_id | date | compared | wrong | for |\n|---|---|---|---|---|\n"
                                              "| 101 | 2026-11-20 | p1 | none | x |\n| 101 | 2026-11-28 | p2 | none | x |\n")
    capsys.readouterr()
    assert ingest_pdf.main(["--confirm-ocr", "101", "--root", str(root)]) == 0
    assert manifest(root)[0]["ocr_confirmed"] == "2026-11-28"  # the newest check
    capsys.readouterr()
    return root


def test_confirm_ocr_refused_without_its_log_row(tmp_path, monkeypatch, capsys):
    fake_ocr(monkeypatch)
    _, root = run(tmp_path, make_pdf(["", ""]))
    capsys.readouterr()
    assert ingest_pdf.main(["--confirm-ocr", "101", "--root", str(root)]) == 1
    assert "no row for 101 in ocr_checks.md" in capsys.readouterr().out
    assert manifest(root)[0]["ocr_confirmed"] == ""


def test_confirm_ocr_refused_for_a_text_layer_document(tmp_path, capsys):
    _, root = run(tmp_path, make_pdf(["alpha"]))
    (root / ingest_pdf.OCR_CHECKS).write_text("| 101 | 2026-11-28 | p1 | none | x |\n")
    assert ingest_pdf.main(["--confirm-ocr", "101", "--root", str(root)]) == 1
    assert manifest(root)[0]["ocr_confirmed"] == ""


def test_recheck_keeps_confirmation_while_ocr_text_is_unchanged(tmp_path, monkeypatch, capsys):
    root = _confirmed_ocr_doc(tmp_path, monkeypatch, capsys)
    assert ingest_pdf.main(["--recheck", "--root", str(root)]) == 0
    assert capsys.readouterr().out == ""
    assert manifest(root)[0]["ocr_confirmed"] == "2026-11-28"


def test_recheck_clears_confirmation_when_ocr_text_changes(tmp_path, monkeypatch, capsys):
    root = _confirmed_ocr_doc(tmp_path, monkeypatch, capsys)
    fake_ocr(monkeypatch, text="a newer tesseract reads it differently")
    assert ingest_pdf.main(["--recheck", "--root", str(root)]) == 0
    assert '"ocr_confirmed": ["2026-11-28", ""]' in capsys.readouterr().out
    assert manifest(root)[0]["ocr_confirmed"] == ""


def test_recheck_keeps_ocr_text_when_tesseract_is_missing(tmp_path, monkeypatch, capsys):
    root = _confirmed_ocr_doc(tmp_path, monkeypatch, capsys)
    monkeypatch.setattr(ocr_pdf, "available", lambda: False)
    assert ingest_pdf.main(["--recheck", "--root", str(root)]) == 0
    assert "OCR text kept" in capsys.readouterr().out
    assert (root / "text" / "101.txt").exists()
    assert manifest(root)[0]["ocr_confirmed"] == "2026-11-28"


def test_recheck_upgrades_the_previous_header_and_ingest_says_how(tmp_path, capsys):
    root = tmp_path / "private"
    root.mkdir()
    (root / "manifest.csv").write_text(",".join(ingest_pdf.PREVIOUS_FIELDS) + "\n")
    src = write(tmp_path, make_pdf(["alpha"]))
    assert ingest_pdf.main([str(src), "--id", "101", "--root", str(root)]) == 1
    assert "run --recheck once to upgrade it" in capsys.readouterr().out
    run(tmp_path, make_pdf(["alpha"]), doc_id="101")  # still refused
    assert manifest(root) == []
    old = ",".join(ingest_pdf.PREVIOUS_FIELDS) + "\n" + "7,T,s,1,1,0,1,0,C,d,d\n8,T,s,1,1,1,0,0,C,d,d\n"
    (root / "manifest.csv").write_text(old)
    assert ingest_pdf.main(["--recheck", "--root", str(root)]) == 0
    assert '"status": "upgraded"' in capsys.readouterr().out
    assert [(r["text_source"], r["ocr_confirmed"]) for r in manifest(root)] == [("none", ""), ("pdf", "")]


def test_challenge_page_refused_and_nothing_written(tmp_path, capsys):
    rc, root = run(tmp_path, b"<!doctype html><title>Verifying your browser</title>")
    assert rc == 1
    assert not root.exists()
    assert "refused" in capsys.readouterr().out


def test_same_id_same_file_is_noop(tmp_path):
    data = make_pdf(["alpha"])
    run(tmp_path, data)
    rc, root = run(tmp_path, data)
    assert rc == 0
    assert len(manifest(root)) == 1


def test_same_id_different_file_refused(tmp_path, capsys):
    run(tmp_path, make_pdf(["alpha"]))
    rc, root = run(tmp_path, make_pdf(["gamma"]))
    assert rc == 1
    assert "sha256 differs" in capsys.readouterr().out
    assert len(manifest(root)) == 1
    assert "alpha" in (root / "text" / "101.txt").read_text()


def test_non_numeric_id_rejected(tmp_path):
    src = write(tmp_path, make_pdf(["alpha"]))
    try:
        ingest_pdf.main([str(src), "--id", "Attachment 1", "--root", str(tmp_path / "p")])
    except SystemExit as e:
        assert e.code == 2
    else:
        raise AssertionError("expected argparse error")


# The shape of text/295437.txt page 1: a space-only line after every word.
WORD_PER_LINE = "THE\n \nCITY\n \nOF\n \nEDMONTON\n \n \nBYLAW\n \n21442\n \n"


def test_word_per_line_text_is_rejoined_with_words_intact(tmp_path, monkeypatch, capsys):
    import pypdf

    monkeypatch.setattr(pypdf.PageObject, "extract_text", lambda self, *a, **k: WORD_PER_LINE * 4)  # long enough not to be a thin page
    rc, root = run(tmp_path, make_pdf(["alpha"]))
    assert rc == 0
    assert '"word_per_line": false' in capsys.readouterr().out
    text = (root / "text" / "101.txt").read_text()
    assert text.startswith("=== page 1 ===\nTHE CITY OF EDMONTON")
    assert text.split()[4:] == (WORD_PER_LINE * 4).split()  # past the 4-token page marker
    [row] = manifest(root)
    assert row["word_per_line"] == "0"


def test_text_still_word_per_line_after_the_join_is_kept_and_flagged(tmp_path, monkeypatch, capsys):
    import pypdf

    other_shape = WORD_PER_LINE.replace("\n \n", "\n  \n")  # a variant the join does not cover
    monkeypatch.setattr(pypdf.PageObject, "extract_text", lambda self, *a, **k: other_shape * 4)
    rc, root = run(tmp_path, make_pdf(["alpha"]))
    assert rc == 0
    assert '"word_per_line": true' in capsys.readouterr().out
    [row] = manifest(root)
    assert row["word_per_line"] == "1"


def test_space_only_paragraph_breaks_in_a_good_file_are_kept(tmp_path, monkeypatch):
    import pypdf

    page = "Costs and Revenues\nfor New Areas\n \nRecommendation:\n" + "Council approves the report as written.\n" * 4
    monkeypatch.setattr(pypdf.PageObject, "extract_text", lambda self, *a, **k: page)
    rc, root = run(tmp_path, make_pdf(["alpha"]))
    assert rc == 0
    assert "New Areas\n \nRecommendation:" in (root / "text" / "101.txt").read_text()


def test_one_cell_per_line_table_is_not_word_per_line():
    # text/164273.txt: a table, one cell per line, no space-only lines.
    assert not ingest_pdf.word_per_line("Highlands\nReconstruction\nHolyrood\nMicrosurfacing\n2015\n")
    assert not ingest_pdf.word_per_line("")


def test_old_manifest_header_refused_nothing_appended(tmp_path, capsys):
    root = tmp_path / "private"
    root.mkdir()
    old = "document_id,title,sha256,bytes,pages,text_bytes,scanned,route,obtained,ingested\n"
    (root / "manifest.csv").write_text(old)
    src = write(tmp_path, make_pdf(["alpha"]))
    rc = ingest_pdf.main([str(src), "--id", "101", "--root", str(root)])
    assert rc == 1
    assert "manifest header" in capsys.readouterr().out
    assert (root / "manifest.csv").read_text() == old
    assert not (root / "text").exists()


def test_recheck_turns_a_stamped_scan_into_a_scan_and_drops_its_text(tmp_path, monkeypatch, capsys):
    from src import check_pdf

    # Ingest under the old rule (scan = no text at all), then recheck under the current one.
    stamp = make_pdf(["Attachment #1 Page 1 of 1 Report: CR_0000"], pad=False)
    monkeypatch.setattr(check_pdf, "SCAN_PAGE_BYTES", 0)
    run(tmp_path, stamp)
    root = tmp_path / "private"
    assert manifest(root)[0]["scanned"] == "0" and (root / "text" / "101.txt").exists()
    monkeypatch.undo()
    monkeypatch.setattr(ocr_pdf, "available", lambda: False)  # undo() removed the autouse no_ocr too
    capsys.readouterr()
    assert ingest_pdf.main(["--recheck", "--root", str(root)]) == 0
    assert '"changed": {"scanned": ["0", "1"], "text_source": ["pdf", "none"]}' in capsys.readouterr().out
    [row] = manifest(root)
    assert (row["scanned"], row["obtained"], row["route"]) == ("1", "2026-11-24", "C")  # provenance kept
    assert not (root / "text" / "101.txt").exists()


def test_recheck_reports_rows_it_cannot_recheck(tmp_path, capsys):
    run(tmp_path, make_pdf(["alpha"]), doc_id="101")
    run(tmp_path, make_pdf(["beta"]), doc_id="102")
    root = tmp_path / "private"
    (root / "pdfs" / "101.pdf").unlink()
    (root / "pdfs" / "102.pdf").write_bytes(make_pdf(["gamma"]))
    capsys.readouterr()
    assert ingest_pdf.main(["--recheck", "--root", str(root)]) == 0
    out = capsys.readouterr().out
    assert "no kept PDF" in out and "is not the manifest's" in out
    assert len(manifest(root)) == 2


def test_recheck_with_nothing_changed_prints_nothing_and_keeps_the_manifest(tmp_path, capsys):
    run(tmp_path, make_pdf(["alpha"]))
    root = tmp_path / "private"
    before = (root / "manifest.csv").read_text()
    capsys.readouterr()
    assert ingest_pdf.main(["--recheck", "--root", str(root)]) == 0
    assert capsys.readouterr().out == ""
    assert (root / "manifest.csv").read_text() == before


URL = "https://www.edmonton.ca/sites/default/files/public-files/2022FinancialAnnualReport.pdf"


def test_web_document_is_ingested_with_its_slug_url_and_route_w(tmp_path):
    src = write(tmp_path, make_pdf(["alpha"]))
    root = tmp_path / "private"
    assert ingest_pdf.main([str(src), "--id", "edmonton-annual-report-2022", "--url", URL, "--root", str(root)]) == 0
    [row] = manifest(root)
    assert (row["source"], row["source_url"], row["route"]) == ("web", URL, "W")
    assert (root / "text" / "edmonton-annual-report-2022.txt").exists()
    rc, _ = run(tmp_path, make_pdf(["beta"]), doc_id="102")
    assert rc == 0 and manifest(root)[1]["source"] == "escribe" and manifest(root)[1]["source_url"] == ""


@pytest.mark.parametrize("args", [
    ["--id", "edmonton-annual-report-2022"],  # a slug needs the URL it came from
    ["--id", "101", "--url", URL],  # a DocumentId's URL follows from the id
    ["--id", "Edmonton-2022", "--url", URL],  # not a slug
    ["--id", "edmonton-2022", "--url", "www.edmonton.ca/x.pdf"],  # not a URL
])
def test_id_and_url_that_do_not_belong_together_are_refused(tmp_path, args):
    src = write(tmp_path, make_pdf(["alpha"]))
    with pytest.raises(SystemExit) as e:
        ingest_pdf.main([str(src), *args, "--root", str(tmp_path / "p")])
    assert e.value.code == 2 and not (tmp_path / "p").exists()


def test_recheck_upgrades_the_pre_source_header(tmp_path, capsys):
    root = tmp_path / "private"
    root.mkdir()
    (root / "manifest.csv").write_text(",".join(ingest_pdf.PRE_SOURCE_FIELDS) + "\n7,T,s,1,1,0,1,0,C,d,d,ocr,2026-11-30\n")
    assert run(tmp_path, make_pdf(["alpha"]))[0] == 1
    assert "run --recheck once to upgrade it" in capsys.readouterr().out
    assert ingest_pdf.main(["--recheck", "--root", str(root)]) == 0
    assert "manifest gained source, source_url" in capsys.readouterr().out
    [row] = manifest(root)
    assert (row["text_source"], row["ocr_confirmed"], row["source"], row["source_url"]) == ("ocr", "2026-11-30", "escribe", "")


def test_ocr_check_rows_are_read_for_slug_ids():
    md = "| 295439 | 2026-12-02 | five rates |\n| chc-annual-report-2022 | 2026-12-03 | totals |\n"
    assert ingest_pdf.ocr_check_dates(md) == {"295439": ["2026-12-02"], "chc-annual-report-2022": ["2026-12-03"]}


@pytest.mark.parametrize("doc_id", ["edmonton", "edmonton-2022-", "edmonton--2022", "-edmonton-2022"])
def test_slug_needs_single_hyphens_between_words(tmp_path, doc_id):
    assert ingest_pdf.id_problem(doc_id, "web", URL)
    assert ingest_pdf.id_problem("edmonton-annual-report-2022", "web", URL) is None


def test_same_file_under_another_url_is_refused(tmp_path, capsys):
    src = write(tmp_path, make_pdf(["alpha"]))
    root = tmp_path / "private"
    args = [str(src), "--id", "edmonton-annual-report-2022", "--root", str(root), "--url"]
    assert ingest_pdf.main(args + [URL]) == 0
    assert ingest_pdf.main(args + [URL.replace("2022F", "2022-F")]) == 1
    assert "already ingested from" in capsys.readouterr().out
    assert [r["source_url"] for r in manifest(root)] == [URL]


def test_reingest_without_kept_pdf_adds_it_and_changes_nothing_else(tmp_path, capsys):
    """The laptop's step for a route S document: same file, same id and URL, no pdfs/ copy."""
    src = write(tmp_path, make_pdf(["alpha"]))
    root = tmp_path / "private"
    args = [str(src), "--id", "edmonton-annual-report-2022", "--root", str(root), "--url", URL, "--route", "S"]
    assert ingest_pdf.main(args) == 0
    before = (root / "manifest.csv").read_text()
    (root / "pdfs" / "edmonton-annual-report-2022.pdf").unlink()
    capsys.readouterr()
    assert ingest_pdf.main(args) == 0
    assert '"pdf added"' in capsys.readouterr().out
    assert (root / "pdfs" / "edmonton-annual-report-2022.pdf").read_bytes() == src.read_bytes()
    assert (root / "manifest.csv").read_text() == before
