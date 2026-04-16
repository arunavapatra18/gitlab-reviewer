"""Pydantic models for GitLab webhooks and internal review structures."""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# GitLab webhook payloads (subset of fields we actually use)
# ---------------------------------------------------------------------------


class MRAction(str, Enum):
    open = "open"
    update = "update"
    reopen = "reopen"
    merge = "merge"
    close = "close"
    approved = "approved"
    unapproved = "unapproved"


class MRWebhookUser(BaseModel):
    id: int
    name: str
    username: str


class MRWebhookProject(BaseModel):
    id: int
    name: str
    path_with_namespace: str
    web_url: str


class MRWebhookLastCommit(BaseModel):
    id: str  # SHA


class MRWebhookAttrs(BaseModel):
    id: int
    iid: int
    title: str
    state: str
    action: MRAction | None = None
    source_branch: str
    target_branch: str
    last_commit: MRWebhookLastCommit
    work_in_progress: bool = False
    draft: bool = False
    # Only present when a new commit is pushed to the MR branch.
    # Absent for every other update (label, assignee, comment, etc.).
    oldrev: str | None = None


class MRWebhookPayload(BaseModel):
    object_kind: str
    event_type: str
    user: MRWebhookUser
    project: MRWebhookProject
    object_attributes: MRWebhookAttrs

    # Extra fields GitLab sends; we don't need them but mustn't reject the payload
    model_config = {"extra": "ignore"}


# ---------------------------------------------------------------------------
# Diff / context structures (parsed from GitLab API responses)
# ---------------------------------------------------------------------------


class DiffLine(BaseModel):
    """A single line from a unified diff hunk."""

    line_type: str  # "added", "removed", "context"
    old_line: int | None = None
    new_line: int | None = None
    content: str  # text without leading +/-/space


class FileDiff(BaseModel):
    """All diff hunks for a single file in the MR."""

    old_path: str
    new_path: str
    new_file: bool = False
    deleted_file: bool = False
    renamed_file: bool = False
    lines: list[DiffLine] = Field(default_factory=list)
    context_before: dict[int, str] = Field(
        default_factory=dict,
        description="Map of new_line → content for context lines before first hunk",
    )
    context_after: dict[int, str] = Field(
        default_factory=dict,
        description="Map of new_line → content for context lines after last hunk",
    )


# ---------------------------------------------------------------------------
# Review output structures (what Claude returns)
# ---------------------------------------------------------------------------


class Severity(str, Enum):
    error = "error"      # must fix
    warning = "warning"  # should fix
    info = "info"        # nice to have / suggestion


class ReviewCategory(str, Enum):
    documentation = "documentation"
    naming = "naming"
    logic = "logic"
    security = "security"
    style = "style"
    performance = "performance"
    error_handling = "error_handling"
    other = "other"


class ReviewComment(BaseModel):
    """A single inline review comment produced by the LLM."""

    file: str
    new_line: int | None = Field(None, description="Line number in the new version of the file")
    old_line: int | None = Field(None, description="Line number in the old version (for removed lines)")
    severity: Severity
    category: ReviewCategory
    title: str = Field(description="Short one-line title for the issue")
    body: str = Field(description="Detailed explanation and suggested fix")


class ReviewResult(BaseModel):
    """Full review output for one MR commit."""

    comments: list[ReviewComment] = Field(default_factory=list)
    summary: str = Field(description="Overall MR review summary (markdown)")
    had_issues: bool = Field(default=False)
