"""Server TTS for Video Studio announcer lip-sync: ``POST /v1/tts`` (script -> MP3).

Why: the public static site cannot reach the home-PC MuseTalk worker, so "음성 먼저 듣기 (TTS)"
only worked from the local run_demo.py page. This endpoint runs the same free edge-tts synthesis
on the engine server (Render) instead, so the public page works with the PC off. No API key and
no per-call cost: edge-tts is the open-source client for Microsoft Edge neural voices, already
used by tools/local_musetalk/musetalk_service.py. The script text is sent to that voice service
to be spoken; it is not stored here.

Safety: same bearer token as the other /v1 routes (an open TTS proxy would be abused), a voice
allowlist (the 15 announcer presets in site/assets/announcers/voices.json), clamped rate/pitch,
a 2000-character script cap, and a per-user rate limit (``TTS_RATE_PER_MINUTE``, default 20).
When edge-tts is not installed the endpoint answers 503 TTS_UNAVAILABLE and the page falls back
to the browser's built-in voice for listening only.
"""
from __future__ import annotations

import asyncio
import os
import re
import time
from collections import defaultdict, deque

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field

from app.assets.routes import current_user

router = APIRouter(prefix="/v1/tts", tags=["tts"])

MAX_SCRIPT_CHARS = 2000
MIN_MP3_BYTES = 512
TTS_TIMEOUT_SECONDS = 60
# Keep in sync with VOICE_PRESETS in tools/local_musetalk/musetalk_service.py / voices.json.
VOICE_IDS = {
    "ko-KR-SunHiNeural", "ko-KR-InJoonNeural", "ko-KR-HyunsuMultilingualNeural",
    "en-US-JennyNeural", "en-US-AriaNeural", "en-US-AvaMultilingualNeural",
    "en-US-EmmaMultilingualNeural", "en-US-GuyNeural",
    "en-US-AndrewMultilingualNeural", "en-US-BrianMultilingualNeural",
}
DEFAULT_VOICE = "ko-KR-SunHiNeural"
_RATE = re.compile(r"^([+-]?)(\d{1,3})%$")
_PITCH = re.compile(r"^([+-]?)(\d{1,3})Hz$", re.I)
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u202a-\u202e\u2066-\u2069]")

_recent: dict[str, deque] = defaultdict(deque)


class TtsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    script: str = Field(min_length=1, max_length=MAX_SCRIPT_CHARS)
    voice: str = DEFAULT_VOICE
    rate: str = "+0%"
    pitch: str = "+0Hz"


def _clamp(value: str, pattern: re.Pattern, lo: int, hi: int, suffix: str, field: str) -> str:
    match = pattern.match((value or "").strip())
    if not match:
        raise HTTPException(status_code=422, detail={"code": "TTS_INVALID", "message": f"{field} is not valid: {value!r}"})
    number = int(match.group(2)) * (-1 if match.group(1) == "-" else 1)
    number = max(lo, min(hi, number))
    return f"{number:+d}{suffix}"


def _check_rate_limit(user_id: str) -> None:
    limit = int(os.getenv("TTS_RATE_PER_MINUTE", "20"))
    if limit <= 0:
        return
    now = time.monotonic()
    window = _recent[user_id]
    while window and now - window[0] > 60:
        window.popleft()
    if len(window) >= limit:
        raise HTTPException(status_code=429, detail={"code": "TTS_RATE_LIMITED",
                                                      "message": "Too many voice requests; wait a minute and try again."})
    window.append(now)


async def _synthesize(script: str, voice: str, rate: str, pitch: str) -> bytes:
    """edge-tts synthesis. Split out so tests can replace it without network or the package."""
    try:
        import edge_tts
    except ImportError:
        raise HTTPException(status_code=503, detail={"code": "TTS_UNAVAILABLE",
                                                      "message": "edge-tts is not installed on this server."})
    chunks: list[bytes] = []
    communicate = edge_tts.Communicate(script, voice, rate=rate, pitch=pitch)
    async for chunk in communicate.stream():
        if chunk.get("type") == "audio" and chunk.get("data"):
            chunks.append(chunk["data"])
    return b"".join(chunks)


@router.get("/health")
def tts_health(user_id: str = Depends(current_user)):
    import importlib.util

    return {"ok": True, "tts_ready": importlib.util.find_spec("edge_tts") is not None,
            "voices": sorted(VOICE_IDS), "max_script_chars": MAX_SCRIPT_CHARS}


@router.post("")
async def create_tts(body: TtsRequest, user_id: str = Depends(current_user)):
    script = body.script.strip()
    if _CONTROL.search(script):
        raise HTTPException(status_code=422, detail={"code": "TTS_INVALID", "message": "script contains control characters"})
    if not script:
        raise HTTPException(status_code=422, detail={"code": "TTS_INVALID", "message": "script is empty"})
    if body.voice not in VOICE_IDS:
        raise HTTPException(status_code=422, detail={"code": "TTS_INVALID",
                                                      "message": "voice must be one of: " + ", ".join(sorted(VOICE_IDS))})
    rate = _clamp(body.rate, _RATE, -50, 100, "%", "rate")
    pitch = _clamp(body.pitch, _PITCH, -50, 50, "Hz", "pitch")
    _check_rate_limit(user_id)
    try:
        audio = await asyncio.wait_for(_synthesize(script, body.voice, rate, pitch), timeout=TTS_TIMEOUT_SECONDS)
    except HTTPException:
        raise
    except asyncio.TimeoutError:
        raise HTTPException(status_code=502, detail={"code": "TTS_FAILED", "message": "voice synthesis timed out"})
    except Exception:
        raise HTTPException(status_code=502, detail={"code": "TTS_FAILED",
                                                      "message": "voice synthesis failed (check the server network)"})
    if len(audio) < MIN_MP3_BYTES:
        raise HTTPException(status_code=502, detail={"code": "TTS_FAILED", "message": "voice synthesis produced no audio"})
    return Response(content=audio, media_type="audio/mpeg",
                    headers={"Cache-Control": "no-store", "X-TTS-Voice": body.voice})
