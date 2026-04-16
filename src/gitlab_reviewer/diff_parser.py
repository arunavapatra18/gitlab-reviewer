"""Parse the raw unified diff returned by the GitLab API into structured FileDiff objects."""

from __future__ import annotations

import re
from typing import Iterator

from .models import DiffLine, FileDiff

# Regex for hunk headers:  @@ -old_start[,old_len] +new_start[,new_len] @@
_HUNK_RE = re.compile(r"^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@")


def parse_diff(raw_diff: str) -> Iterator[DiffLine]:
    """
    Yield DiffLine objects from a unified diff string (the ``diff`` field
    returned per file by the GitLab MR diffs API).

    The diff string does NOT include ``--- a/`` / ``+++ b/`` headers — GitLab
    strips those and provides ``old_path`` / ``new_path`` as separate fields.
    """
    old_line = 0
    new_line = 0

    for raw_line in raw_diff.splitlines():
        hunk_match = _HUNK_RE.match(raw_line)
        if hunk_match:
            old_line = int(hunk_match.group(1))
            new_line = int(hunk_match.group(2))
            continue

        if raw_line.startswith("+"):
            yield DiffLine(
                line_type="added",
                old_line=None,
                new_line=new_line,
                content=raw_line[1:],
            )
            new_line += 1

        elif raw_line.startswith("-"):
            yield DiffLine(
                line_type="removed",
                old_line=old_line,
                new_line=None,
                content=raw_line[1:],
            )
            old_line += 1

        elif raw_line.startswith("\\"):
            # "\ No newline at end of file" — skip
            continue

        else:
            # Context line (leading space or blank)
            content = raw_line[1:] if raw_line.startswith(" ") else raw_line
            yield DiffLine(
                line_type="context",
                old_line=old_line,
                new_line=new_line,
                content=content,
            )
            old_line += 1
            new_line += 1


def build_file_diffs(changes: list[dict]) -> list[FileDiff]:
    """
    Convert the raw list of change dicts from GitLab's MR changes endpoint
    into a list of FileDiff objects.

    Each dict in *changes* is expected to have at least:
        old_path, new_path, new_file, deleted_file, renamed_file, diff
    """
    result: list[FileDiff] = []

    for change in changes:
        raw_diff: str = change.get("diff", "")
        if not raw_diff.strip():
            # Binary or empty file — skip
            continue

        lines = list(parse_diff(raw_diff))

        fd = FileDiff(
            old_path=change.get("old_path", ""),
            new_path=change.get("new_path", ""),
            new_file=change.get("new_file", False),
            deleted_file=change.get("deleted_file", False),
            renamed_file=change.get("renamed_file", False),
            lines=lines,
        )
        result.append(fd)

    return result


def format_diff_for_prompt(fd: FileDiff, max_lines: int = 300) -> str:
    """
    Render a FileDiff as a compact annotated block suitable for inclusion in
    an LLM prompt.  Each line is prefixed with its new (or old) line number
    and a diff marker (+/-/ ).
    """
    header = f"### File: {fd.new_path}"
    if fd.new_file:
        header += " [NEW FILE]"
    elif fd.deleted_file:
        header += " [DELETED]"
    elif fd.renamed_file:
        header += f" [RENAMED from {fd.old_path}]"

    lines_out: list[str] = [header, "```"]

    shown = 0
    for dl in fd.lines:
        if shown >= max_lines:
            lines_out.append(f"... ({len(fd.lines) - shown} more lines truncated)")
            break

        if dl.line_type == "added":
            num = f"L{dl.new_line:>4}"
            marker = "+"
        elif dl.line_type == "removed":
            num = f"L{dl.old_line:>4}" if dl.old_line else "     "
            marker = "-"
        else:
            num = f"L{dl.new_line:>4}" if dl.new_line else "     "
            marker = " "

        lines_out.append(f"{num} {marker} {dl.content}")
        shown += 1

    lines_out.append("```")
    return "\n".join(lines_out)
