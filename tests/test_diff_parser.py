"""Unit tests for the diff parser."""

import pytest

from gitlab_reviewer.diff_parser import build_file_diffs, format_diff_for_prompt, parse_diff
from gitlab_reviewer.models import FileDiff


SAMPLE_DIFF = """\
@@ -1,5 +1,7 @@
 def greet(name):
-    print("Hello " + name)
+    \"\"\"Say hello.\"\"\"
+    if not name:
+        raise ValueError("name must not be empty")
+    print(f"Hello {name}")

 greet("World")
"""


def test_parse_diff_counts():
    lines = list(parse_diff(SAMPLE_DIFF))
    added = [l for l in lines if l.line_type == "added"]
    removed = [l for l in lines if l.line_type == "removed"]
    context = [l for l in lines if l.line_type == "context"]

    assert len(added) == 4
    assert len(removed) == 1
    assert len(context) >= 2  # at least the blank line and greet() call


def test_parse_diff_line_numbers():
    lines = list(parse_diff(SAMPLE_DIFF))
    added = [l for l in lines if l.line_type == "added"]
    # First added line should be new_line=2 (the docstring replaces old line 2)
    assert added[0].new_line == 2
    assert added[0].old_line is None

    removed = [l for l in lines if l.line_type == "removed"]
    assert removed[0].old_line == 2
    assert removed[0].new_line is None


def test_build_file_diffs():
    changes = [
        {
            "old_path": "foo.py",
            "new_path": "foo.py",
            "new_file": False,
            "deleted_file": False,
            "renamed_file": False,
            "diff": SAMPLE_DIFF,
        }
    ]
    diffs = build_file_diffs(changes)
    assert len(diffs) == 1
    assert diffs[0].new_path == "foo.py"
    assert len(diffs[0].lines) > 0


def test_build_file_diffs_skips_empty():
    changes = [
        {
            "old_path": "binary.bin",
            "new_path": "binary.bin",
            "new_file": False,
            "deleted_file": False,
            "renamed_file": False,
            "diff": "",
        }
    ]
    diffs = build_file_diffs(changes)
    assert diffs == []


def test_format_diff_for_prompt():
    fd = FileDiff(
        old_path="foo.py",
        new_path="foo.py",
        lines=list(parse_diff(SAMPLE_DIFF)),
    )
    rendered = format_diff_for_prompt(fd)
    assert "### File: foo.py" in rendered
    assert "```" in rendered
    # Added lines should have "+" marker
    assert "+" in rendered
    # Removed lines should have "-" marker
    assert "-" in rendered


def test_format_diff_new_file_label():
    fd = FileDiff(old_path="", new_path="new_module.py", new_file=True, lines=[])
    rendered = format_diff_for_prompt(fd)
    assert "[NEW FILE]" in rendered
