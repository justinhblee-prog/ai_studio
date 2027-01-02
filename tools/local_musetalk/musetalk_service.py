"""PC engine for Video Studio: MuseTalk 1.5 lip-sync behind a small local job API (port 8902).

Run it on the home PC (NVIDIA GPU) with the MuseTalk venv the one-click pack already made:

    C:\\dev\\seoa_musetalk\\venv\\Scripts\\python.exe tools\\local_musetalk\\musetalk_service.py

(one line, default port 8902, 127.0.0.1 only). Standard library only: the MuseTalk venv needs no extra pip install.
It reuses C:\\dev\\seoa_musetalk\\MuseTalk (pinned commit 69963839, ~4.5 GB weights) and C:\\dev\\seoa_musetalk\\ffmpeg\\bin.
tools/run_demo.py relays /__musetalk/* on the demo page (4782) to this worker and can also start/stop it through
/__engine/musetalk (AIS_ENGINE_SWITCH=1) so the 8 GB card holds only one engine at a time.

API
  GET  /health                 -> {"ok": true, "engine": "musetalk-1.5", "repo_ready": .., "ffmpeg_ready": .., "tts_ready": ..,
                                   "gesture_ready": .., "busy": ..}
  POST /jobs (multipart/form-data) -> {"id": "<32 hex>", "status": "queued", "kind": "image" | "video"}
       image   a portrait photo (.png .jpg .jpeg .webp .bmp) OR a base loop video (.mp4 .mov .webm .m4v)
               (the field alias `video` is accepted too; either way the part may be a photo or a video)
       audio   speech audio (.wav .mp3 .m4a .flac .ogg .aac)
       fps?   1..60, default 25   - still-image input only; a video keeps its own frame rate
       bitrate? e.g. 4M or 2500k  - optional final H.264 re-encode; without it MuseTalk's own CRF 18 output is kept
       batch_size? 1..16, default 8 - a run that runs out of GPU memory is retried once at 4
       script?    the spoken script (<= 2000 chars). With gesture clips below (and a loop-video `image`), the base
                  video is assembled in three fixed stages instead of looping one clip: an opening greet (first
                  sentence, at most 4 s), a neutral body (the loop itself) for the middle, and a closing greet
                  (last sentence, at most 4 s); adjacent stages cross-fade for 0.4 s. Short scripts stay on
                  neutral alone. See plan_gestures().
       gesture_greet? / gesture_point? / gesture_explain? / gesture_question? / gesture_closing?
                  silent 4 s gesture clips (.mp4 .mov .webm .m4v, <= 20 MB each, <= 60 MB total) that start and end
                  in the neutral pose. Without script+gestures (or if assembly fails) the job falls back to the
                  plain loop behaviour above, unchanged.
  POST /tts (multipart/form-data) -> the spoken script as audio/mpeg (mp3)
       script  the script text, 1..2000 characters
       preset? a voice preset id (seoa/dain/yujin/dana/...). Dain uses a private local Qwen3-TTS Base 0.6B
               reference clone; the model runs in a separate local Python process and is available only in the
               local PC studio. Seoa/Yujin/Dana use distinct Supertonic 3 voices (F3/F4/F5, free, offline, CPU).
               The hosted compatibility endpoint retains its existing Supertonic/edge-tts behaviour; the private
               Dain clone is never exposed by the hosted endpoint. Install Supertonic for the other local voices:
               <venv python> -m pip install supertonic   (first run downloads the ~400 MB model)
       voice   a real edge-tts ShortName (see VOICE_PRESETS / site/assets/announcers/voices.json)
       rate?   '+0%' .. signed percent, -50%..+100% (default +0%)
       pitch?  '+0Hz' .. signed Hz, -50Hz..+50Hz (default +0Hz)
       Uses edge_tts.Communicate(text, voice, rate=rate, pitch=pitch) in this interpreter. edge-tts is optional:
       when it is not installed the endpoint answers 503 {"detail": "edge-tts is not installed ... pip install edge-tts"}
       and the server keeps running. Install it into this venv: <venv python> -m pip install edge-tts
  GET  /jobs/{id}              -> {"id","status","stage","progress","kind","error","elapsed","bytes"}
  GET  /jobs/{id}/output       -> the finished MP4 (video/mp4; 409 while the job is not finished)
GET  /library                -> {"days": 30, "items": [...]} finished videos kept for MUSETALK_LIBRARY_DAYS (newest first)
GET  /library/{id}           -> one kept MP4 (video/mp4)
GET  /jobs/{id}/subtitles    -> the SRT that belongs to the finished video (only when the job was made with srt=1)
GET  /library/{id}/subtitles -> the kept SRT of a kept video (video and SRT are kept, listed and dropped as one pair)

A still photo makes the mouth move only: head, blink and hands stay frozen. A 5-10 second loop video with natural
blink / head / hand motion keeps that motion and only the mouth is re-drawn (MuseTalk reads video natively: the
frame count follows the audio and the source frames loop under it). The site recommends such a loop video.

Licensing note: MuseTalk 1.5 code is MIT. Its model weights were trained on HDTF + a private dataset (NOTICE point 2:
commercialisation is to be checked with the HDTF owner) and the bundled face-parsing weights (79999_iter.pth) were
trained on CelebAMask-HQ (non-commercial research only) - see TMElyralab/MuseTalk issue #431. Confirm before
commercial use.
"""
import argparse
import hashlib
import hmac
import http.server
import importlib.util
import json
import os
import queue
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import wave
from collections import OrderedDict
from pathlib import Path

DEFAULT_ROOT = os.environ.get("MUSETALK_ROOT", r"C:\dev\seoa_musetalk")
DEFAULT_HOST = os.environ.get("MUSETALK_HOST", "127.0.0.1")
DEFAULT_PORT = int(os.environ.get("MUSETALK_PORT", "8902"))

IMG_EXT = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
VID_EXT = {".mp4", ".mov", ".webm", ".m4v"}
AUD_EXT = {".wav", ".mp3", ".m4a", ".flac", ".ogg", ".aac"}
CTYPE_MEDIA = {"image/png": ("image", ".png"), "image/jpeg": ("image", ".jpg"), "image/webp": ("image", ".webp"), "image/bmp": ("image", ".bmp"),
               "video/mp4": ("video", ".mp4"), "video/quicktime": ("video", ".mov"), "video/webm": ("video", ".webm")}
CTYPE_AUDIO = {"audio/wav": ".wav", "audio/x-wav": ".wav", "audio/wave": ".wav", "audio/mpeg": ".mp3", "audio/mp3": ".mp3",
               "audio/mp4": ".m4a", "audio/flac": ".flac", "audio/ogg": ".ogg", "audio/aac": ".aac"}

MAX_IMAGE_BYTES = 20 * 1024 * 1024      # one portrait photo
MAX_VIDEO_BYTES = 100 * 1024 * 1024     # a 5-10 s loop video
MAX_AUDIO_BYTES = 40 * 1024 * 1024
MAX_GESTURE_BYTES = 20 * 1024 * 1024    # one silent 4 s gesture clip (720x960); the shipped clips are well under 1 MB
MAX_GESTURES_TOTAL_BYTES = 60 * 1024 * 1024
MAX_BODY_BYTES = MAX_VIDEO_BYTES + MAX_AUDIO_BYTES + MAX_GESTURES_TOTAL_BYTES + 4 * 1024 * 1024
MAX_TTS_BODY_BYTES = 64 * 1024          # POST /tts: a script of at most 2000 characters + a few short fields
MIN_MP4_BYTES = 10 * 1024               # below this the output is not a playable clip (a real 8 s clip is ~260 KB+)
MIN_MP3_BYTES = 512                     # an edge-tts mp3 of a sentence is a few KB+
DEFAULT_FPS = 25
DEFAULT_BATCH = 8
OOM_BATCH = 4
MAX_SIDE = int(os.environ.get("MUSETALK_MAX_SIDE", "1920"))   # loop videos above this are scaled down before inference (0 = off)
JOB_TIMEOUT = float(os.environ.get("MUSETALK_TIMEOUT", "1800"))
TTS_TIMEOUT = float(os.environ.get("MUSETALK_TTS_TIMEOUT", "90"))
KEEP_JOBS = 20
LIBRARY_DAYS = float(os.environ.get("MUSETALK_LIBRARY_DAYS", "30"))   # finished videos stay in the library this long

# Script-to-voice presets. Every `voice` below is a real ShortName from edge_tts.list_voices():
# the Korean female presets use Supertonic 3 styles F1-F5 (Seorin shares F3 at -4% speed with Seoa's +0% tone).
# Dain is a slow, calm, clear presenter profile (F2, -12% speed) and Seorin a calm news/weather anchor
# (F3, -4% speed, -1Hz edge fallback) for the hosted endpoint; the LOCAL worker speaks every clone_engine preset
# with a private reference clone (CosyVoice 3 by default, Qwen3-TTS for Dain only) and answers 503 when that
# engine or the voice's reference is missing (no silent fallback).
# voice/rate/pitch are the edge-tts fallback values. Formant shifting is disabled because it distorted audio.
# Keep in sync with site/assets/announcers/voices.json (covered by a test).
TIMBRE_SHIFT = False            # apply VOICE_PRESETS `timbre` (formant shift) to the edge-tts fallback? was ON, off now
# The sentence the voice cards speak for their preview button. The page sends exactly this text, so the result is kept
# per voice (and per reference recording) in jobs_dir/voice_previews and every later click is answered from that file.
PREVIEW_SCRIPT = "안녕하세요. 오늘도 좋은 하루 보내세요."
VOICE_PRESETS = [
    {"id": "seoa", "voice": "ko-KR-SunHiNeural", "rate": "+0%", "pitch": "+0Hz", "gender": "f", "lang": "ko", "engine": "supertonic", "style": "F3", "timbre": 1.0, "clone_engine": "qwen3_tts"},
    {"id": "dain", "voice": "ko-KR-SunHiNeural", "rate": "-12%", "pitch": "+0Hz", "gender": "f", "lang": "ko", "engine": "supertonic", "style": "F2", "timbre": 1.0, "clone_engine": "qwen3_tts"},
    {"id": "yujin", "voice": "ko-KR-SunHiNeural", "rate": "+18%", "pitch": "+2Hz", "gender": "f", "lang": "ko", "engine": "supertonic", "style": "F4", "timbre": 1.17, "clone_engine": "qwen3_tts"},
    {"id": "dana", "voice": "ko-KR-SunHiNeural", "rate": "-6%", "pitch": "-2Hz", "gender": "f", "lang": "ko", "engine": "supertonic", "style": "F5", "timbre": 0.89, "clone_engine": "qwen3_tts"},
{"id": "yurim", "voice": "ko-KR-SunHiNeural", "rate": "+0%", "pitch": "+0Hz", "gender": "f", "lang": "ko", "engine": "supertonic", "style": "F1", "timbre": 1.0, "clone_engine": "qwen3_tts"},
{"id": "hayeon", "voice": "ko-KR-SunHiNeural", "rate": "+6%", "pitch": "+1Hz", "gender": "f", "lang": "ko", "engine": "supertonic", "style": "F2", "timbre": 1.0, "clone_engine": "qwen3_tts"},
    {"id": "seorin", "voice": "ko-KR-SunHiNeural", "rate": "-4%", "pitch": "-1Hz", "gender": "f", "lang": "ko", "engine": "supertonic", "style": "F3", "timbre": 1.0, "clone_engine": "qwen3_tts"},
    {"id": "harin", "voice": "ko-KR-SunHiNeural", "rate": "+2%", "pitch": "+1Hz", "gender": "f", "lang": "ko", "engine": "supertonic", "style": "F3", "timbre": 1.0, "pitch_shift": 1},
    {"id": "rua", "voice": "ko-KR-SunHiNeural", "rate": "+10%", "pitch": "+2Hz", "gender": "f", "lang": "ko", "engine": "supertonic", "style": "F4", "timbre": 1.0, "pitch_shift": 2},
    {"id": "mari", "voice": "ko-KR-SunHiNeural", "rate": "-2%", "pitch": "+0Hz", "gender": "f", "lang": "ko", "engine": "supertonic", "style": "F5", "timbre": 1.0, "pitch_shift": 0},
    {"id": "thea", "voice": "ko-KR-SunHiNeural", "rate": "+4%", "pitch": "+1Hz", "gender": "f", "lang": "ko", "engine": "supertonic", "style": "F1", "timbre": 1.0, "pitch_shift": 1},
    {"id": "adele", "voice": "ko-KR-SunHiNeural", "rate": "+0%", "pitch": "+1Hz", "gender": "f", "lang": "ko", "engine": "supertonic", "style": "F2", "timbre": 1.0, "pitch_shift": 1},
    {"id": "sera", "voice": "ko-KR-SunHiNeural", "rate": "+2%", "pitch": "+1Hz", "gender": "f", "lang": "ko", "engine": "supertonic", "style": "F4", "timbre": 1.0, "pitch_shift": 0},
    {"id": "ria", "voice": "ko-KR-SunHiNeural", "rate": "+6%", "pitch": "+2Hz", "gender": "f", "lang": "ko", "engine": "supertonic", "style": "F5", "timbre": 1.0, "pitch_shift": 2},
    {"id": "doyun", "voice": "ko-KR-InJoonNeural", "rate": "+0%", "pitch": "+0Hz", "gender": "m", "lang": "ko", "engine": "edge", "style": "", "timbre": 1.0, "clone_engine": "qwen3_tts"},
    {"id": "siu", "voice": "ko-KR-InJoonNeural", "rate": "+14%", "pitch": "+2Hz", "gender": "m", "lang": "ko", "engine": "edge", "style": "", "timbre": 1.1},
    {"id": "minjae", "voice": "ko-KR-InJoonNeural", "rate": "-6%", "pitch": "-3Hz", "gender": "m", "lang": "ko", "engine": "edge", "style": "", "timbre": 0.9},
    {"id": "hyunsu", "voice": "ko-KR-HyunsuMultilingualNeural", "rate": "+0%", "pitch": "+0Hz", "gender": "m", "lang": "ko", "engine": "edge", "style": "", "timbre": 1.0},
    {"id": "jenny", "voice": "en-US-JennyNeural", "rate": "+0%", "pitch": "+0Hz", "gender": "f", "lang": "en", "engine": "edge", "style": "", "timbre": 1.0},
    {"id": "aria", "voice": "en-US-AriaNeural", "rate": "+0%", "pitch": "+0Hz", "gender": "f", "lang": "en", "engine": "edge", "style": "", "timbre": 1.0},
    {"id": "ava", "voice": "en-US-AvaMultilingualNeural", "rate": "+0%", "pitch": "+0Hz", "gender": "f", "lang": "en", "engine": "edge", "style": "", "timbre": 1.0},
    {"id": "emma", "voice": "en-US-EmmaMultilingualNeural", "rate": "+6%", "pitch": "+0Hz", "gender": "f", "lang": "en", "engine": "edge", "style": "", "timbre": 1.0},
    {"id": "guy", "voice": "en-US-GuyNeural", "rate": "+0%", "pitch": "+0Hz", "gender": "m", "lang": "en", "engine": "edge", "style": "", "timbre": 1.0},
    {"id": "andrew", "voice": "en-US-AndrewMultilingualNeural", "rate": "+0%", "pitch": "+0Hz", "gender": "m", "lang": "en", "engine": "edge", "style": "", "timbre": 1.0},
    {"id": "brian", "voice": "en-US-BrianMultilingualNeural", "rate": "+0%", "pitch": "+0Hz", "gender": "m", "lang": "en", "engine": "edge", "style": "", "timbre": 1.0},
]
PRESET_BY_ID = {p["id"]: p for p in VOICE_PRESETS}
VOICE_IDS = {p["voice"] for p in VOICE_PRESETS}
DEFAULT_VOICE = "ko-KR-SunHiNeural"
MAX_SCRIPT_CHARS = 2000
EDGE_TTS_HINT = "pip install edge-tts"
SUPERTONIC_HINT = "pip install supertonic"
# Supertonic 3 in this interpreter; argv = style, speed, out_wav, text. First run downloads the ~400 MB model.
_SUPERTONIC_CODE = ("import sys\n"
                    "from supertonic import TTS\n"
                    "style, speed, out, text = sys.argv[1:5]\n"
                    "tts = TTS(model='supertonic-3', auto_download=True)\n"
                    "wav, _dur = tts.synthesize(text, voice_style=tts.get_voice_style(style), lang='ko', "
                    "total_steps=8, speed=float(speed))\n"
                    "tts.save_audio(wav, out)\n")
# Runs edge_tts.Communicate(text, voice, rate=rate, pitch=pitch) in this interpreter; argv = voice, rate, pitch, out, text
_EDGE_TTS_CODE = ("import asyncio, sys, edge_tts\n"
                  "voice, rate, pitch, out, text = sys.argv[1:6]\n"
                  "asyncio.run(edge_tts.Communicate(text, voice, rate=rate, pitch=pitch).save(out))\n")

_ID = re.compile(r"^[0-9a-f]{32}$")
_BITRATE = re.compile(r"^\d{1,6}[kKmM]?$")
_PCT = re.compile(rb"(\d{1,3})%")
_RATE = re.compile(r"^([+-]?)(\d{1,3})%$")
_PITCH = re.compile(r"^([+-]?)(\d{1,3})Hz$", re.I)
_OUTPUT_FILTER = "scale='min(%d,iw)':'min(%d,ih)':force_original_aspect_ratio=decrease,scale=trunc(iw/2)*2:trunc(ih/2)*2"


def supertonic_available():
    """True when the supertonic package is importable by this interpreter. Never raises."""
    try:
        return importlib.util.find_spec("supertonic") is not None
    except Exception:
        return False


def timbre_filter(factor):
    """ffmpeg filter that shifts pitch AND formants (vocal-tract size) (kept, but OFF by default: TIMBRE_SHIFT).

    rubberband when the build has it; the asetrate chain is the always-available fallback."""
    return "rubberband=pitch=%.4f:formant=shifted:pitchq=quality" % factor


def timbre_filter_fallback(factor):
    return "asetrate=48000*%.4f,aresample=48000,atempo=%.4f" % (factor, 1.0 / factor)


def edge_tts_available():
    """True when the edge-tts package is importable by this interpreter (the MuseTalk venv). Never raises."""
    try:
        return importlib.util.find_spec("edge_tts") is not None
    except Exception:
        return False


# ---- Dain: local-only Qwen3-TTS reference clone (never exposed by the hosted endpoint) -------------------------------
_REPO_ROOT = Path(__file__).resolve().parents[2]
QWEN_TTS_SCRIPT = Path(os.environ.get("QWEN_TTS_SCRIPT") or (_REPO_ROOT / "tools" / "local_qwen_tts" / "voice_clone.py"))


def _qwen_tts_python():
    return Path(os.environ.get("QWEN_TTS_PY") or r"C:\dev\qwen_tts\venv\Scripts\python.exe")


def _qwen_tts_model():
    """The local Qwen3-TTS Base 0.6B snapshot (QWEN_TTS_MODEL, else the newest Hugging Face cache snapshot)."""
    env = os.environ.get("QWEN_TTS_MODEL")
    if env:
        return Path(env)
    snaps = Path.home() / ".cache" / "huggingface" / "hub" / "models--Qwen--Qwen3-TTS-12Hz-0.6B-Base" / "snapshots"
    found = sorted((p for p in snaps.glob("*") if p.is_dir()), key=lambda p: p.stat().st_mtime, reverse=True) if snaps.is_dir() else []
    return found[0] if found else snaps / "missing"


def _qwen_tts_reference():
    """The private reference recording (git-ignored). QWEN_TTS_REFERENCE, else private_assets/voices/dain*/reference_clone_20s.wav."""
    env = os.environ.get("QWEN_TTS_REFERENCE")
    if env:
        return Path(env)
    base = _REPO_ROOT / "ai_creator_studio_backend_starter" / "private_assets" / "voices"
    found = sorted(base.glob("dain*/reference_clone_20s.wav")) if base.is_dir() else []
    return found[0] if found else base / "dain" / "reference_clone_20s.wav"


def qwen_tts_available():
    """True when the Qwen3-TTS python, runner script, model snapshot and private reference all exist. Never raises."""
    try:
        return all(p.exists() for p in (_qwen_tts_python(), QWEN_TTS_SCRIPT, _qwen_tts_model(), _qwen_tts_reference()))
    except Exception:
        return False


# ---- Dain: local CosyVoice 3 reference clone (resident worker, GPU freed when idle) -----------------------------------
COSY_WORKER_SCRIPT = Path(os.environ.get("COSYVOICE_WORKER_SCRIPT") or (_REPO_ROOT / "tools" / "local_cosyvoice_tts" / "worker.py"))
COSY_PORT = int(os.environ.get("COSYVOICE_PORT", "8903"))


def _clone_backend():
    """Which engine speaks the Dain clone: cosyvoice3 (default) or qwen3_tts (DAIN_CLONE_BACKEND=qwen3_tts)."""
    return (os.environ.get("DAIN_CLONE_BACKEND") or "cosyvoice3").strip().lower()


def _cosy_python():
    return Path(os.environ.get("COSYVOICE_PY") or r"C:\dev\ais_local\cosy\venv\Scripts\python.exe")


def _cosy_repo():
    return Path(os.environ.get("COSYVOICE_REPO") or r"C:\dev\ais_local\cosy\repo")


def _cosy_model():
    return Path(os.environ.get("COSYVOICE_MODEL") or (_cosy_repo() / "pretrained_models" / "Fun-CosyVoice3-0.5B"))


def _cosy_voices_dir():
    """Folder with one private sub-folder per cloned voice (git-ignored): COSYVOICE_VOICES_DIR or private_assets/voices."""
    env = os.environ.get("COSYVOICE_VOICES_DIR")
    return Path(env) if env else _REPO_ROOT / "ai_creator_studio_backend_starter" / "private_assets" / "voices"


def _cosy_reference(voice="dain"):
    """One voice's private reference recording (its transcript sits beside it as .txt): voices/<voice>*/reference_cosy.wav."""
    base = _cosy_voices_dir()
    found = sorted(base.glob(voice + "*/reference_cosy.wav")) if base.is_dir() else []
    return found[0] if found else base / voice / "reference_cosy.wav"


def cosy_available(voice="dain"):
    """True when the CosyVoice python, worker script, model folder and the voice's private reference (+ transcript) exist. Never raises."""
    try:
        ref = _cosy_reference(voice)
        return all(p.exists() for p in (_cosy_python(), COSY_WORKER_SCRIPT, _cosy_model(), ref, ref.with_suffix(".txt")))
    except Exception:
        return False


def _cosy_call(method, path, body=None, timeout=10.0):
    import urllib.request
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (COSY_PORT, path), data=body, method=method,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _cosy_ensure_worker(log_dir, ffmpeg_dir):
    """Start the resident worker when it is not answering, then wait until it is."""
    try:
        _cosy_call("GET", "/health", timeout=2.0)
        return
    except Exception:
        pass
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    if ffmpeg_dir:
        env["PATH"] = str(ffmpeg_dir) + os.pathsep + env.get("PATH", "")
    log = open(Path(log_dir) / "cosyvoice_worker.log", "a", encoding="utf-8", errors="replace")
    # CREATE_NO_WINDOW alone: with DETACHED_PROCESS as well, the venv launcher's child python gets a new visible console.
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    subprocess.Popen([str(_cosy_python()), str(COSY_WORKER_SCRIPT), "--repo", str(_cosy_repo()), "--model-dir", str(_cosy_model()),
                      "--voices-dir", str(_cosy_voices_dir()), "--port", str(COSY_PORT),
                      "--idle-seconds", os.environ.get("COSYVOICE_IDLE_SECONDS", "300")],
                     stdout=log, stderr=log, env=env, creationflags=flags, close_fds=True)
    deadline = time.time() + 180
    while time.time() < deadline:
        try:
            _cosy_call("GET", "/health", timeout=2.0)
            return
        except Exception:
            time.sleep(1.0)
    raise RuntimeError("cosyvoice worker did not start")


def cosy_release():
    """Free the GPU memory the resident worker holds (best effort; no worker running is fine)."""
    try:
        _cosy_call("POST", "/release", body=b"{}", timeout=5.0)
    except Exception:
        pass


def _label_field(fields, name):
    """A short display label from the page (anchor / voice name): printable characters only, at most 60."""
    raw = str(fields.get(name) or "")
    return "".join(ch for ch in raw if ch.isprintable()).strip()[:60]


class ApiError(Exception):
    """An error the HTTP layer answers with `status` and {"detail": message}."""

    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


def parse_multipart(body, content_type):
    """Split a multipart/form-data body into (fields: {name: str}, files: {name: (filename, content_type, bytes)})."""
    m = re.search(r'boundary=(?:"([^"]+)"|([^;\s]+))', content_type or "", re.I)
    if not m:
        raise ValueError("multipart boundary missing")
    boundary = (m.group(1) or m.group(2)).encode("latin-1")
    delim = b"--" + boundary
    fields, files = {}, {}
    for part in body.split(delim)[1:]:
        if part.startswith(b"--"):
            break
        if part.startswith(b"\r\n"):
            part = part[2:]
        head, sep, data = part.partition(b"\r\n\r\n")
        if not sep:
            continue
        if data.endswith(b"\r\n"):
            data = data[:-2]
        hdr = head.decode("utf-8", "replace")
        nm = re.search(r'name="([^"]*)"', hdr)
        if not nm:
            continue
        name = nm.group(1)
        fn = re.search(r'filename="([^"]*)"', hdr)
        if fn is not None:
            ct = re.search(r"^content-type:\s*([^\r\n;]+)", hdr, re.I | re.M)
            files[name] = (fn.group(1), (ct.group(1).strip() if ct else ""), data)
        else:
            fields[name] = data.decode("utf-8", "replace")
    return fields, files


def _media_kind(filename, ctype):
    """('image' | 'video', extension to store the upload under) from the part's filename or content type."""
    ext = Path(filename or "").suffix.lower()
    if ext in IMG_EXT:
        return "image", ext
    if ext in VID_EXT:
        return "video", ext
    c = (ctype or "").split(";")[0].strip().lower()
    if c in CTYPE_MEDIA:
        return CTYPE_MEDIA[c]
    if c.startswith("image/"):
        return "image", ".png"
    if c.startswith("video/"):
        return "video", ".mp4"
    raise ApiError(422, "image: unsupported file type %s (photo: .png .jpg .jpeg .webp .bmp / loop video: .mp4 .mov .webm .m4v)" % (ext or "(none)"))


def _audio_ext(filename, ctype):
    ext = Path(filename or "").suffix.lower()
    if ext in AUD_EXT:
        return ext
    c = (ctype or "").split(";")[0].strip().lower()
    if c in CTYPE_AUDIO:
        return CTYPE_AUDIO[c]
    if c.startswith("audio/"):
        return ".wav"
    raise ApiError(422, "audio: unsupported file type %s (.wav .mp3 .m4a .flac .ogg .aac)" % (ext or "(none)"))


def _int_field(fields, name, default, lo, hi):
    raw = (fields.get(name) or "").strip()
    if raw == "":
        return default
    try:
        value = int(raw)
    except ValueError:
        raise ApiError(422, "%s must be an integer" % name)
    if not (lo <= value <= hi):
        raise ApiError(422, "%s must be between %d and %d" % (name, lo, hi))
    return value


def _bufsize(bitrate):
    """'-bufsize' value for a rate like 4M / 2500k / 4000000: twice the rate."""
    m = re.match(r"^(\d+)([kKmM]?)$", bitrate)
    n = int(m.group(1)) * 2
    return "%d%s" % (n, m.group(2).upper())


def _rate_field(raw):
    """Normalise '8%' / '+8%' / '-6%' to a signed edge-tts rate (-50%..+100%)."""
    raw = (raw or "").strip()
    if raw == "":
        return "+0%"
    m = _RATE.match(raw)
    if not m:
        raise ApiError(422, "rate must look like +8% or -6%")
    n = int(m.group(2)) * (-1 if m.group(1) == "-" else 1)
    if not (-50 <= n <= 100):
        raise ApiError(422, "rate must be between -50% and +100%")
    return "%+d%%" % n


def _pitch_field(raw):
    """Normalise '3Hz' / '+3Hz' / '-3Hz' to a signed edge-tts pitch (-50Hz..+50Hz)."""
    raw = (raw or "").strip()
    if raw == "":
        return "+0Hz"
    m = _PITCH.match(raw)
    if not m:
        raise ApiError(422, "pitch must look like +3Hz or -3Hz")
    n = int(m.group(2)) * (-1 if m.group(1) == "-" else 1)
    if not (-50 <= n <= 50):
        raise ApiError(422, "pitch must be between -50Hz and +50Hz")
    return "%+dHz" % n


# ---- script-matched gestures -----------------------------------------------------------------------------------------
# The frontal announcer cards ship five silent 4 s gesture clips (greet/point/explain/question/closing, 720x960,
# 24 fps, neutral pose at both ends) next to the 8 s neutral loop. When a job carries the script plus those clips,
# Since 2026-12-27 the plan is a FIXED three-stage structure (the old per-sentence greet/point/explain/question mix
# raised a hand on short sentences and looked robotic):
#   1. opening greeting - the first sentence's share, at most GREETING_MAX_S (4 s), `greet` clip once (neutral if absent)
#   2. body             - ONE `neutral` segment (the frontal loop) for the whole middle; point/explain/question are
#                         never inserted automatically
#   3. closing greeting - the last sentence's share, at most GREETING_MAX_S (4 s), `closing` clip once (neutral if absent)
# A one-sentence script, or a script of SHORT_SCRIPT_S (6 s) or less where a greeting + closing would crowd out the
# body, stays on neutral alone. "neutral" is the loop clip itself, so it is always available. GESTURE_NAMES and the
# five clips (25 assets) stay for the health/contract API. _run_muse then assembles a base video of exactly the
# audio length (each clip trimmed or looped, normalised to 720x960 / 24 fps / yuv420p, adjacent stages joined with a
# XFADE_S dissolve instead of a hard concat cut) and MuseTalk lip-syncs that. Any failure falls back to the plain loop.
GESTURE_NAMES = ("greet", "point", "explain", "question", "closing")
GESTURE_W, GESTURE_H, GESTURE_FPS = 720, 960, 24
GREETING_MAX_S = 4.0       # opening / closing greeting share cap
SHORT_SCRIPT_S = 6.0       # at or under this, greet + closing would be too much: neutral alone
MIN_SEGMENT_S = 1.0        # a share shorter than this is not worth its own stage (left to neutral)
XFADE_S = 0.4              # dissolve between adjacent stages (a hard concat cut made hand/shoulder teleport)
_SENTENCE = re.compile(r"[^.!?…\n]+(?:[.!?…]+|$)")


def split_sentences(script):
    """Script -> sentence strings (terminal punctuation kept, blank lines dropped)."""
    return [m.group(0).strip() for m in _SENTENCE.finditer(script or "") if m.group(0).strip()]


SRT_MAX_CUE_CHARS = 40     # one subtitle holds at most this many characters (two lines of about 20)
SRT_LINE_CHARS = 22        # a cue longer than this is wrapped onto two lines


def _srt_time(seconds):
    ms = int(round(max(0.0, float(seconds)) * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    sec, ms = divmod(ms, 1000)
    return "%02d:%02d:%02d,%03d" % (h, m, sec, ms)


def _cue_chunks(sentence):
    """One sentence -> subtitle texts of at most SRT_MAX_CUE_CHARS, cut at a comma (preferred) or a space near the middle."""
    queue, out = [re.sub(r"\s+", " ", sentence).strip()], []
    while queue:
        part = queue.pop(0)
        if not part:
            continue
        if len(part) <= SRT_MAX_CUE_CHARS:
            out.append(part)
            continue
        mid = len(part) // 2
        cuts = [(abs(m.end() - mid) - (6 if part[m.start()] in ",;:" else 0), m.end()) for m in re.finditer(r"[,;:]\s*|\s+", part)
                if 0 < m.end() < len(part)]
        cut = min(cuts)[1] if cuts else mid
        queue[:0] = [part[:cut].strip(), part[cut:].strip()]
    return out


def _wrap_cue(text):
    if len(text) <= SRT_LINE_CHARS or " " not in text:
        return text
    mid = len(text) // 2
    cut = min((abs(i - mid), i) for i, ch in enumerate(text) if ch == " " and 0 < i < len(text) - 1)[1]
    return text[:cut].strip() + "\n" + text[cut:].strip()


def build_srt(script, duration):
    """Script + audio length -> SRT text. Cues follow the sentences, each sharing the length by its character count, with no
    gap and no overlap, the first starting at 0 and the last ending exactly at `duration`. Empty text when nothing can be timed."""
    duration = float(duration or 0)
    chunks = [c for sentence in split_sentences(script) for c in _cue_chunks(sentence)]
    if not chunks or duration <= 0:
        return ""
    weights = [max(2, len(re.sub(r"\s+", "", c))) for c in chunks]
    total, done, lines = float(sum(weights)), 0.0, []
    for i, (text, w) in enumerate(zip(chunks, weights), 1):
        start = duration * done / total
        done += w
        end = duration if i == len(chunks) else duration * done / total
        lines.append("%d\n%s --> %s\n%s\n" % (i, _srt_time(start), _srt_time(end), _wrap_cue(text)))
    return "\n".join(lines)


def _sentence_weights(sentences):
    """Sentence length without whitespace (min 4) - the share each sentence gets of the audio duration."""
    return [max(4, len(re.sub(r"\s+", "", s))) for s in sentences]


def plan_gestures(script, duration, available):
    """Pure planner: (script, audio seconds, available gesture names) -> [(gesture, seconds), ...].

    Fixed three-stage structure: an opening `greet` for the first sentence (at most GREETING_MAX_S), ONE `neutral`
    body (the frontal loop) for every middle sentence, and a closing `closing` for the last sentence (at most
    GREETING_MAX_S). `point` / `explain` / `question` are never inserted automatically. A one-sentence script, a
    script of SHORT_SCRIPT_S or less, a script whose greeting shares leave under MIN_SEGMENT_S for the body, or a
    script with neither greet nor closing clip available plans neutral alone; a missing clip is simply left to
    neutral. The segment durations always sum to `duration`; an empty script or duration <= 0 plans nothing (or
    one neutral segment for an empty script).
    """
    duration = float(duration or 0)
    if duration <= 0:
        return []
    sentences = split_sentences(script)
    if len(sentences) < 2 or duration <= SHORT_SCRIPT_S:
        return [("neutral", round(duration, 3))]
    avail = set(available or ()) | {"neutral"}
    weights = _sentence_weights(sentences)
    total = float(sum(weights))
    first = duration * weights[0] / total
    last = duration * weights[-1] / total
    greet = min(GREETING_MAX_S, first) if "greet" in avail and first >= MIN_SEGMENT_S else 0.0
    closing = min(GREETING_MAX_S, last) if "closing" in avail and last >= MIN_SEGMENT_S else 0.0
    body = duration - greet - closing
    if (greet <= 0 and closing <= 0) or body < MIN_SEGMENT_S:
        return [("neutral", round(duration, 3))]
    plan = []
    if greet > 0:
        plan.append(("greet", round(greet, 3)))
    plan.append(("neutral", round(body, 3)))
    if closing > 0:
        plan.append(("closing", round(closing, 3)))
    drift = round(duration - sum(secs for _, secs in plan), 3)
    if drift:
        k = next(i for i, (g, _s) in enumerate(plan) if g == "neutral")
        plan[k] = ("neutral", round(plan[k][1] + drift, 3))
    return plan


def _gesture_filter_graph(plan, base_frames):
    """filter_complex for the gesture base video: normalise each stage, then join them with XFADE_S dissolves.

    Every stage except the last is lengthened by the dissolve overlap so the dissolve only eats the overlap and
    the output keeps sum(base_frames) frames, the audio length. A dissolve starts at its planned boundary (the
    cumulative base time). A single stage has nothing to dissolve and gets no xfade.
    """
    overlap = max(1, int(round(XFADE_S * GESTURE_FPS)))
    chains = []
    for i, n in enumerate(base_frames):
        end = n if i == len(plan) - 1 else n + overlap
        chains.append("[%d:v]scale=%d:%d:force_original_aspect_ratio=increase,crop=%d:%d,fps=%d,"
                      "trim=end_frame=%d,setpts=PTS-STARTPTS,format=yuv420p[v%d]"
                      % (i, GESTURE_W, GESTURE_H, GESTURE_W, GESTURE_H, GESTURE_FPS, end, i))
    if len(plan) == 1:
        chains.append("[v0]null[v]")
        return ";".join(chains)
    prev, elapsed = "[v0]", 0
    for i in range(1, len(plan)):
        elapsed += base_frames[i - 1]
        out_label = "[v]" if i == len(plan) - 1 else "[x%d]" % i
        chains.append("%s[v%d]xfade=transition=fade:duration=%.2f:offset=%.4f%s"
                      % (prev, i, XFADE_S, elapsed / float(GESTURE_FPS), out_label))
        prev = out_label
    return ";".join(chains)


def run_command(cmd, cwd=None, env=None, log=None, on_progress=None, timeout=None):
    """Run one command, append its combined output to `log` and report the last tqdm 'NN%' seen.

    Returns the exit code (-9 when the timeout killed it). MuseTalk swallows some of its own errors and still exits 0
    (on a still image it prints "name 'save_dir_full' is not defined" after the MP4 is written), so callers must check
    the output file itself instead of trusting the code - as the one-click pack does.
    """
    fh = open(log, "a", encoding="utf-8", errors="replace") if log else None
    if fh:
        fh.write("\n$ " + " ".join(str(c) for c in cmd) + "\n")
        fh.flush()
    proc = subprocess.Popen([str(c) for c in cmd], cwd=str(cwd) if cwd else None, env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)

    def pump():
        buf = b""
        while True:
            chunk = proc.stdout.read1(4096) if hasattr(proc.stdout, "read1") else proc.stdout.read(256)
            if not chunk:
                break
            if fh:
                fh.write(chunk.decode("utf-8", "replace"))
                fh.flush()
            buf += chunk
            parts = re.split(rb"[\r\n]", buf)
            buf = parts.pop()[-200:]
            if on_progress:
                for p in parts:
                    found = _PCT.findall(p)
                    if found:
                        try:
                            on_progress(min(100, int(found[-1])))
                        except Exception:
                            pass

    reader = threading.Thread(target=pump, daemon=True)
    reader.start()
    try:
        code = proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
        code = -9
    reader.join(timeout=5)
    if fh:
        fh.close()
    return code


class MuseTalkWorker:
    """In-memory job table + one GPU worker thread. Jobs run one at a time; files live under jobs_dir/<job id>/."""

    def __init__(self, jobs_dir, repo_dir, ffmpeg_bin, runner=None, token="", max_queue=4,
                 timeout_s=JOB_TIMEOUT, keep_jobs=KEEP_JOBS, max_side=MAX_SIDE, tts_runner=None, tts_timeout=TTS_TIMEOUT,
                 qwen_clone_runner=None):
        self.jobs_dir = Path(jobs_dir)
        self.repo_dir = Path(repo_dir)
        self.ffmpeg_bin = Path(ffmpeg_bin)
        self.runner = runner                # runner(job_id, work_dir, spec, progress(stage, pct)) -> Path of the final mp4
        self.tts_runner = tts_runner        # injectable test hook for ordinary TTS
        self.qwen_clone_runner = qwen_clone_runner  # injectable test hook for the Dain clone: runner(script, out_mp3)
        self.tts_timeout = tts_timeout
        self.token = token or ""
        self.timeout_s = timeout_s
        self.keep_jobs = keep_jobs
        self.max_side = max_side
        self.jobs = OrderedDict()
        self.queue = queue.Queue(maxsize=max_queue)
        self.lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="musetalk-worker", daemon=True)

    # ---- lifecycle ---------------------------------------------------------------------------------------------------
    def start(self):
        self._thread.start()
        return self

    def close(self):
        self._stop.set()

    def _loop(self):
        while not self._stop.is_set():
            try:
                job_id, spec = self.queue.get(timeout=0.5)
            except queue.Empty:
                continue
            self._run_job(job_id, spec)

    # ---- job table ---------------------------------------------------------------------------------------------------
    def _set(self, job_id, **kw):
        with self.lock:
            job = self.jobs.get(job_id)
            if job is not None:
                job.update(kw)

    def _progress(self, job_id, stage, pct):
        pct = max(0, min(100, int(pct)))
        with self.lock:
            job = self.jobs.get(job_id)
            if job is not None and pct >= job["progress"]:
                job["stage"] = stage or job["stage"]
                job["progress"] = pct

    def public(self, job_id):
        with self.lock:
            job = self.jobs.get(job_id)
            if job is None:
                return None
            job = dict(job)
        now = time.time()
        start = job.get("started") or job.get("created")
        end = job.get("finished") or now
        return {"id": job_id, "status": job["status"], "stage": job["stage"], "progress": job["progress"], "kind": job["kind"],
                "error": job.get("error"), "elapsed": round(max(0.0, end - start), 1) if start else 0.0, "bytes": job.get("bytes") or 0,
                "srt": bool(job.get("srt"))}

    def output_path(self, job_id):
        with self.lock:
            job = self.jobs.get(job_id)
            out = job.get("output") if job and job.get("status") == "succeeded" else None
        return Path(out) if out else None

    def srt_path(self, job_id):
        with self.lock:
            job = self.jobs.get(job_id)
            out = job.get("srt_path") if job and job.get("status") == "succeeded" else None
        return Path(out) if out else None

    def _media_seconds(self, path):
        """Length of a finished video in seconds (read from ffmpeg's banner); 0.0 when it cannot be read."""
        ff = self._ffmpeg_exe()
        if ff is None:
            return 0.0
        try:
            res = subprocess.run([str(ff), "-hide_banner", "-i", str(path)], capture_output=True, text=True, timeout=30,
                                 encoding="utf-8", errors="replace")
        except Exception:
            return 0.0
        m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", res.stderr or "")
        return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)) if m else 0.0

    def health(self):
        with self.lock:
            busy = any(j["status"] in ("queued", "running") for j in self.jobs.values())
            n = len(self.jobs)
        return {"ok": True, "service": "musetalk", "engine": "musetalk-1.5", "version": "v15",
                "repo_ready": (self.repo_dir / "scripts" / "inference.py").is_file(),
                "ffmpeg_ready": self._ffmpeg_exe() is not None,
                "tts_ready": self.tts_runner is not None or edge_tts_available(),
                "supertonic_ready": supertonic_available(),
                # script-matched gesture assembly needs only ffmpeg (the clips arrive with the job)
                "gesture_ready": self._ffmpeg_exe() is not None,
                "gestures": list(GESTURE_NAMES),
                "busy": busy, "queued": self.queue.qsize(), "jobs": n}

    def _ffmpeg_exe(self):
        for name in ("ffmpeg.exe", "ffmpeg"):
            p = self.ffmpeg_bin / name
            if p.is_file():
                return p
        found = shutil.which("ffmpeg")
        return Path(found) if found else None

    # ---- submit ------------------------------------------------------------------------------------------------------
    def submit(self, fields, files):
        media = files.get("image") or files.get("video")
        if media is None:
            raise ApiError(422, "image file is required (a portrait photo or a loop video)")
        audio = files.get("audio")
        if audio is None:
            raise ApiError(422, "audio file is required")
        mname, mtype, mdata = media
        aname, atype, adata = audio
        if not mdata:
            raise ApiError(422, "image: empty file")
        if not adata:
            raise ApiError(422, "audio: empty file")
        kind, mext = _media_kind(mname, mtype)
        aext = _audio_ext(aname, atype)
        limit = MAX_IMAGE_BYTES if kind == "image" else MAX_VIDEO_BYTES
        if len(mdata) > limit:
            raise ApiError(413, "image: too large (%s max %d MB)" % (kind, limit // (1024 * 1024)))
        if len(adata) > MAX_AUDIO_BYTES:
            raise ApiError(413, "audio: too large (max %d MB)" % (MAX_AUDIO_BYTES // (1024 * 1024)))
        fps = _int_field(fields, "fps", DEFAULT_FPS, 1, 60)
        batch = _int_field(fields, "batch_size", DEFAULT_BATCH, 1, 16)
        bitrate = (fields.get("bitrate") or "").strip()
        if bitrate and not _BITRATE.match(bitrate):
            raise ApiError(422, "bitrate must look like 4M or 2500k")
        script = (fields.get("script") or "").strip()
        if len(script) > MAX_SCRIPT_CHARS:
            raise ApiError(422, "script is too long (max %d characters)" % MAX_SCRIPT_CHARS)
        gesture_files = {}
        gesture_total = 0
        for field, part in files.items():
            if not field.startswith("gesture_"):
                continue
            name = field[len("gesture_"):]
            if name not in GESTURE_NAMES:
                raise ApiError(422, "gesture_%s: unknown gesture (one of %s)" % (name, "/".join(GESTURE_NAMES)))
            gname, gtype, gdata = part
            if not gdata:
                raise ApiError(422, "gesture_%s: empty file" % name)
            gkind, gext = _media_kind(gname, gtype)
            if gkind != "video":
                raise ApiError(422, "gesture_%s: must be a video clip (.mp4 .mov .webm .m4v)" % name)
            if len(gdata) > MAX_GESTURE_BYTES:
                raise ApiError(413, "gesture_%s: too large (max %d MB)" % (name, MAX_GESTURE_BYTES // (1024 * 1024)))
            gesture_total += len(gdata)
            gesture_files[name] = ("gesture_%s%s" % (name, gext), gdata)
        if gesture_total > MAX_GESTURES_TOTAL_BYTES:
            raise ApiError(413, "gestures: too large in total (max %d MB)" % (MAX_GESTURES_TOTAL_BYTES // (1024 * 1024)))
        if not script or kind != "video":
            gesture_files = {}      # nothing to plan against / no loop to replace: plain loop (or photo) behaviour

        job_id = secrets.token_hex(16)
        work = self.jobs_dir / job_id
        work.mkdir(parents=True, exist_ok=True)
        media_file, audio_file = "upload" + mext, "audio" + aext
        (work / media_file).write_bytes(mdata)
        (work / audio_file).write_bytes(adata)
        for filename, gdata in gesture_files.values():
            (work / filename).write_bytes(gdata)
        want_srt = bool(script) and str(fields.get("srt") or "").strip().lower() in ("1", "true", "on", "yes")
        spec = {"kind": kind, "media": media_file, "audio": audio_file, "fps": fps, "bitrate": bitrate, "batch_size": batch,
                "script": script, "srt": want_srt, "gestures": {name: filename for name, (filename, _d) in gesture_files.items()},
                "meta": {"anchor": _label_field(fields, "anchor_label"), "voice": _label_field(fields, "voice_label")}}
        with self.lock:
            self.jobs[job_id] = {"status": "queued", "stage": "queued", "progress": 0, "kind": kind, "error": None,
                                 "created": time.time(), "started": None, "finished": None, "output": None, "bytes": 0,
                                 "srt": want_srt, "srt_path": None}
        try:
            self.queue.put_nowait((job_id, spec))
        except queue.Full:
            with self.lock:
                self.jobs.pop(job_id, None)
            shutil.rmtree(work, ignore_errors=True)
            raise ApiError(429, "busy, try again later")
        return {"id": job_id, "status": "queued", "kind": kind, "gestures": sorted(gesture_files)}

    # ---- script to voice (Supertonic Korean female voices / edge-tts) ------------------------------------------------
    def tts(self, script, voice, rate=None, pitch=None, preset=None):
        """Speak `script` and return the MP3 bytes.

        With a preset id the preset is authoritative: the four Korean female presets are four different
        Supertonic 3 voices (F3/F2/F4/F5) when the supertonic package is installed, and fall back to the plain
        SunHiNeural voice (the preset's rate/pitch only) when it is not. The old formant (timbre) shift is OFF
        (TIMBRE_SHIFT = False): it distorted the voice. Without a preset this is the plain edge-tts call it always was.
        """
        script = (script or "").strip()
        if not script:
            raise ApiError(422, "script is required")
        if len(script) > MAX_SCRIPT_CHARS:
            raise ApiError(422, "script is too long (max %d characters)" % MAX_SCRIPT_CHARS)
        preset = (preset or "").strip()
        spec = None
        if preset:
            spec = PRESET_BY_ID.get(preset)
            if spec is None:
                raise ApiError(422, "preset must be one of: %s" % ", ".join(sorted(PRESET_BY_ID)))
            voice, rate, pitch = spec["voice"], spec["rate"], spec["pitch"]
            if spec.get("clone_engine") == "qwen3_tts":
                return self._tts_clone(script, spec["id"])
        voice = (voice or "").strip() or DEFAULT_VOICE
        if voice not in VOICE_IDS:
            raise ApiError(422, "voice must be a real edge-tts voice: %s" % ", ".join(sorted(VOICE_IDS)))
        rate, pitch = _rate_field(rate), _pitch_field(pitch)
        use_supertonic = bool(spec and spec["engine"] == "supertonic"
                              and self.tts_runner is None and supertonic_available())
        if not use_supertonic and self.tts_runner is None and not edge_tts_available():
            raise ApiError(503, "edge-tts is not installed on this PC. Run: %s" % EDGE_TTS_HINT)
        work = self.jobs_dir / "tts" / secrets.token_hex(8)
        work.mkdir(parents=True, exist_ok=True)
        out = work / "voice.mp3"
        try:
            try:
                if use_supertonic:
                    wav = work / "voice.wav"
                    self._run_supertonic(script, spec, rate, wav)
                    self._ffmpeg_convert(wav, out, None, int(spec.get("pitch_shift", 0)) if spec else 0)
                else:
                    runner = self.tts_runner or self._run_edge_tts
                    runner(script, voice, rate, pitch, out)
                    factor = float(spec["timbre"]) if (spec and TIMBRE_SHIFT) else 1.0
                    if factor != 1.0:
                        shifted = work / "voice-shifted.mp3"
                        self._ffmpeg_convert(out, shifted, factor)
                        shifted.replace(out)
            except ApiError:
                raise
            except Exception:
                raise ApiError(502, "tts synthesis failed (check the network connection on the PC)")
            if not out.is_file() or out.stat().st_size < MIN_MP3_BYTES:
                raise ApiError(502, "tts produced no audio")
            return out.read_bytes()
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def _clone_cache_key(self, backend, script, voice="dain"):
        ref = _cosy_reference(voice) if backend == "cosyvoice3" else _qwen_tts_reference()
        st = ref.stat()
        return hashlib.sha256(("%s|%s|%s|%d|%d|%s" % (backend, voice, ref.name, st.st_size, int(st.st_mtime), script)).encode("utf-8")).hexdigest()

    def _tts_clone(self, script, voice="dain"):
        """Cloned voice: pick the engine (DAIN_CLONE_BACKEND), reuse an identical earlier result, return MP3 bytes."""
        if self.qwen_clone_runner is not None:       # test hook: no engine, no cache
            return self._tts_qwen_clone(script)
        backend = _clone_backend()
        if backend not in ("cosyvoice3", "qwen3_tts"):
            raise ApiError(503, "DAIN_CLONE_BACKEND must be cosyvoice3 or qwen3_tts")
        if backend == "qwen3_tts" and voice != "dain":
            raise ApiError(503, "Only Dain has a Qwen3-TTS clone; the other voices need the CosyVoice 3 engine")
        avail = cosy_available(voice) if backend == "cosyvoice3" else qwen_tts_available()
        if not avail:
            label = "CosyVoice 3" if backend == "cosyvoice3" else "Qwen3-TTS"
            raise ApiError(503, "Dain %s clone engine is not available on this PC (model, python or private reference missing)" % label
                           if voice == "dain" else
                           "The %s voice %s clone engine is not available on this PC (model, python or private reference missing)" % (voice, label))
        preview = None
        if script == PREVIEW_SCRIPT:
            preview = self.jobs_dir / "voice_previews" / ("%s_%s.mp3" % (voice, self._clone_cache_key(backend, script, voice)[:16]))
            if preview.is_file() and preview.stat().st_size >= MIN_MP3_BYTES:
                return preview.read_bytes()
        cache = self.jobs_dir / "tts_cache"
        path = cache / (self._clone_cache_key(backend, script, voice) + ".mp3")
        if path.is_file() and path.stat().st_size >= MIN_MP3_BYTES:
            path.touch()
            return path.read_bytes()
        data = self._tts_cosy_clone(script, voice) if backend == "cosyvoice3" else self._tts_qwen_clone(script)
        if preview is not None:
            try:
                preview.parent.mkdir(parents=True, exist_ok=True)
                for old_preview in preview.parent.glob(voice + "_*.mp3"):   # a changed reference recording drops the old preview
                    old_preview.unlink(missing_ok=True)
                preview.write_bytes(data)
            except OSError:
                pass
        try:
            cache.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            old = sorted(cache.glob("*.mp3"), key=lambda p: p.stat().st_mtime, reverse=True)[40:]
            for p in old:
                p.unlink(missing_ok=True)
        except OSError:
            pass
        return data

    def _tts_cosy_clone(self, script, voice="dain"):
        """A cloned voice via the resident CosyVoice 3 worker; the worker frees the GPU itself after it has been idle."""
        work = self.jobs_dir / "tts" / secrets.token_hex(8)
        work.mkdir(parents=True, exist_ok=True)
        out = work / "voice.mp3"
        try:
            try:
                ff = self._ffmpeg_exe()
                _cosy_ensure_worker(self.jobs_dir, ff.parent if ff else None)
                wav_bytes = _cosy_call("POST", "/tts", body=json.dumps({"text": script, "voice": voice}).encode("utf-8"),
                                       timeout=float(os.environ.get("MUSETALK_COSY_TTS_TIMEOUT", "300")))
                wav = work / "voice.wav"
                wav.write_bytes(wav_bytes)
                self._ffmpeg_convert(wav, out, None, int(spec.get("pitch_shift", 0)) if spec else 0)
            except ApiError:
                raise
            except Exception:
                raise ApiError(502, "CosyVoice 3 clone synthesis failed (%s)" % voice)
            if not out.is_file() or out.stat().st_size < MIN_MP3_BYTES:
                raise ApiError(502, "tts produced no audio")
            return out.read_bytes()
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def _tts_qwen_clone(self, script):
        """Dain: speak `script` with the local Qwen3-TTS reference clone and return MP3 bytes.

        No silent fallback to another voice: when the engine is not installed the caller gets a 503."""
        if self.qwen_clone_runner is None and not qwen_tts_available():
            raise ApiError(503, "Dain Qwen3-TTS clone engine is not available on this PC "
                                "(check the local Qwen3-TTS model, python and the private reference audio)")
        work = self.jobs_dir / "tts" / secrets.token_hex(8)
        work.mkdir(parents=True, exist_ok=True)
        out = work / "voice.mp3"
        try:
            try:
                if self.qwen_clone_runner is not None:
                    self.qwen_clone_runner(script, out)
                else:
                    wav, txt = work / "voice.wav", work / "script.txt"
                    txt.write_text(script, encoding="utf-8")
                    cmd = [str(_qwen_tts_python()), str(QWEN_TTS_SCRIPT), "--model", str(_qwen_tts_model()),
                           "--reference", str(_qwen_tts_reference()), "--text-file", str(txt), "--output", str(wav)]
                    # the model loads in a short-lived subprocess so its GPU memory is free again before lip-sync
                    code = run_command(cmd, log=work / "qwen_tts.log",
                                       timeout=float(os.environ.get("MUSETALK_QWEN_TTS_TIMEOUT", "600")))
                    if code != 0:
                        raise RuntimeError("qwen3-tts exited %s" % code)
                    self._ffmpeg_convert(wav, out, None, int(spec.get("pitch_shift", 0)) if spec else 0)
            except ApiError:
                raise
            except Exception:
                raise ApiError(502, "Dain Qwen3-TTS clone synthesis failed")
            if not out.is_file() or out.stat().st_size < MIN_MP3_BYTES:
                raise ApiError(502, "tts produced no audio")
            return out.read_bytes()
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def _run_supertonic(self, script, spec, rate, out_wav):
        """Supertonic 3 (style F2..F5) in this interpreter; speed follows the preset rate."""
        speed = max(0.7, min(1.6, 1.05 * (1.0 + int(rate.rstrip("%")) / 100.0)))
        cmd = [sys.executable, "-c", _SUPERTONIC_CODE, spec["style"], "%.3f" % speed, str(out_wav), script]
        # first run downloads the ~400 MB model, so allow far longer than an edge-tts call
        code = run_command(cmd, log=Path(out_wav).parent / "supertonic.log",
                           timeout=max(self.tts_timeout, 600.0))
        if code != 0:
            raise RuntimeError("supertonic exited %s" % code)

    def _ffmpeg_convert(self, src, dst, timbre_factor, pitch_shift=0):
        """Convert src to an MP3 at dst, applying the formant (timbre) shift when a factor is given."""
        ff = self._ffmpeg_exe()
        if ff is None:
            raise RuntimeError("ffmpeg not found in %s" % self.ffmpeg_bin)
        filters = [timbre_filter(timbre_factor)] if timbre_factor else []
        if pitch_shift:
            factor = 2 ** (pitch_shift / 12.0)
            shift = "asetrate=44100*%.6f,aresample=44100,atempo=%.6f" % (factor, 1.0 / factor)
            filters = [",".join(filters + [shift])] if filters else [shift]
        for attempt in (filters, [timbre_filter_fallback(timbre_factor)] if timbre_factor else []):
            cmd = [str(ff), "-y", "-v", "error", "-i", str(src)]
            if attempt:
                cmd += ["-af", attempt[0]]
            cmd += ["-codec:a", "libmp3lame", "-b:a", "64k", str(dst)]
            if run_command(cmd, log=Path(dst).parent / "ffmpeg-tts.log", timeout=120) == 0 \
                    and Path(dst).is_file() and Path(dst).stat().st_size >= MIN_MP3_BYTES:
                return
        raise RuntimeError("ffmpeg voice conversion failed")

    def _run_edge_tts(self, script, voice, rate, pitch, out_path):
        """edge_tts.Communicate(text, voice, rate=rate, pitch=pitch).save(out) in this interpreter (stdlib worker)."""
        out_path = Path(out_path)
        cmd = [sys.executable, "-c", _EDGE_TTS_CODE, voice, rate, pitch, str(out_path), script]
        code = run_command(cmd, log=out_path.parent / "tts.log", timeout=self.tts_timeout)
        if code != 0:
            raise RuntimeError("edge-tts exited %s" % code)

    # ---- worker ------------------------------------------------------------------------------------------------------
    def _run_job(self, job_id, spec):
        work = self.jobs_dir / job_id
        self._set(job_id, status="running", stage="prepare", progress=3, started=time.time())
        if self.runner is None and self.qwen_clone_runner is None:
            cosy_release()      # lip-sync needs the GPU: the resident voice worker lets go of it first
        try:
            runner = self.runner or self._run_muse
            out = Path(runner(job_id, work, spec, lambda stage, pct: self._progress(job_id, stage, pct)))
            if not out.is_file() or out.stat().st_size < MIN_MP4_BYTES:
                raise RuntimeError("no output video produced")
            srt_text, srt_file = "", None
            if spec.get("srt"):     # the SRT is half of a pair: when it cannot be built the job fails instead of finishing with one file
                srt_text = build_srt(spec.get("script") or "", self._media_seconds(out))
                if not srt_text:
                    raise RuntimeError("subtitles could not be built")
                srt_file = work / "subtitles.srt"
                srt_file.write_bytes(srt_text.encode("utf-8"))      # bytes: the same LF text on every OS
            self._set(job_id, status="succeeded", stage="done", progress=100, output=str(out), finished=time.time(), bytes=out.stat().st_size,
                      srt_path=str(srt_file) if srt_file else None)
            try:
                self._library_add(job_id, spec, out, srt_text)
            except Exception:   # keeping a copy must never fail a finished video
                pass
        except Exception as exc:   # the type name only: no details are sent to the browser
            self._set(job_id, status="failed", stage="failed", error=type(exc).__name__, finished=time.time())
        finally:
            self._evict()

    # ---- library: finished videos kept for LIBRARY_DAYS (a copy outside the per-job folders) ---------------------------
    def _library_dir(self):
        return self.jobs_dir / "library"

    def _library_add(self, job_id, spec, out, srt_text=""):
        """Keep the video (and its SRT) as one pair: every file is written under a .part name first and the .json record
        goes in last, so a half-written pair is never listed; a failure removes whatever was written."""
        lib = self._library_dir()
        lib.mkdir(parents=True, exist_ok=True)
        written = []
        try:
            if srt_text:
                (lib / (job_id + ".srt.part")).write_bytes(srt_text.encode("utf-8"))
                (lib / (job_id + ".srt.part")).replace(lib / (job_id + ".srt"))
                written.append(lib / (job_id + ".srt"))
            shutil.copyfile(out, lib / (job_id + ".mp4.part"))
            (lib / (job_id + ".mp4.part")).replace(lib / (job_id + ".mp4"))
            written.append(lib / (job_id + ".mp4"))
            meta = spec.get("meta") or {}
            info = {"id": job_id, "finished": time.time(), "bytes": Path(out).stat().st_size, "kind": spec.get("kind"),
                    "script": (spec.get("script") or "")[:80], "anchor": meta.get("anchor", ""), "voice": meta.get("voice", ""),
                    "srt": bool(srt_text)}
            (lib / (job_id + ".json.part")).write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
            (lib / (job_id + ".json.part")).replace(lib / (job_id + ".json"))
        except Exception:
            for f in written + [lib / (job_id + ext) for ext in (".srt.part", ".mp4.part", ".json.part")]:
                f.unlink(missing_ok=True)
            raise
        self._library_prune()

    def _library_prune(self):
        lib = self._library_dir()
        if not lib.is_dir():
            return
        cutoff = time.time() - LIBRARY_DAYS * 86400
        for meta_file in lib.glob("*.json"):
            try:
                finished = float(json.loads(meta_file.read_text(encoding="utf-8")).get("finished") or 0)
            except Exception:
                finished = meta_file.stat().st_mtime
            if finished < cutoff:
                for ext in (".json", ".mp4", ".srt"):     # a pair goes together
                    (lib / (meta_file.stem + ext)).unlink(missing_ok=True)
        for f in lib.iterdir():      # leftovers without a record (a write that was cut off) are dropped after an hour
            if f.is_file() and not (lib / (f.name.split(".")[0] + ".json")).is_file() and time.time() - f.stat().st_mtime > 3600:
                f.unlink(missing_ok=True)

    def library_list(self):
        lib = self._library_dir()
        self._library_prune()
        items = []
        for meta_file in lib.glob("*.json") if lib.is_dir() else []:
            try:
                info = json.loads(meta_file.read_text(encoding="utf-8"))
            except Exception:
                continue
            if not re.fullmatch(r"[0-9a-f]{32}", str(info.get("id", ""))) or not (lib / (info["id"] + ".mp4")).is_file():
                continue
            if info.get("srt") and not (lib / (info["id"] + ".srt")).is_file():
                continue        # the pair is incomplete: not listed
            items.append({"id": info.get("id"), "finished": info.get("finished"), "bytes": info.get("bytes"), "script": info.get("script"),
                          "anchor": info.get("anchor"), "voice": info.get("voice"), "kind": info.get("kind"), "srt": bool(info.get("srt"))})
        return sorted(items, key=lambda i: i.get("finished") or 0, reverse=True)

    def library_path(self, job_id):
        if not re.fullmatch(r"[0-9a-f]{32}", job_id or ""):
            return None
        p = self._library_dir() / (job_id + ".mp4")
        return p if p.is_file() else None

    def library_srt_path(self, job_id):
        if not re.fullmatch(r"[0-9a-f]{32}", job_id or ""):
            return None
        p = self._library_dir() / (job_id + ".srt")
        return p if p.is_file() and self.library_path(job_id) is not None else None

    def _evict(self):
        drop = []
        with self.lock:
            if len(self.jobs) <= self.keep_jobs:
                return
            for jid, job in self.jobs.items():
                if len(self.jobs) - len(drop) <= self.keep_jobs:
                    break
                if job["status"] in ("succeeded", "failed"):
                    drop.append(jid)
            for jid in drop:
                self.jobs.pop(jid, None)
        for jid in drop:
            shutil.rmtree(self.jobs_dir / jid, ignore_errors=True)


    def _assemble_gesture_base(self, ff, work, spec, voice, log):
        """Assemble the script-matched base video (720x960, 24 fps, exactly the audio length) or return None.

        Each planned segment loops/trims its clip (neutral = the uploaded loop) and is normalised before the
        xfade chain joins them with a XFADE_S (0.4 s) dissolve instead of a hard concat cut. Every segment except
        the last carries the dissolve overlap, so the result still lasts exactly the audio length. A single
        segment has nothing to dissolve and returns None (the caller keeps the plain loop source).
        """
        gestures = spec.get("gestures") or {}
        if not gestures or not (spec.get("script") or "").strip():
            return None
        try:
            with wave.open(str(voice), "rb") as wav:
                duration = wav.getnframes() / float(wav.getframerate())
        except Exception:
            return None
        if duration <= 0:
            return None
        plan = plan_gestures(spec["script"], duration, gestures.keys())
        if len(plan) < 2 or all(g == "neutral" for g, _ in plan):
            return None
        total_frames = max(1, int(round(duration * GESTURE_FPS)))
        base_frames, used = [], 0
        for i, (_g, secs) in enumerate(plan):
            n = total_frames - used if i == len(plan) - 1 else max(1, int(round(secs * GESTURE_FPS)))
            base_frames.append(n)
            used += n
        cmd = [ff, "-y", "-v", "error"]
        for gesture, _secs in plan:
            src = work / (spec["media"] if gesture == "neutral" else gestures[gesture])
            cmd += ["-stream_loop", "-1", "-i", src]
        base = work / "in_gesture.mp4"
        cmd += ["-filter_complex", _gesture_filter_graph(plan, base_frames), "-map", "[v]", "-an", "-c:v", "libx264",
                "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", "-r", str(GESTURE_FPS),
                "-frames:v", str(total_frames), "-movflags", "+faststart", base]
        try:
            code = run_command(cmd, log=log, timeout=600)
        except Exception:
            return None
        if code != 0 or not base.is_file() or base.stat().st_size == 0:
            return None
        try:
            (work / "gesture_plan.json").write_text(
                json.dumps({"duration": round(duration, 3), "xfade": XFADE_S,
                            "plan": [{"gesture": g, "seconds": secs} for g, secs in plan]},
                           ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError:
            pass
        return base

    def _run_muse(self, job_id, work, spec, progress):
        """The real runner: ffmpeg prepares ASCII-only inputs, MuseTalk 1.5 re-draws the mouth, the MP4 is finished."""
        ff = self._ffmpeg_exe()
        if ff is None:
            raise RuntimeError("ffmpeg not found in %s" % self.ffmpeg_bin)
        env = dict(os.environ)
        env["PATH"] = str(self.ffmpeg_bin) + os.pathsep + env.get("PATH", "")
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"

        # 1) ASCII-only, MuseTalk-friendly inputs under the job folder (OpenCV on Windows cannot read Korean paths)
        media = work / spec["media"]
        audio = work / spec["audio"]
        prep_log = work / "prepare.log"
        if spec["kind"] == "image":
            source = work / "in.png"
            run_command([ff, "-y", "-v", "error", "-i", media, "-frames:v", "1", source], log=prep_log, timeout=120)
        else:
            source = work / "in.mp4"
            cmd = [ff, "-y", "-v", "error", "-i", media, "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p"]
            if self.max_side and self.max_side > 0:
                cmd += ["-vf", _OUTPUT_FILTER % (self.max_side, self.max_side)]
            cmd += ["-movflags", "+faststart", source]
            run_command(cmd, log=prep_log, timeout=600)
        if not source.is_file() or source.stat().st_size == 0:
            raise RuntimeError("%s conversion failed" % spec["kind"])
        voice = work / "voice.wav"
        run_command([ff, "-y", "-v", "error", "-i", audio, "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", voice], log=prep_log, timeout=300)
        if not voice.is_file() or voice.stat().st_size == 0:
            raise RuntimeError("audio conversion failed")
        if spec["kind"] == "video":
            # script-matched gestures: replace the looping source with the assembled base when possible;
            # on any failure _assemble_gesture_base returns None and the plain loop above is used unchanged
            assembled = self._assemble_gesture_base(ff, work, spec, voice, prep_log)
            if assembled is not None:
                source = assembled

        # 2) MuseTalk 1.5 inference (same command as the verified one-click pack; video input keeps its own fps)
        cfg = work / "inference.yaml"
        cfg.write_text('task_0:\n video_path: "%s"\n audio_path: "%s"\n result_name: "%s.mp4"\n'
                       % (source.as_posix(), voice.as_posix(), job_id), encoding="utf-8")
        results = work / "results"
        raw = results / "v15" / ("%s.mp4" % job_id)
        base = [sys.executable, "-m", "scripts.inference", "--inference_config", cfg, "--result_dir", results,
                "--unet_model_path", os.path.join("models", "musetalkV15", "unet.pth"),
                "--unet_config", os.path.join("models", "musetalkV15", "musetalk.json"),
                "--version", "v15", "--fps", spec["fps"], "--use_float16", "--batch_size", spec["batch_size"],
                "--ffmpeg_path", self.ffmpeg_bin]
        inf_log = work / "inference.log"
        progress("inference", 10)
        on_pct = lambda p: progress("inference", 10 + int(p * 0.8))
        code = run_command(base, cwd=self.repo_dir, env=env, log=inf_log, on_progress=on_pct, timeout=self.timeout_s)
        if (not raw.is_file() or raw.stat().st_size < MIN_MP4_BYTES) and spec["batch_size"] > OOM_BATCH and _log_has_oom(inf_log):
            smaller = [OOM_BATCH if i > 0 and base[i - 1] == "--batch_size" else v for i, v in enumerate(base)]
            code = run_command(smaller, cwd=self.repo_dir, env=env, log=inf_log, on_progress=on_pct, timeout=self.timeout_s)
        if not raw.is_file() or raw.stat().st_size < MIN_MP4_BYTES:
            raise RuntimeError("musetalk produced no video (exit %s)" % code)

        # 3) finish: keep MuseTalk's CRF 18 MP4, or re-encode at the requested bitrate; +faststart for web playback
        progress("encode", 92)
        out = work / "out.mp4"
        if spec.get("bitrate"):
            run_command([ff, "-y", "-v", "error", "-i", raw, "-c:v", "libx264", "-preset", "medium", "-b:v", spec["bitrate"],
                         "-maxrate", spec["bitrate"], "-bufsize", _bufsize(spec["bitrate"]), "-c:a", "copy", "-movflags", "+faststart", out],
                        log=prep_log, timeout=600)
            if not out.is_file() or out.stat().st_size < MIN_MP4_BYTES:
                raise RuntimeError("bitrate encode failed")
        else:
            shutil.move(str(raw), str(out))
        return out


def _log_has_oom(log_path):
    try:
        text = Path(log_path).read_text(encoding="utf-8", errors="replace").lower()
    except OSError:
        return False
    return "out of memory" in text


class Handler(http.server.BaseHTTPRequestHandler):
    server_version = "MuseTalkWorker/1.0"
    protocol_version = "HTTP/1.1"

    @property
    def worker(self):
        return self.server.worker   # type: ignore[attr-defined]

    def log_message(self, *args):
        pass

    def _send(self, code, body, ctype="application/json", extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if self.close_connection:
            self.send_header("Connection", "close")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _json(self, code, obj):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"))

    def _send_file(self, path, filename, ctype="video/mp4"):
        size = path.stat().st_size
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(size))
        self.send_header("Content-Disposition", 'inline; filename="%s"' % filename)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            with open(path, "rb") as fh:
                while True:
                    chunk = fh.read(1024 * 1024)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _authorized(self):
        token = self.worker.token
        if not token:
            return True
        got = self.headers.get("X-Local-Token") or ""
        return hmac.compare_digest(got, token)

    def do_GET(self):
        try:
            path = self.path.split("?", 1)[0]
            if path == "/health":
                return self._json(200, self.worker.health())
            if path == "/library" or re.fullmatch(r"/library/[0-9a-f]{32}(/subtitles)?", path):
                if not self._authorized():
                    return self._json(401, {"detail": "token required"})
                if path == "/library":
                    return self._json(200, {"days": LIBRARY_DAYS, "items": self.worker.library_list()})
                if path.endswith("/subtitles"):
                    kept_id = path.split("/")[2]
                    srt = self.worker.library_srt_path(kept_id)
                    if srt is None:
                        return self._json(404, {"detail": "not found"})
                    return self._send_file(srt, "musetalk_%s.srt" % kept_id[:8], "text/plain; charset=utf-8")
                kept = self.worker.library_path(path.rsplit("/", 1)[1])
                if kept is None:
                    return self._json(404, {"detail": "not found"})
                return self._send_file(kept, "musetalk_%s.mp4" % path.rsplit("/", 1)[1][:8])
            m = re.fullmatch(r"/jobs/([0-9a-f]{32})(/output|/subtitles)?", path)
            if not m:
                return self._json(404, {"detail": "not found"})
            if not self._authorized():
                return self._json(401, {"detail": "token required"})
            job = self.worker.public(m.group(1))
            if job is None:
                return self._json(404, {"detail": "unknown job"})
            if not m.group(2):
                return self._json(200, job)
            if job["status"] != "succeeded":
                return self._json(409, {"detail": "not ready", "status": job["status"]})
            if m.group(2) == "/subtitles":
                srt = self.worker.srt_path(m.group(1))
                if srt is None or not srt.is_file():
                    return self._json(404, {"detail": "no subtitles for this job"})
                return self._send_file(srt, "musetalk_%s.srt" % m.group(1)[:8], "text/plain; charset=utf-8")
            out = self.worker.output_path(m.group(1))
            if out is None or not out.is_file():
                return self._json(404, {"detail": "output missing"})
            return self._send_file(out, "musetalk_%s.mp4" % m.group(1)[:8])
        except Exception as exc:
            self._json(500, {"detail": type(exc).__name__})

    def do_POST(self):
        read_body = False
        try:
            path = self.path.split("?", 1)[0]
            if path not in ("/jobs", "/tts"):
                return self._json(404, {"detail": "not found"})
            if not self._authorized():
                # The multipart body has not been consumed; close this connection so keep-alive
                # cannot reinterpret the unread body as the next request.
                self.close_connection = True
                return self._json(401, {"detail": "token required"})
            try:
                length = int(self.headers.get("Content-Length") or "")
            except ValueError:
                self.close_connection = True
                return self._json(411, {"detail": "Content-Length required"})
            if length <= 0:
                self.close_connection = True
                return self._json(422, {"detail": "empty body"})
            if length > (MAX_BODY_BYTES if path == "/jobs" else MAX_TTS_BODY_BYTES):
                self.close_connection = True
                # Drain modest rejected bodies before closing; otherwise Windows may reset the socket
                # while the client is still waiting for the 413 response.
                if length <= 1024 * 1024:
                    self.rfile.read(length)
                return self._json(413, {"detail": "request too large"})
            ctype = self.headers.get("Content-Type", "")
            if not ctype.lower().startswith("multipart/form-data"):
                self.close_connection = True
                return self._json(415, {"detail": "multipart/form-data required"})
            body = self.rfile.read(length)
            read_body = True
            fields, files = parse_multipart(body, ctype)
            if path == "/tts":
                audio = self.worker.tts(fields.get("script"), fields.get("voice"), fields.get("rate"), fields.get("pitch"), fields.get("preset"))
                return self._send(200, audio, "audio/mpeg", {"Content-Disposition": 'inline; filename="tts.mp3"'})
            return self._json(200, self.worker.submit(fields, files))
        except ApiError as exc:
            self._json(exc.status, {"detail": exc.message})
        except ValueError:
            self._json(400, {"detail": "bad multipart body"})
        except Exception as exc:
            self._json(500, {"detail": type(exc).__name__})
        finally:
            if not read_body:   # an unread request body would corrupt the next request on a keep-alive connection
                self.close_connection = True


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def make_server(worker, host=DEFAULT_HOST, port=DEFAULT_PORT):
    server = Server((host, port), Handler)
    server.worker = worker
    return server


def build_worker(root=None, host=DEFAULT_HOST, port=DEFAULT_PORT, token="", **kw):
    root = Path(root) if root else Path(os.environ.get("MUSETALK_ROOT", DEFAULT_ROOT))
    return MuseTalkWorker(jobs_dir=root / "musetalk_service" / "jobs", repo_dir=root / "MuseTalk", ffmpeg_bin=root / "ffmpeg" / "bin",
                          token=token, **kw).start()


def main(argv=None):
    ap = argparse.ArgumentParser(description="MuseTalk 1.5 lip-sync worker for Video Studio (port 8902)")
    ap.add_argument("--host", default=DEFAULT_HOST)
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    ap.add_argument("--token", default=os.environ.get("MUSETALK_SERVICE_TOKEN", ""))
    ap.add_argument("--root", default=os.environ.get("MUSETALK_ROOT", DEFAULT_ROOT))
    ap.add_argument("--jobs", default=os.environ.get("MUSETALK_JOBS", ""))
    ap.add_argument("--repo", default=os.environ.get("MUSETALK_REPO", ""))
    ap.add_argument("--ffmpeg", default=os.environ.get("MUSETALK_FFMPEG", ""))
    a = ap.parse_args(argv)
    root = Path(a.root)
    worker = MuseTalkWorker(jobs_dir=Path(a.jobs) if a.jobs else root / "musetalk_service" / "jobs",
                            repo_dir=Path(a.repo) if a.repo else root / "MuseTalk",
                            ffmpeg_bin=Path(a.ffmpeg) if a.ffmpeg else root / "ffmpeg" / "bin", token=a.token).start()
    server = make_server(worker, a.host, a.port)
    print("musetalk worker: http://%s:%d  root=%s" % (a.host, a.port, root), flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        worker.close()


if __name__ == "__main__":
    main()
