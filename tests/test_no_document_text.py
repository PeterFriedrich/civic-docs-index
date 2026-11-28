"""Document text stays out of this public repo (docs/DECISIONS.md, 2026-11-16 layout row).

Extracted text and PDFs live in the private repo cloned at data/raw/private/.
Titles, ids and report numbers may be tracked here; document bodies may not.
A leak would arrive as a tracked file under data/ or output/ (a `git add -f`, or
a .gitignore line removed), so these check the index and the ignore rules, not
file contents.
"""
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ALLOWED = {"data/DATA.md", "data/raw/.gitkeep", "data/processed/.gitkeep", "output/.gitkeep"}


def _git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True)


def test_no_tracked_data_or_output_files_besides_placeholders():
    tracked = set(_git("ls-files", "data/", "output/").stdout.split())
    assert tracked, "git ls-files returned nothing: not a git checkout?"
    assert tracked - ALLOWED == set()


def test_private_text_and_pdfs_are_gitignored():
    for path in ("data/raw/private/text/1.txt", "data/raw/private/pdfs/1.pdf",
                 "data/raw/private/manifest.csv", "output/download_page.html"):
        assert _git("check-ignore", "-q", path).returncode == 0, f"{path} is not ignored"
