"""Layout around archived items (tools/todo_archive.py, T-24).

Both TODO.md layouts are live: items packed line after line, and items with a
blank line between them (tax-viz). Closing an item must leave exactly one blank
line wherever there was one, in either layout.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import todo_archive  # noqa: E402


def _archive(tmp_path, monkeypatch, work):
    (tmp_path / "docs").mkdir()
    todo = tmp_path / "TODO.md"
    todo.write_text(f"# TODO\n\n## Open work\n\n{work}\n## Done\n", encoding="utf-8")
    monkeypatch.setattr(todo_archive, "TODO", todo)
    monkeypatch.setattr(todo_archive, "ARCHIVE", tmp_path / "docs" / "TODO_archive.md")
    assert todo_archive.main() == 0
    text = todo.read_text(encoding="utf-8")
    return text[text.index("## Open work"):text.index("## Done")]


def test_closing_the_last_item_of_a_group_keeps_the_blank_before_the_next_heading(
        tmp_path, monkeypatch):
    body = _archive(tmp_path, monkeypatch,
                    "### A\n\n- [ ] keep a\n- [x] close a\n\n### B\n\n- [ ] keep b\n")
    assert "- [ ] keep a\n\n### B\n" in body


def test_closing_a_blank_separated_item_leaves_one_blank_not_two(tmp_path, monkeypatch):
    body = _archive(tmp_path, monkeypatch,
                    "### A\n\n- [ ] one\n\n- [x] two\n  detail\n\n- [ ] three\n\n"
                    "- [x] last\n\n### B\n\n- [ ] keep b\n")
    assert "- [ ] one\n\n- [ ] three\n\n### B\n" in body
