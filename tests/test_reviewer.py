"""Unit tests for reviewer deduplication logic."""

from gitlab_reviewer.models import ReviewCategory, ReviewComment, Severity
from gitlab_reviewer.reviewer import _deduplicate


def _make(file: str, new_line: int, severity: Severity, title: str) -> ReviewComment:
    return ReviewComment(
        file=file,
        new_line=new_line,
        severity=severity,
        category=ReviewCategory.style,
        title=title,
        body=f"Body for: {title}",
    )


def test_no_duplicates_unchanged():
    comments = [
        _make("foo.py", 1, Severity.error, "Issue A"),
        _make("foo.py", 2, Severity.warning, "Issue B"),
    ]
    result = _deduplicate(comments)
    assert len(result) == 2


def test_deduplicates_same_line():
    comments = [
        _make("foo.py", 5, Severity.warning, "Naming issue"),
        _make("foo.py", 5, Severity.info, "Style nit"),
    ]
    result = _deduplicate(comments)
    assert len(result) == 1
    # Should keep the higher severity (warning)
    assert result[0].severity == Severity.warning
    # Should merge the lower severity body into it
    assert "Style nit" in result[0].body


def test_deduplicates_keeps_highest_severity():
    comments = [
        _make("foo.py", 3, Severity.info, "Minor nit"),
        _make("foo.py", 3, Severity.error, "Critical bug"),
        _make("foo.py", 3, Severity.warning, "Should fix"),
    ]
    result = _deduplicate(comments)
    assert len(result) == 1
    assert result[0].severity == Severity.error
    assert result[0].title == "Critical bug"


def test_different_files_not_deduplicated():
    comments = [
        _make("foo.py", 1, Severity.warning, "Issue in foo"),
        _make("bar.py", 1, Severity.warning, "Issue in bar"),
    ]
    result = _deduplicate(comments)
    assert len(result) == 2


def test_preserves_order():
    comments = [
        _make("foo.py", 10, Severity.info, "Last line issue"),
        _make("foo.py", 1, Severity.warning, "First line issue"),
        _make("foo.py", 10, Severity.warning, "Also last line"),  # duplicate
    ]
    result = _deduplicate(comments)
    assert len(result) == 2
    # Original order: line 10 appeared first, then line 1
    assert result[0].new_line == 10
    assert result[1].new_line == 1
