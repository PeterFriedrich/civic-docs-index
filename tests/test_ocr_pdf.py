"""src/ocr_pdf.py. The real-data test needs the laptop: the kept PDFs and tesseract."""
import difflib
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import ocr_pdf  # noqa: E402

REAL = Path(__file__).resolve().parents[1] / "data" / "raw" / "private"
SCAN, KEY = REAL / "pdfs" / "295439.pdf", REAL / "text" / "295437.txt"
RATE = re.compile(r"\b0\.\d{5,7}\b")


def test_missing_tools_raise_rather_than_return_nothing(monkeypatch, tmp_path):
    monkeypatch.setattr(ocr_pdf.shutil, "which", lambda name: None)
    assert not ocr_pdf.available()
    with pytest.raises(RuntimeError, match="tesseract"):
        ocr_pdf.ocr(tmp_path / "x.pdf")


def _key_pages(text: str, pages: list[int]) -> str:
    parts = re.split(r"^=== page (\d+) ===$", text, flags=re.M)
    return "\n".join(body for n, body in zip(parts[1::2], parts[2::2]) if int(n) in pages)


@pytest.mark.skipif(not (SCAN.exists() and KEY.exists() and ocr_pdf.available()),
                    reason="needs pdfs/295439.pdf, text/295437.txt and tesseract (the laptop)")
def test_real_sideways_rate_schedules_read_against_the_unsigned_twin():
    # Pages 10-11 of the signed 2026 tax bylaw are the rate schedules, printed sideways.
    # 295437 is the same bylaw unsigned, with a text layer: the answer key.
    ocr = "\n".join(ocr_pdf.ocr(SCAN, [10, 11]))
    key = _key_pages(KEY.read_text(encoding="utf-8"), [10, 11])
    assert sorted(RATE.findall(ocr)) == sorted(RATE.findall(key)) and len(RATE.findall(key)) >= 10
    k, o = key.split(), ocr.split()
    matched = sum(b.size for b in difflib.SequenceMatcher(None, k, o, autojunk=False).get_matching_blocks())
    assert matched / len(k) >= 0.9
