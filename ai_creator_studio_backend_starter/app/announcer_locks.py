"""Owner-set "AI lock" per announcer (2027-01-03, Justin's definition).

An announcer the owner locks here can no longer be used by AI or automatic pipelines (NEXUS automatic lip-sync orders and
whatever else picks an announcer by itself). The owner, and anyone choosing an announcer by hand on the studio page, can
still use it. This is separate from the manifest's ``locked`` flag (site/assets/announcers/announcers.json), which makes a
card unselectable for everyone, the owner included.

Storage: one row per locked announcer in the server's own SQLite database (the Render disk), so the switch persists for
every visitor and every machine without a redeploy. Reading the list is public (announcer ids only, nothing personal), so
the home-PC agent and NEXUS can check it without a user token. Changing it requires the platform-operator role
(OPS_ADMIN_USER_IDS), i.e. the owner's own token from the site's engine panel.

The routes stay out of the published OpenAPI contract (include_in_schema=False) until the owner accepts the feature.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict

from app import config
from app.assets import store
from app.assets.routes import current_user

router = APIRouter(tags=["announcers"])
ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,80}$")


class LockIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ai_locked: bool


def _init(db) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS announcer_ai_locks (
        announcer_id TEXT PRIMARY KEY, locked_by TEXT NOT NULL, locked_at TEXT NOT NULL)""")


def locked_ids() -> list[str]:
    with store._connect() as db:
        _init(db)
        return [r["announcer_id"] for r in db.execute("SELECT announcer_id FROM announcer_ai_locks ORDER BY announcer_id")]


def _is_owner(user_id: str) -> bool:
    return user_id in config.OPS_ADMIN_USER_IDS


@router.get("/v1/announcers/ai-locks", include_in_schema=False)
async def list_ai_locks():
    """Public: the ids of announcers that AI / automatic pipelines must not use."""
    return {"ai_locked": locked_ids()}


@router.get("/v1/announcers/ai-locks/me", include_in_schema=False)
async def my_ai_lock_rights(user_id: str = Depends(current_user)):
    """Whether the caller may switch AI locks (the page shows the switch only then)."""
    return {"can_edit": _is_owner(user_id)}


@router.put("/v1/announcers/{announcer_id}/ai-lock", include_in_schema=False)
async def set_ai_lock(announcer_id: str, body: LockIn, user_id: str = Depends(current_user)):
    """Owner only: lock (or unlock) one announcer for AI use."""
    if not _is_owner(user_id):
        raise HTTPException(status_code=403, detail="Only the owner can change AI locks")
    if not ID_RE.fullmatch(announcer_id):
        raise HTTPException(status_code=422, detail="announcer id is invalid")
    with store._connect() as db:
        _init(db)
        if body.ai_locked:
            db.execute("INSERT OR REPLACE INTO announcer_ai_locks (announcer_id, locked_by, locked_at) VALUES (?, ?, ?)",
                       (announcer_id, user_id, datetime.now(timezone.utc).isoformat(timespec="seconds")))
        else:
            db.execute("DELETE FROM announcer_ai_locks WHERE announcer_id=?", (announcer_id,))
    return {"announcer_id": announcer_id, "ai_locked": body.ai_locked}
