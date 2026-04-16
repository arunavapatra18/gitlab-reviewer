"""FastAPI application entry point."""

from __future__ import annotations

import hashlib
import hmac
import logging
import sys
from contextlib import asynccontextmanager
from typing import Any

import uvicorn
from fastapi import BackgroundTasks, FastAPI, Header, HTTPException, Request, status
from fastapi.responses import JSONResponse

from .config import settings
from .models import MRWebhookPayload
from .webhook_handler import handle_mr_event

# ---------------------------------------------------------------------------
# Logging setup
# ---------------------------------------------------------------------------

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s — %(message)s",
    stream=sys.stdout,
)
logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# App factory
# ---------------------------------------------------------------------------


@asynccontextmanager
async def lifespan(app: FastAPI):  # type: ignore[type-arg]
    logger.info("gitlab-reviewer starting (model=%s)", settings.openai_model)
    yield
    logger.info("gitlab-reviewer shutting down")


app = FastAPI(
    title="GitLab MR Reviewer",
    description="Automated MR code review powered by Claude",
    version="0.1.0",
    lifespan=lifespan,
)


# ---------------------------------------------------------------------------
# Webhook signature validation
# ---------------------------------------------------------------------------


def _verify_webhook_token(x_gitlab_token: str | None) -> None:
    """Validate the GitLab webhook secret token (if configured)."""
    secret = settings.webhook_secret
    if not secret:
        return  # no secret configured → skip validation

    if not x_gitlab_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing X-Gitlab-Token header",
        )
    # GitLab sends the raw secret as a plain token (not an HMAC signature)
    if not hmac.compare_digest(x_gitlab_token, secret):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid webhook token",
        )


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@app.get("/health", tags=["ops"])
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/webhook/gitlab", tags=["webhook"])
async def gitlab_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    x_gitlab_token: str | None = Header(default=None, alias="X-Gitlab-Token"),
    x_gitlab_event: str | None = Header(default=None, alias="X-Gitlab-Event"),
) -> JSONResponse:
    """
    Receive GitLab system or project webhooks.

    GitLab sends the event type in the ``X-Gitlab-Event`` header.
    We only care about ``Merge Request Hook`` events; everything else is
    acknowledged (200) but ignored.
    """
    _verify_webhook_token(x_gitlab_token)

    if x_gitlab_event != "Merge Request Hook":
        logger.debug("Ignoring event type: %s", x_gitlab_event)
        return JSONResponse({"accepted": False, "reason": "event_type_ignored"})

    body: dict[str, Any] = await request.json()
    logger.debug("Received webhook payload: object_kind=%s", body.get("object_kind"))

    try:
        payload = MRWebhookPayload.model_validate(body)
    except Exception as exc:
        logger.error("Failed to parse webhook payload: %s", exc)
        raise HTTPException(
            status_code=422,
            detail=f"Invalid payload: {exc}",
        )

    # Kick off the review pipeline in the background so we reply to GitLab fast
    background_tasks.add_task(handle_mr_event, payload)

    return JSONResponse(
        {"accepted": True, "mr_iid": payload.object_attributes.iid},
        status_code=status.HTTP_202_ACCEPTED,
    )


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------


def run() -> None:
    uvicorn.run(
        "gitlab_reviewer.main:app",
        host="0.0.0.0",
        port=8000,
        reload=False,
        log_level="info",
    )


if __name__ == "__main__":
    run()
