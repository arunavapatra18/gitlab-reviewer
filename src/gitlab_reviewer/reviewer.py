"""LLM-powered review orchestration."""

from __future__ import annotations

import json
import logging
from typing import Any

import openai

from .config import settings
from .diff_parser import FileDiff, format_diff_for_prompt
from .models import ReviewCategory, ReviewComment, ReviewResult, Severity
from .prompts import SYSTEM_PROMPT, TOOL_SCHEMA, load_rules

logger = logging.getLogger(__name__)

_MAX_PROMPT_CHARS = 120_000  # stay well within GPT-4o's 128k token context window

# Severity ordering — lower index = higher priority (kept when deduplicating)
_SEVERITY_RANK: dict[Severity, int] = {
    Severity.error: 0,
    Severity.warning: 1,
    Severity.info: 2,
}


def _deduplicate(comments: list[ReviewComment]) -> list[ReviewComment]:
    """
    Ensure at most one comment per (file, line) position.

    When the model emits multiple comments for the same line, keep the one
    with the highest severity and merge the bodies of the others into it so
    no information is lost.
    """
    # Group by position key
    groups: dict[tuple, list[ReviewComment]] = {}
    for c in comments:
        key = (c.file, c.new_line, c.old_line)
        groups.setdefault(key, []).append(c)

    result: list[ReviewComment] = []
    for group in groups.values():
        if len(group) == 1:
            result.append(group[0])
            continue

        # Sort by severity so index-0 is the most important
        group.sort(key=lambda c: _SEVERITY_RANK[c.severity])
        primary = group[0]

        if len(group) > 1:
            # Append the extra issue bodies under a divider
            extras = "\n\n---\n\n".join(
                f"**{c.category.value.title()} ({c.severity.value})** — {c.title}\n\n{c.body}"
                for c in group[1:]
            )
            merged_body = f"{primary.body}\n\n---\n\n{extras}"
            primary = primary.model_copy(update={"body": merged_body})

        result.append(primary)

    # Preserve original order (stable by first occurrence of each key)
    order: dict[tuple, int] = {}
    for i, c in enumerate(comments):
        key = (c.file, c.new_line, c.old_line)
        if key not in order:
            order[key] = i
    result.sort(key=lambda c: order[(c.file, c.new_line, c.old_line)])
    return result


class Reviewer:
    """Sends MR diffs to an OpenAI model and returns structured review comments."""

    def __init__(self) -> None:
        self._client = openai.AsyncOpenAI(api_key=settings.openai_api_key)

    async def review(
        self,
        file_diffs: list[FileDiff],
        mr_title: str = "",
        mr_description: str = "",
    ) -> ReviewResult:
        """
        Review the given file diffs and return a ReviewResult.

        Parameters
        ----------
        file_diffs:
            Parsed diff objects (only files with actual changes).
        mr_title:
            MR title (for context).
        mr_description:
            MR description (for context).
        """
        if not file_diffs:
            return ReviewResult(summary="No reviewable changes found.", had_issues=False)

        prompt = self._build_prompt(file_diffs, mr_title, mr_description)
        logger.debug("Sending %d chars to OpenAI", len(prompt))

        system = SYSTEM_PROMPT.format(rules=load_rules())

        response = await self._client.chat.completions.create(
            model=settings.openai_model,
            max_tokens=4096,
            tools=[TOOL_SCHEMA],  # type: ignore[list-item]
            tool_choice={"type": "function", "function": {"name": "submit_review"}},
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
        )

        return self._parse_response(response)

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _build_prompt(
        self,
        file_diffs: list[FileDiff],
        mr_title: str,
        mr_description: str,
    ) -> str:
        parts: list[str] = []

        if mr_title:
            parts.append(f"## MR Title\n{mr_title}\n")
        if mr_description:
            parts.append(f"## MR Description\n{mr_description}\n")

        parts.append("## Diff\n")
        total_chars = sum(len(p) for p in parts)

        for fd in file_diffs:
            block = format_diff_for_prompt(fd)
            if total_chars + len(block) > _MAX_PROMPT_CHARS:
                parts.append(
                    f"\n### File: {fd.new_path}\n"
                    "*(skipped — prompt size limit reached)*\n"
                )
                logger.warning("Skipping file %s due to prompt size limit", fd.new_path)
                break
            parts.append(block)
            total_chars += len(block)

        return "\n".join(parts)

    def _parse_response(self, response: Any) -> ReviewResult:
        message = response.choices[0].message

        if message.tool_calls:
            tool_call = message.tool_calls[0]
            try:
                # OpenAI returns the arguments as a JSON string, unlike Anthropic's dict
                data: dict[str, Any] = json.loads(tool_call.function.arguments)
            except json.JSONDecodeError as exc:
                logger.error("Failed to parse tool call arguments: %s", exc)
                return ReviewResult(summary="Review could not be parsed.", had_issues=False)

            raw_comments: list[ReviewComment] = []
            for c in data.get("comments", []):
                try:
                    raw_comments.append(
                        ReviewComment(
                            file=c["file"],
                            new_line=c.get("new_line"),
                            old_line=c.get("old_line"),
                            severity=Severity(c["severity"]),
                            category=ReviewCategory(c["category"]),
                            title=c["title"],
                            body=c["body"],
                        )
                    )
                except Exception as exc:
                    logger.warning("Skipping malformed comment: %s — %s", c, exc)

            comments = _deduplicate(raw_comments)
            if len(comments) < len(raw_comments):
                logger.info(
                    "Deduplicated %d → %d comment(s)",
                    len(raw_comments),
                    len(comments),
                )

            summary: str = data.get("summary", "Review complete.")
            return ReviewResult(
                comments=comments,
                summary=summary,
                had_issues=len(comments) > 0,
            )

        # Model didn't call the tool — return whatever text it produced
        text = message.content or ""
        logger.warning("Model did not call submit_review; raw text: %s", text[:300])
        return ReviewResult(summary=text or "Review could not be parsed.", had_issues=False)
