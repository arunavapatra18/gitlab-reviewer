"""Async GitLab REST API client."""

from __future__ import annotations

import logging
import urllib.parse
from typing import Any

import httpx

from .config import settings

logger = logging.getLogger(__name__)

_TIMEOUT = httpx.Timeout(30.0)


class GitLabClient:
    """Thin async wrapper around the GitLab REST API v4."""

    def __init__(self) -> None:
        self._base = settings.gitlab_url.rstrip("/") + "/api/v4"
        self._headers = {
            "PRIVATE-TOKEN": settings.gitlab_token,
            "Content-Type": "application/json",
        }
        self._client = httpx.AsyncClient(
            headers=self._headers,
            timeout=_TIMEOUT,
            follow_redirects=True,
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    # ------------------------------------------------------------------
    # MR info
    # ------------------------------------------------------------------

    async def get_mr(self, project_id: int, mr_iid: int) -> dict[str, Any]:
        url = f"{self._base}/projects/{project_id}/merge_requests/{mr_iid}"
        resp = await self._client.get(url)
        resp.raise_for_status()
        return resp.json()

    async def get_mr_changes(self, project_id: int, mr_iid: int) -> list[dict[str, Any]]:
        """Return the list of file change dicts (includes ``diff`` field)."""
        url = f"{self._base}/projects/{project_id}/merge_requests/{mr_iid}/diffs"
        changes: list[dict] = []
        page = 1
        while True:
            resp = await self._client.get(url, params={"page": page, "per_page": 100})
            resp.raise_for_status()
            batch = resp.json()
            if not batch:
                break
            changes.extend(batch)
            if len(batch) < 100:
                break
            page += 1
        return changes

    # ------------------------------------------------------------------
    # File content (for context)
    # ------------------------------------------------------------------

    async def get_file_content(
        self, project_id: int, file_path: str, ref: str
    ) -> str | None:
        """Return the raw content of a file at a given ref, or None on error."""
        encoded = urllib.parse.quote(file_path, safe="")
        url = f"{self._base}/projects/{project_id}/repository/files/{encoded}/raw"
        resp = await self._client.get(url, params={"ref": ref})
        if resp.status_code == 404:
            return None
        resp.raise_for_status()
        return resp.text

    # ------------------------------------------------------------------
    # Discussions (comments)
    # ------------------------------------------------------------------

    async def list_mr_discussions(
        self, project_id: int, mr_iid: int
    ) -> list[dict[str, Any]]:
        url = f"{self._base}/projects/{project_id}/merge_requests/{mr_iid}/discussions"
        discussions: list[dict] = []
        page = 1
        while True:
            resp = await self._client.get(url, params={"page": page, "per_page": 100})
            resp.raise_for_status()
            batch = resp.json()
            if not batch:
                break
            discussions.extend(batch)
            if len(batch) < 100:
                break
            page += 1
        return discussions

    async def create_mr_discussion(
        self,
        project_id: int,
        mr_iid: int,
        body: str,
        position: dict[str, Any],
    ) -> dict[str, Any]:
        """Create an inline diff discussion at the given position.

        Raises ``httpx.HTTPStatusError`` on failure so the caller can decide
        whether to skip or retry — no silent fallback to plain notes.
        """
        url = f"{self._base}/projects/{project_id}/merge_requests/{mr_iid}/discussions"
        resp = await self._client.post(url, json={"body": body, "position": position})
        resp.raise_for_status()
        return resp.json()

    async def resolve_discussion(
        self,
        project_id: int,
        mr_iid: int,
        discussion_id: str,
        resolved: bool = True,
    ) -> None:
        url = (
            f"{self._base}/projects/{project_id}/merge_requests/{mr_iid}"
            f"/discussions/{discussion_id}"
        )
        resp = await self._client.put(url, json={"resolved": resolved})
        if resp.status_code not in (200, 204):
            logger.warning("Could not resolve discussion %s: %s", discussion_id, resp.text)

    async def add_note_to_discussion(
        self,
        project_id: int,
        mr_iid: int,
        discussion_id: str,
        body: str,
    ) -> dict[str, Any]:
        url = (
            f"{self._base}/projects/{project_id}/merge_requests/{mr_iid}"
            f"/discussions/{discussion_id}/notes"
        )
        resp = await self._client.post(url, json={"body": body})
        resp.raise_for_status()
        return resp.json()

    async def create_mr_note(
        self, project_id: int, mr_iid: int, body: str
    ) -> dict[str, Any]:
        """Post a plain (non-inline) note on the MR."""
        url = f"{self._base}/projects/{project_id}/merge_requests/{mr_iid}/notes"
        resp = await self._client.post(url, json={"body": body})
        resp.raise_for_status()
        return resp.json()

    async def delete_mr_note(
        self, project_id: int, mr_iid: int, note_id: int
    ) -> None:
        """Delete a single note from an MR (used to clean up non-resolvable bot notes)."""
        url = f"{self._base}/projects/{project_id}/merge_requests/{mr_iid}/notes/{note_id}"
        resp = await self._client.delete(url)
        if resp.status_code not in (200, 204):
            logger.warning("Could not delete note %d: %s", note_id, resp.text)
