"""Core pipeline: receive a parsed webhook payload → review → post comments."""

from __future__ import annotations

import logging

from .comment_manager import CommentManager
from .config import settings
from .diff_parser import build_file_diffs
from .gitlab_client import GitLabClient
from .models import MRWebhookAttrs, MRWebhookPayload
from .reviewer import Reviewer

logger = logging.getLogger(__name__)

def _should_review(attrs: "MRWebhookAttrs") -> tuple[bool, str]:
    """
    Return (should_review, reason) for a given set of MR attributes.

    We only trigger a review on two events:
      1. MR creation          — action == "open"
      2. New commit pushed    — action == "update" AND oldrev is present

    Every other update (label change, assignee, comment posted, approved, etc.)
    does NOT carry an oldrev and is ignored.
    """
    action = attrs.action.value if attrs.action else ""

    if action == "open":
        return True, "MR opened"

    if action == "update":
        if attrs.oldrev:
            return True, f"new commit pushed (oldrev={attrs.oldrev[:8]})"
        return False, "update without new commit (metadata change)"

    return False, f"action '{action}' is not reviewable"


async def handle_mr_event(payload: MRWebhookPayload) -> None:
    """
    Full review pipeline for a single MR event.

    This is called as a FastAPI background task so errors here do NOT affect
    the 200 OK response already sent back to GitLab.
    """
    attrs = payload.object_attributes
    should_review, reason = _should_review(attrs)

    if not should_review:
        logger.info("Skipping MR !%d — %s", attrs.iid, reason)
        return

    if attrs.work_in_progress or attrs.draft:
        logger.info("Skipping draft/WIP MR !%d — draft/WIP", attrs.iid)
        return

    project_id = payload.project.id
    mr_iid = attrs.iid

    logger.info(
        "Reviewing MR !%d ('%s') on project %d [%s]",
        mr_iid,
        attrs.title,
        project_id,
        reason,
    )

    gl = GitLabClient()
    try:
        await _run_review(gl, project_id, mr_iid, attrs.title)
    finally:
        await gl.aclose()


async def _run_review(
    gl: GitLabClient,
    project_id: int,
    mr_iid: int,
    mr_title: str,
) -> None:
    # 1. Fetch MR details (we need diff_refs for inline comment positions)
    mr_details = await gl.get_mr(project_id, mr_iid)
    mr_description: str = mr_details.get("description", "") or ""

    # 2. Fetch the diff
    changes = await gl.get_mr_changes(project_id, mr_iid)
    logger.debug("Fetched %d changed files", len(changes))

    # 3. Filter out files that are too large
    max_bytes = settings.max_file_size_kb * 1024
    filtered = [
        c for c in changes
        if len((c.get("diff") or "").encode()) <= max_bytes
    ]
    skipped = len(changes) - len(filtered)
    if skipped:
        logger.warning("Skipped %d file(s) exceeding size limit", skipped)

    # 4. Parse diffs
    file_diffs = build_file_diffs(filtered)
    if not file_diffs:
        logger.info("No reviewable diffs found for MR !%d", mr_iid)
        return

    # 5. LLM review
    reviewer = Reviewer()
    result = await reviewer.review(
        file_diffs=file_diffs,
        mr_title=mr_title,
        mr_description=mr_description,
    )
    logger.info(
        "Review complete: %d comment(s), had_issues=%s",
        len(result.comments),
        result.had_issues,
    )

    # 6. Post comments (resolves old bot threads first)
    manager = CommentManager(gl)
    await manager.apply_review(project_id, mr_iid, mr_details, result)
