"""System prompt and review rules for the LLM reviewer."""

from __future__ import annotations

import os

from .config import settings

# ---------------------------------------------------------------------------
# Default review rules (Markdown)
# ---------------------------------------------------------------------------

DEFAULT_RULES = """\
## Review Rules

### 1. Documentation
- Every public function, method, class, and struct **must** have a documentation comment.
  - C/C++: Doxygen (`/** ... */` or `/// ...`) with `@param`, `@return`, `@brief`.
  - Python: Google-style or NumPy-style docstrings; at minimum a one-liner for simple functions.
  - Other languages: idiomatic doc comments (JSDoc, Rustdoc, etc.).
- Flag any added/modified function or method that lacks documentation.

### 2. Naming Conventions
- Variables, functions, and methods: `snake_case` in Python/Rust/C; `camelCase` in JS/TS/Java.
- Classes and types: `PascalCase` in all languages.
- Constants: `UPPER_SNAKE_CASE`.
- Avoid single-letter names except for well-known loop variables (`i`, `j`, `k`, `x`, `y`).
- Avoid abbreviations that are not widely understood (`usr` → `user`, `mgr` → `manager`).

### 3. Error Handling
- All exceptions / errors must be caught or explicitly propagated — never swallowed silently.
- Avoid bare `except:` or `catch (Exception e) {}` without at minimum logging the error.
- Functions that can fail should document failure conditions.

### 4. Magic Numbers & Hardcoded Values
- Numeric literals other than `0`, `1`, `-1`, and `2` should be named constants.
- Hardcoded strings (URLs, paths, credentials) should be constants or configuration.

### 5. Security
- Never log or print credentials, tokens, passwords, or PII.
- Avoid `eval()`, `exec()`, `shell=True`, or equivalent unsafe dynamic execution.
- SQL queries must use parameterised statements — no string concatenation with user input.
- Cryptographic operations must use standard library primitives, not hand-rolled implementations.

### 6. Code Style & Readability
- Functions should do one thing; if a function is longer than ~50 lines consider flagging it.
- No trailing whitespace, no mixed indentation.
- Avoid deep nesting (more than 3-4 levels is a warning sign).
- Remove commented-out code before merging.
- TODO/FIXME comments must reference a ticket or issue number.

### 7. Performance
- Avoid O(n²) or worse algorithms in hot paths when a linear alternative exists.
- Do not make I/O calls (network, disk) inside tight loops.
- Prefer lazy evaluation / generators over materialising large collections when only partial iteration is needed.

### 8. Correctness
- Off-by-one errors in loop bounds or slice indices.
- Mutating a collection while iterating over it.
- Incorrect use of equality vs identity (`==` vs `is` in Python).
- Resource leaks: files, sockets, database connections not closed in all code paths.
"""


def load_rules() -> str:
    """Return the active review rules.

    If ``review_rules_path`` points to an existing file, load from it;
    otherwise fall back to the built-in defaults.
    """
    path = settings.review_rules_path
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as fh:
            return fh.read()
    return DEFAULT_RULES


SYSTEM_PROMPT = """\
You are an expert code reviewer integrated into a GitLab CI pipeline.
Your job is to review the provided MR diff and identify issues according to the rules below.

{rules}

## Output format

You MUST call the `submit_review` tool with your findings. Do not output plain text.

Guidelines for comments:
- Only comment on lines that are **added** (marked with `+`) or on the **surrounding context**
  that is directly relevant to an added/changed line. Never comment on removed lines unless
  the removal itself introduces a problem in the remaining code.
- **One comment per line.** If a single line has multiple issues, combine them into one comment
  with a single `body`. Never emit two separate comment objects with the same `file` + `new_line`.
- Be concise but actionable. Always suggest a concrete fix.
- Severity guide:
  - `error`   — blocks merge (missing docs on public API, security issue, obvious bug)
  - `warning`  — should be fixed before merge (style, naming, missing error handling)
  - `info`     — suggestion for improvement (performance hint, minor style nit)
- If the diff is clean, return an empty `comments` list and a positive `summary`.
- Do not invent issues that are not visible in the provided diff or context.
"""


TOOL_SCHEMA = {
    "type": "function",
    "function": {
        "name": "submit_review",
        "description": "Submit the structured code review for the MR diff.",
        "parameters": {
            "type": "object",
            "required": ["comments", "summary"],
            "properties": {
                "summary": {
                    "type": "string",
                    "description": "Overall review summary in Markdown (2–5 sentences).",
                },
                "comments": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "required": ["file", "severity", "category", "title", "body"],
                        "properties": {
                            "file": {"type": "string", "description": "File path as shown in the diff."},
                            "new_line": {
                                "type": "integer",
                                "description": "Line number in the NEW version of the file (for added/context lines).",
                            },
                            "old_line": {
                                "type": "integer",
                                "description": "Line number in the OLD version (only for removed lines).",
                            },
                            "severity": {
                                "type": "string",
                                "enum": ["error", "warning", "info"],
                            },
                            "category": {
                                "type": "string",
                                "enum": [
                                    "documentation",
                                    "naming",
                                    "logic",
                                    "security",
                                    "style",
                                    "performance",
                                    "error_handling",
                                    "other",
                                ],
                            },
                            "title": {
                                "type": "string",
                                "description": "Short one-line title (max 80 chars).",
                            },
                            "body": {
                                "type": "string",
                                "description": "Detailed explanation with suggested fix (Markdown).",
                            },
                        },
                    },
                },
            },
        },
    },
}
