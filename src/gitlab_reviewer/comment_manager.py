"""Manage MR discussions: post inline comments and resolve stale bot threads."""

from __future__ import annotations

import logging
from typing import Any

from .config import settings
from .gitlab_client import GitLabClient
from .models import ReviewComment, ReviewResult, Severity

logger = logging.getLogger(__name__)

_SEVERITY_EMOJI = {
    Severity.error: "🔴",
    Severity.warning: "🟡",
    Severity.info: "🔵",
}


def _comment_body(comment: ReviewComment, marker: str) -> str:
    emoji = _SEVERITY_EMOJI.get(comment.severity, "")
    return (
        f"{marker}\n"
        f"{emoji} **[{comment.severity.value.upper()}]** "
        f"**{comment.category.value.title()}** — {comment.title}\n\n"
        f"{comment.body}"
    )


class CommentManager:
    """
    Handles posting and lifecycle of bot inline discussions on a GitLab MR.

    Strategy
    --------
    - Every inline comment contains a hidden HTML marker so we can identify
      bot-owned discussions on subsequent review runs.
    - On a new run we resolve all previous open bot threads, then post fresh ones.
    - Comments whose position GitLab rejects (line outside the diff) are silently
      skipped — no fallback plain notes are posted.
    """

    def __init__(self, client: GitLabClient) -> None:
        self._gl = client
        self._marker = settings.bot_comment_marker

    async def apply_review(
        self,
        project_id: int,
        mr_iid: int,
        mr_details: dict[str, Any],
        result: ReviewResult,
    ) -> None:
        await self._resolve_previous_bot_discussions(project_id, mr_iid)
        await self._post_inline_comments(project_id, mr_iid, mr_details, result)

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    async def _resolve_previous_bot_discussions(
        self, project_id: int, mr_iid: int
    ) -> None:
        """Resolve every open, resolvable bot-owned diff thread."""
        discussions = await self._gl.list_mr_discussions(project_id, mr_iid)
        for disc in discussions:
            notes: list[dict] = disc.get("notes", [])
            if not notes:
                continue
            if self._marker not in notes[0].get("body", ""):
                continue
            if not disc.get("resolvable", False):
                continue
            if disc.get("resolved", False):
                continue
            try:
                await self._gl.resolve_discussion(
                    project_id, mr_iid, disc["id"], resolved=True
                )
                logger.debug("Resolved bot discussion %s", disc["id"])
            except Exception as exc:
                logger.warning("Could not resolve discussion %s: %s", disc["id"], exc)

    async def _post_inline_comments(
        self,
        project_id: int,
        mr_iid: int,
        mr_details: dict[str, Any],
        result: ReviewResult,
    ) -> None:
        diff_refs: dict[str, str] = mr_details.get("diff_refs", {})
        base_sha: str = diff_refs.get("base_sha", "")
        start_sha: str = diff_refs.get("start_sha", "")
        head_sha: str = diff_refs.get("head_sha", "")

        if not base_sha or not head_sha:
            logger.warning("MR !%d has no diff_refs — cannot post inline comments", mr_iid)
            return

        posted = skipped = 0
        for comment in result.comments:
            if comment.new_line is None and comment.old_line is None:
                logger.debug("Skipping comment with no line number: %s", comment.title)
                skipped += 1
                continue

            position = self._build_position(base_sha, start_sha, head_sha, comment)
            body = _comment_body(comment, self._marker)
            try:
                await self._gl.create_mr_discussion(
                    project_id, mr_iid, body, position=position
                )
                posted += 1
            except Exception as exc:
                logger.warning(
                    "Could not post inline comment on %s:%s — %s",
                    comment.file,
                    comment.new_line,
                    exc,
                )
                skipped += 1

        logger.info(
            "Posted %d inline comment(s), skipped %d on MR !%d (project %d)",
            posted,
            skipped,
            mr_iid,
            project_id,
        )

    @staticmethod
    def _build_position(
        base_sha: str,
        start_sha: str,
        head_sha: str,
        comment: ReviewComment,
    ) -> dict[str, Any]:
        pos: dict[str, Any] = {
            "position_type": "text",
            "base_sha": base_sha,
            "start_sha": start_sha,
            "head_sha": head_sha,
            "new_path": comment.file,
            "old_path": comment.file,
        }
        if comment.new_line is not None:
            pos["new_line"] = comment.new_line
        if comment.old_line is not None:
            pos["old_line"] = comment.old_line
        return pos
