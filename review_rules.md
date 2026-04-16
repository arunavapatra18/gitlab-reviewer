# Custom Review Rules

This file overrides the built-in review rules when present.
Edit this file to tailor the review to your team's conventions.

## Documentation
- Every public function, method, class, and struct **must** have a documentation comment.
  - C/C++: Doxygen (`/** ... */` or `/// ...`) with `@param`, `@return`, `@brief`.
  - Python: Google-style or NumPy-style docstrings.
  - JavaScript/TypeScript: JSDoc (`/** @param ... @returns ... */`).

## Naming Conventions
- Variables and functions: `snake_case` (Python/C), `camelCase` (JS/TS/Java).
- Classes: `PascalCase` in all languages.
- Constants: `UPPER_SNAKE_CASE`.
- Avoid single-letter names except loop counters (`i`, `j`, `k`).

## Error Handling
- Never swallow exceptions silently.
- Bare `except:` or empty `catch` blocks must at minimum log the error.

## Magic Numbers
- Numeric literals other than `0` and `1` must be named constants.

## Security
- Never log credentials, tokens, or PII.
- Avoid `eval()`, `exec()`, `shell=True`, or string-concatenated SQL.

## Style
- No trailing whitespace.
- Remove commented-out code before merging.
- TODO/FIXME must reference an issue number.