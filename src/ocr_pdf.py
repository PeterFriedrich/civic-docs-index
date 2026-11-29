"""OCR a scanned PDF into page texts, for src/ingest_pdf.py.

    python -m src.ocr_pdf FILE        prints the text, one "=== page N ===" block per page

Laptop only: it runs the system programs pdftoppm (poppler-utils) and tesseract
(tesseract-ocr, English). Each page is rendered at 300 dpi greyscale and read
with --psm 1, which detects orientation: the 2026 tax bylaw's two rate
schedules are printed sideways, and without it they come out as noise (recall
85% -> 96% against its unsigned twin, 2026-11-28, docs/ACQUISITION_TESTS.md
§"OCR"). One page at a time, so memory stays small.

OCR text can be wrong without showing it, so the manifest marks it
text_source=ocr and ocr_confirmed stays empty until the owner checks it.
"""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from pypdf import PdfReader

DPI = 300
TOOLS = ("pdftoppm", "tesseract")


def available() -> bool:
    return all(shutil.which(t) for t in TOOLS)


def ocr(file: Path, pages: list[int] | None = None) -> list[str]:
    """One string per page (all, or the 1-based `pages`). Raises RuntimeError when a tool is missing."""
    if not available():
        raise RuntimeError(f"OCR needs {' and '.join(TOOLS)} on PATH (apt: poppler-utils, tesseract-ocr)")
    out_pages = []
    with tempfile.TemporaryDirectory() as tmp:
        for n in pages or range(1, len(PdfReader(file).pages) + 1):
            png = Path(tmp) / f"p{n}"
            subprocess.run(["pdftoppm", "-r", str(DPI), "-gray", "-png", "-singlefile", "-f", str(n), "-l", str(n),
                            str(file), str(png)], check=True, capture_output=True)
            out = subprocess.run(["tesseract", f"{png}.png", "-", "-l", "eng", "--psm", "1"],
                                 check=True, capture_output=True, text=True)
            out_pages.append(out.stdout.replace("\f", ""))
    return out_pages


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__.splitlines()[2].strip())
    for i, t in enumerate(ocr(Path(sys.argv[1])), 1):
        print(f"=== page {i} ===\n{t.rstrip()}\n")
