"""Server TTS for Video Studio announcer lip-sync: ``POST /v1/tts`` (script -> MP3).

Why: the public static site cannot reach the home-PC MuseTalk worker, so "음성 먼저 듣기 (TTS)"
only worked from the local run_demo.py page. This endpoint runs the same free edge-tts synthesis
on the engine server (Render) instead, so the public page works with the PC off. No API key and
no per-call cost: edge-tts is the open-source client for Microsoft Edge neural voices, already
used by tools/local_musetalk/musetalk_service.py. The script text is sent to that voice service
to be spoken; it is not stored here.

The Korean female presets (seoa/dain/yujin/dana/yurim/hayeon/seorin) use the five Supertonic 3 female
styles F1-F5 (free, offline, CPU; seorin shares F3 at a slower -4% rate with a -1Hz edge fallback) because
edge-tts offers only one Korean female voice. When Supertonic is
missing, fails or is too slow, they are spoken by plain edge-tts with their rate/pitch only: no formant
(timbre) shift, which distorted the voice. On a small host (Render 512 MB) loading the ~400 MB Supertonic
model exhausts memory and kills the worker before the 90 s fallback can run, so the env guard
TTS_DISABLE_SUPERTONIC=1 (truthy: 1/true/yes/on) skips Supertonic entirely (never imported or loaded) and
sends these presets straight to their edge-tts voice/rate/pitch. The X-TTS-Engine header says which path
made the audio and X-TTS-Voice names the voice actually synthesized (the preset's voice when a preset is given).

Safety: same bearer token as the other /v1 routes (an open TTS proxy would be abused), a voice
allowlist (the announcer presets in site/assets/announcers/voices.json), clamped rate/pitch,
a 2000-character script cap, and a per-user rate limit (``TTS_RATE_PER_MINUTE``, default 20).
When edge-tts is not installed the endpoint answers 503 TTS_UNAVAILABLE and the page falls back
to the browser's built-in voice for listening only.
"""
from __future__ import annotations

import asyncio
import logging
import os
import shutil
import subprocess
import tempfile
import threading
import re
import time
from collections import defaultdict, deque

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field

from app.assets.routes import current_user

router = APIRouter(prefix="/v1/tts", tags=["tts"])
logger = logging.getLogger(__name__)

MAX_SCRIPT_CHARS = 2000
MIN_MP3_BYTES = 512
TTS_TIMEOUT_SECONDS = 60
# Past this, a Supertonic request (e.g. a stuck model download) is answered by edge-tts instead.
SUPERTONIC_TIMEOUT_SECONDS = 90
# TTS_DISABLE_SUPERTONIC truthy values: skip Supertonic 3 (no import, no ~400 MB allocation) and use edge-tts.
_TRUTHY = {"1", "true", "yes", "on"}
# Keep in sync with VOICE_PRESETS in tools/local_musetalk/musetalk_service.py / voices.json.
VOICE_IDS = {
    "ko-KR-SunHiNeural", "ko-KR-InJoonNeural", "ko-KR-HyunsuMultilingualNeural",
    "en-US-JennyNeural", "en-US-AriaNeural", "en-US-AvaMultilingualNeural",
    "en-US-EmmaMultilingualNeural", "en-US-GuyNeural",
    "en-US-AndrewMultilingualNeural", "en-US-BrianMultilingualNeural",
}
DEFAULT_VOICE = "ko-KR-SunHiNeural"
# preset id -> (edge voice, rate, pitch, engine, supertonic style)
# pitch_shift (semitones) applied after Supertonic synthesis so the seven general-zone announcers
# (harin/rua/mari/thea/adele/sera/ria) each sound like a different young woman, not one shared voice.
PITCH_SHIFT = {"harin": 1, "rua": 2, "thea": 1, "adele": 1, "ria": 2}
PRESETS = {
    "seoa": ("ko-KR-SunHiNeural", "+0%", "+0Hz", "supertonic", "F3"),
    "dain": ("ko-KR-SunHiNeural", "-12%", "+0Hz", "supertonic", "F2"),
    "yujin": ("ko-KR-SunHiNeural", "+18%", "+2Hz", "supertonic", "F4"),
    "dana": ("ko-KR-SunHiNeural", "-6%", "-2Hz", "supertonic", "F5"),
    "yurim": ("ko-KR-SunHiNeural", "+0%", "+0Hz", "supertonic", "F1"),
    "hayeon": ("ko-KR-SunHiNeural", "+6%", "+1Hz", "supertonic", "F2"),
    "seorin": ("ko-KR-SunHiNeural", "-4%", "-1Hz", "supertonic", "F3"),
    "harin": ("ko-KR-SunHiNeural", "+2%", "+1Hz", "supertonic", "F3"),
    "rua": ("ko-KR-SunHiNeural", "+10%", "+2Hz", "supertonic", "F4"),
    "mari": ("ko-KR-SunHiNeural", "-2%", "+0Hz", "supertonic", "F5"),
    "thea": ("ko-KR-SunHiNeural", "+4%", "+1Hz", "supertonic", "F1"),
    "adele": ("ko-KR-SunHiNeural", "+0%", "+1Hz", "supertonic", "F2"),
    "sera": ("ko-KR-SunHiNeural", "+2%", "+1Hz", "supertonic", "F4"),
    "ria": ("ko-KR-SunHiNeural", "+6%", "+2Hz", "supertonic", "F5"),
    "doyun": ("ko-KR-InJoonNeural", "+0%", "+0Hz", "edge", ""),
    "siu": ("ko-KR-InJoonNeural", "+14%", "+2Hz", "edge", ""),
    "minjae": ("ko-KR-InJoonNeural", "-6%", "-3Hz", "edge", ""),
    "hyunsu": ("ko-KR-HyunsuMultilingualNeural", "+0%", "+0Hz", "edge", ""),
    "jenny": ("en-US-JennyNeural", "+0%", "+0Hz", "edge", ""),
    "aria": ("en-US-AriaNeural", "+0%", "+0Hz", "edge", ""),
    "ava": ("en-US-AvaMultilingualNeural", "+0%", "+0Hz", "edge", ""),
    "emma": ("en-US-EmmaMultilingualNeural", "+6%", "+0Hz", "edge", ""),
    "guy": ("en-US-GuyNeural", "+0%", "+0Hz", "edge", ""),
    "andrew": ("en-US-AndrewMultilingualNeural", "+0%", "+0Hz", "edge", ""),
    "brian": ("en-US-BrianMultilingualNeural", "+0%", "+0Hz", "edge", ""),
}
_RATE = re.compile(r"^([+-]?)(\d{1,3})%$")
_PITCH = re.compile(r"^([+-]?)(\d{1,3})Hz$", re.I)
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u202a-\u202e\u2066-\u2069]")

_recent: dict[str, deque] = defaultdict(deque)
_supertonic_model = None
_supertonic_lock = threading.Lock()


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


def _supertonic_disabled() -> bool:
    """True when TTS_DISABLE_SUPERTONIC is truthy (1/true/yes/on). Never imports or loads Supertonic."""
    return os.getenv("TTS_DISABLE_SUPERTONIC", "").strip().lower() in _TRUTHY


def _supertonic_available() -> bool:
    if _supertonic_disabled():
        return False
    import importlib.util

    return importlib.util.find_spec("supertonic") is not None


def _ffmpeg_mp3(audio: bytes, pitch_shift: int = 0) -> bytes:
    """Convert audio bytes (Supertonic WAV) to MP3, applying the preset pitch shift (semitones)."""
    ff = shutil.which("ffmpeg")
    if not ff:
        raise RuntimeError("ffmpeg is not installed on this server")
    cmd = [ff, "-v", "error", "-i", "pipe:0"]
    if pitch_shift:
        factor = 2 ** (pitch_shift / 12.0)
        cmd += ["-af", "asetrate=44100*%.6f,aresample=44100,atempo=%.6f" % (factor, 1.0 / factor)]
    cmd += ["-codec:a", "libmp3lame", "-b:a", "64k", "-f", "mp3", "pipe:1"]
    proc = subprocess.run(cmd, input=audio, capture_output=True, timeout=120)
    if proc.returncode != 0 or len(proc.stdout) < MIN_MP3_BYTES:
        raise RuntimeError("ffmpeg MP3 conversion failed")
    return proc.stdout


def _synthesize_supertonic_sync(script: str, style: str, rate: str, pitch_shift: int = 0) -> bytes:
    """Supertonic 3 Korean synthesis (CPU, offline after the one-time ~400 MB model download) -> MP3."""
    global _supertonic_model
    from supertonic import TTS

    speed = max(0.7, min(1.6, 1.05 * (1.0 + int(rate.rstrip("%")) / 100.0)))
    # One model per process; a request that cannot get it in time gives up and is spoken by edge-tts.
    if not _supertonic_lock.acquire(timeout=SUPERTONIC_TIMEOUT_SECONDS):
        raise RuntimeError("supertonic is busy")
    try:
        if _supertonic_model is None:
            _supertonic_model = TTS(model="supertonic-3", auto_download=True)
        tts = _supertonic_model
        wav, _dur = tts.synthesize(script, voice_style=tts.get_voice_style(style), lang="ko",
                                   total_steps=8, speed=speed)
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "voice.wav")
            tts.save_audio(wav, out)
            with open(out, "rb") as fh:
                return _ffmpeg_mp3(fh.read(), pitch_shift)
    finally:
        _supertonic_lock.release()


async def _synthesize_preset(script: str, preset: str) -> tuple[bytes, str]:
    """Preset synthesis. Returns (mp3, engine) where engine is supertonic / edge."""
    voice, rate, pitch, engine, style = PRESETS[preset]
    if engine == "supertonic" and _supertonic_available():
        try:
            audio = await asyncio.wait_for(asyncio.to_thread(_synthesize_supertonic_sync, script, style, rate, PITCH_SHIFT.get(preset, 0)),
                                           timeout=SUPERTONIC_TIMEOUT_SECONDS)
            return audio, "supertonic"
        except Exception:
            logger.warning("supertonic failed for preset %s; using edge-tts", preset, exc_info=True)
    audio = await asyncio.wait_for(_synthesize(script, voice, rate, pitch), timeout=TTS_TIMEOUT_SECONDS)
    return audio, "edge"


@router.get("/health")
def tts_health(user_id: str = Depends(current_user)):
    import importlib.util

    disabled = _supertonic_disabled()
    return {"ok": True, "tts_ready": importlib.util.find_spec("edge_tts") is not None,
            "supertonic_ready": _supertonic_available(), "supertonic_disabled": disabled,
            "presets": sorted(PRESETS), "voices": sorted(VOICE_IDS), "max_script_chars": MAX_SCRIPT_CHARS}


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
            audio, engine = await _synthesize_preset(script, preset)  # each engine has its own time limit
        else:
            audio = await asyncio.wait_for(_synthesize(script, body.voice, rate, pitch), timeout=TTS_TIMEOUT_SECONDS)
    except HTTPException:
        raise
    except asyncio.TimeoutError:
        raise HTTPException(status_code=502, detail={"code": "TTS_FAILED", "message": "voice synthesis timed out"})
    except Exception:
        logger.warning("voice synthesis failed", exc_info=True)
        raise HTTPException(status_code=502, detail={"code": "TTS_FAILED",
                                                      "message": "voice synthesis failed (check the server network)"})
    if len(audio) < MIN_MP3_BYTES:
        raise HTTPException(status_code=502, detail={"code": "TTS_FAILED", "message": "voice synthesis produced no audio"})
    used_voice = PRESETS[preset][0] if preset else body.voice
    return Response(content=audio, media_type="audio/mpeg",
                    headers={"Cache-Control": "no-store", "X-TTS-Voice": used_voice,
                             "X-TTS-Preset": preset, "X-TTS-Engine": engine})
