"""Server TTS for Video Studio announcer lip-sync: ``POST /v1/tts`` (script -> MP3).

Why: the public static site cannot reach the home-PC MuseTalk worker, so "음성 먼저 듣기 (TTS)"
only worked from the local run_demo.py page. This endpoint runs the same free edge-tts synthesis
on the engine server (Render) instead, so the public page works with the PC off. No API key and
no per-call cost: edge-tts is the open-source client for Microsoft Edge neural voices, already
used by tools/local_musetalk/musetalk_service.py. The script text is sent to that voice service
to be spoken; it is not stored here.

The four Korean female presets (seoa/dain/yujin/dana) are four DIFFERENT Supertonic 3 voices
(F3/F2/F4/F5; free, offline, CPU) because edge-tts offers only one Korean female voice and rate/pitch
alone still sounds like the same person. Without the supertonic package they fall back to SunHiNeural
plus a formant (timbre) shift via ffmpeg, so they still sound different; the X-TTS-Engine header says
which path made the audio.

Safety: same bearer token as the other /v1 routes (an open TTS proxy would be abused), a voice
allowlist (the 15 announcer presets in site/assets/announcers/voices.json), clamped rate/pitch,
a 2000-character script cap, and a per-user rate limit (``TTS_RATE_PER_MINUTE``, default 20).
When edge-tts is not installed the endpoint answers 503 TTS_UNAVAILABLE and the page falls back
to the browser's built-in voice for listening only.
"""
from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
import tempfile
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
# preset id -> (edge voice, rate, pitch, engine, supertonic style, fallback timbre/formant factor)
PRESETS = {
    "seoa": ("ko-KR-SunHiNeural", "+0%", "+0Hz", "supertonic", "F3", 1.0),
    "dain": ("ko-KR-SunHiNeural", "+8%", "+3Hz", "supertonic", "F2", 1.09),
    "yujin": ("ko-KR-SunHiNeural", "+18%", "+2Hz", "supertonic", "F4", 1.17),
    "dana": ("ko-KR-SunHiNeural", "-6%", "-2Hz", "supertonic", "F5", 0.89),
    "doyun": ("ko-KR-InJoonNeural", "+0%", "+0Hz", "edge", "", 1.0),
    "siu": ("ko-KR-InJoonNeural", "+14%", "+2Hz", "edge", "", 1.1),
    "minjae": ("ko-KR-InJoonNeural", "-6%", "-3Hz", "edge", "", 0.9),
    "hyunsu": ("ko-KR-HyunsuMultilingualNeural", "+0%", "+0Hz", "edge", "", 1.0),
    "jenny": ("en-US-JennyNeural", "+0%", "+0Hz", "edge", "", 1.0),
    "aria": ("en-US-AriaNeural", "+0%", "+0Hz", "edge", "", 1.0),
    "ava": ("en-US-AvaMultilingualNeural", "+0%", "+0Hz", "edge", "", 1.0),
    "emma": ("en-US-EmmaMultilingualNeural", "+6%", "+0Hz", "edge", "", 1.0),
    "guy": ("en-US-GuyNeural", "+0%", "+0Hz", "edge", "", 1.0),
    "andrew": ("en-US-AndrewMultilingualNeural", "+0%", "+0Hz", "edge", "", 1.0),
    "brian": ("en-US-BrianMultilingualNeural", "+0%", "+0Hz", "edge", "", 1.0),
}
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
    preset: str = ""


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


def _supertonic_available() -> bool:
    import importlib.util

    return importlib.util.find_spec("supertonic") is not None


def _ffmpeg_mp3(audio: bytes, timbre_factor: float) -> bytes:
    """Convert audio bytes to MP3, shifting pitch+formants when timbre_factor != 1 (different person)."""
    ff = shutil.which("ffmpeg")
    if not ff:
        raise RuntimeError("ffmpeg is not installed on this server")
    filters = []
    if timbre_factor != 1.0:
        filters = [f"rubberband=pitch={timbre_factor:.4f}:formant=shifted:pitchq=quality",
                   f"asetrate=48000*{timbre_factor:.4f},aresample=48000,atempo={1.0 / timbre_factor:.4f}"]
    for attempt in (filters[:1] or [None]) + (filters[1:] if filters else []):
        cmd = [ff, "-v", "error", "-i", "pipe:0"]
        if attempt:
            cmd += ["-af", attempt]
        cmd += ["-codec:a", "libmp3lame", "-b:a", "64k", "-f", "mp3", "pipe:1"]
        proc = subprocess.run(cmd, input=audio, capture_output=True, timeout=120)
        if proc.returncode == 0 and len(proc.stdout) >= MIN_MP3_BYTES:
            return proc.stdout
    raise RuntimeError("ffmpeg voice conversion failed")


def _synthesize_supertonic_sync(script: str, style: str, rate: str) -> bytes:
    """Supertonic 3 Korean synthesis (CPU, offline after the one-time ~400 MB model download) -> MP3."""
    from supertonic import TTS

    speed = max(0.7, min(1.6, 1.05 * (1.0 + int(rate.rstrip("%")) / 100.0)))
    tts = TTS(model="supertonic-3", auto_download=True)
    wav, _dur = tts.synthesize(script, voice_style=tts.get_voice_style(style), lang="ko",
                               total_steps=8, speed=speed)
    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, "voice.wav")
        tts.save_audio(wav, out)
        with open(out, "rb") as fh:
            return _ffmpeg_mp3(fh.read(), 1.0)


async def _synthesize_preset(script: str, preset: str) -> tuple[bytes, str]:
    """Preset synthesis. Returns (mp3, engine) where engine is supertonic / edge-timbre / edge."""
    voice, rate, pitch, engine, style, timbre = PRESETS[preset]
    if engine == "supertonic" and _supertonic_available():
        return await asyncio.to_thread(_synthesize_supertonic_sync, script, style, rate), "supertonic"
    audio = await _synthesize(script, voice, rate, pitch)
    if timbre != 1.0:
        return await asyncio.to_thread(_ffmpeg_mp3, audio, timbre), "edge-timbre"
    return audio, "edge"


@router.get("/health")
def tts_health(user_id: str = Depends(current_user)):
    import importlib.util

    return {"ok": True, "tts_ready": importlib.util.find_spec("edge_tts") is not None,
            "supertonic_ready": _supertonic_available(), "presets": sorted(PRESETS),
            "voices": sorted(VOICE_IDS), "max_script_chars": MAX_SCRIPT_CHARS}


@router.post("")
async def create_tts(body: TtsRequest, user_id: str = Depends(current_user)):
    script = body.script.strip()
    if _CONTROL.search(script):
        raise HTTPException(status_code=422, detail={"code": "TTS_INVALID", "message": "script contains control characters"})
    if not script:
        raise HTTPException(status_code=422, detail={"code": "TTS_INVALID", "message": "script is empty"})
    preset = (body.preset or "").strip()
    if preset and preset not in PRESETS:
        raise HTTPException(status_code=422, detail={"code": "TTS_INVALID",
                                                      "message": "preset must be one of: " + ", ".join(sorted(PRESETS))})
    if body.voice not in VOICE_IDS:
        raise HTTPException(status_code=422, detail={"code": "TTS_INVALID",
                                                      "message": "voice must be one of: " + ", ".join(sorted(VOICE_IDS))})
    rate = _clamp(body.rate, _RATE, -50, 100, "%", "rate")
    pitch = _clamp(body.pitch, _PITCH, -50, 50, "Hz", "pitch")
    _check_rate_limit(user_id)
    engine = "edge"
    try:
        if preset:
            # first supertonic run downloads the model; allow far longer than an edge-tts call
            audio, engine = await asyncio.wait_for(_synthesize_preset(script, preset),
                                                   timeout=max(TTS_TIMEOUT_SECONDS, 600))
        else:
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
                    headers={"Cache-Control": "no-store", "X-TTS-Voice": body.voice,
                             "X-TTS-Preset": preset, "X-TTS-Engine": engine})
