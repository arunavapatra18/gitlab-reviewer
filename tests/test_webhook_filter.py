"""Tests for the MR event filter (_should_review)."""

from gitlab_reviewer.models import MRAction, MRWebhookAttrs, MRWebhookLastCommit
from gitlab_reviewer.webhook_handler import _should_review


def _attrs(**kwargs) -> MRWebhookAttrs:
    defaults = dict(
        id=1,
        iid=1,
        title="Test MR",
        state="opened",
        source_branch="feature",
        target_branch="main",
        last_commit=MRWebhookLastCommit(id="abc123"),
        work_in_progress=False,
        draft=False,
        oldrev=None,
    )
    defaults.update(kwargs)
    return MRWebhookAttrs(**defaults)


# --- should review ---

def test_open_action_triggers_review():
    ok, reason = _should_review(_attrs(action=MRAction.open))
    assert ok
    assert "opened" in reason


def test_update_with_oldrev_triggers_review():
    ok, reason = _should_review(_attrs(action=MRAction.update, oldrev="deadbeef"))
    assert ok
    assert "deadbeef" in reason


# --- should NOT review ---

def test_update_without_oldrev_skipped():
    """Metadata change (label, assignee, comment posted) — no oldrev."""
    ok, reason = _should_review(_attrs(action=MRAction.update, oldrev=None))
    assert not ok
    assert "metadata" in reason


def test_reopen_skipped():
    ok, _ = _should_review(_attrs(action=MRAction.reopen))
    assert not ok


def test_merge_skipped():
    ok, _ = _should_review(_attrs(action=MRAction.merge))
    assert not ok


def test_close_skipped():
    ok, _ = _should_review(_attrs(action=MRAction.close))
    assert not ok


def test_approved_skipped():
    ok, _ = _should_review(_attrs(action=MRAction.approved))
    assert not ok


def test_no_action_skipped():
    ok, _ = _should_review(_attrs(action=None))
    assert not ok
