"""Home-PC agent: takes lip-sync video orders from NEXUS, makes the video + subtitles here, hands the pair back.

Only OUTBOUND requests leave this PC (NEXUS API over https); nothing here listens on a port and nothing opens the PC to the
internet. The user starts it by hand (and stops it with Ctrl+C); it is never started or registered automatically.

Flow per order (NEXUS /api/lipsync/*, workspace X-Api-Key):
  GET  /api/lipsync/orders          -> queued orders (expired ones are closed by the server)
  POST /api/lipsync/orders/claim    -> this PC owns the order
  local: /tts (script -> mp3) -> /jobs (loop video + mp3, srt=1) -> poll -> mp4 + srt   (MuseTalk service, port 8902)
  POST /api/lipsync/orders/upload   -> mp4, then srt (raw bodies; the server returns bytes + sha256)
  POST /api/lipsync/orders/result   -> only after BOTH files are uploaded; the order then waits for a person's approval
  POST /api/lipsync/orders/fail     -> any failure, with a short reason (never a secret, never a path)

Rules: an order without the rights confirmation is refused (cloned voices); the NEXUS key is read from the environment only
(never printed, never logged, never written); nothing is published here - approval and posting happen elsewhere.

Environment (PowerShell, typed by the user):
  $env:NEXUS_API_BASE   = 'https://<the NEXUS API host>'        (https only; http only for localhost tests)
  $env:NEXUS_API_KEY    = 'nxk_...'                              (workspace key from NEXUS settings)
  $env:MUSETALK_SERVICE_TOKEN = '<the token the MuseTalk service was started with>'
Run:  <venv python> tools\\local_musetalk\\nexus_agent.py            (loop, every 15 min)
      <venv python> tools\\local_musetalk\\nexus_agent.py --once     (one pass, then exit)
Standard library only.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import secrets
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

DEFAULT_INTERVAL = 15 * 60
DEFAULT_MUSE = "http://127.0.0.1:8902"
KEY_RE = re.compile(r"^nxk_[A-Za-z0-9_-]{40,}$")
ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,80}$")
JOB_TIMEOUT = 25 * 60
MAX_ORDERS_PER_PASS = 3
# Vercel refuses request bodies above ~4.5 MB (the NEXUS upload then answers 413). Long videos therefore ask the MuseTalk
# service for a lower final bitrate so the review copy fits. The TTS mp3 is 64 kbps (constant), which gives the length.
UPLOAD_BUDGET_BYTES = 3_800_000
TTS_MP3_BPS = 64_000
AUDIO_COPY_BPS = 64_000  # the service copies the audio track into the mp4


def upload_bitrate(audio_bytes: int) -> str:
    """Video bitrate (e.g. '125k') that keeps the finished mp4 under the upload budget; '' when no limit is needed."""
    duration = max(audio_bytes * 8 / TTS_MP3_BPS, 1.0)
    video_bps = int(UPLOAD_BUDGET_BYTES * 8 * 0.94 / duration) - AUDIO_COPY_BPS
    if video_bps >= 2_500_000:
        return ""
    return "%dk" % (max(video_bps, 80_000) // 1000)


class AgentError(Exception):
    """A failure whose message is safe to send to NEXUS as the order's failure reason."""


def log(msg: str) -> None:
    sys.stderr.write("%s agent %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg))
    sys.stderr.flush()


def _multipart(fields: dict, files: dict) -> tuple[bytes, str]:
    boundary = "----nexusagent" + secrets.token_hex(12)
    out = []
    for k, v in fields.items():
        out.append(("--%s\r\nContent-Disposition: form-data; name=\"%s\"\r\n\r\n%s\r\n" % (boundary, k, v)).encode("utf-8"))
    for k, (name, ctype, data) in files.items():
        out.append(("--%s\r\nContent-Disposition: form-data; name=\"%s\"; filename=\"%s\"\r\nContent-Type: %s\r\n\r\n"
                    % (boundary, k, name, ctype)).encode("utf-8"))
        out.append(data)
        out.append(b"\r\n")
    out.append(("--%s--\r\n" % boundary).encode("utf-8"))
    return b"".join(out), "multipart/form-data; boundary=" + boundary


def _http(method: str, url: str, headers: dict, body: bytes | None = None, timeout: float = 60.0) -> tuple[int, bytes, dict]:
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read(), dict(resp.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read(), dict(e.headers)


def _json_of(data: bytes) -> dict:
    try:
        obj = json.loads(data.decode("utf-8"))
        return obj if isinstance(obj, dict) else {}
    except Exception:
        return {}


class Agent:
    def __init__(self, nexus_base: str, api_key: str, site_dir, muse_url: str = DEFAULT_MUSE, muse_token: str = "",
                 poll_seconds: float = 3.0, job_timeout: float = JOB_TIMEOUT):
        base = (nexus_base or "").strip().rstrip("/")
        parsed = urllib.parse.urlparse(base)
        local = parsed.hostname in ("127.0.0.1", "localhost", "::1")
        if parsed.scheme != "https" and not (parsed.scheme == "http" and local):
            raise SystemExit("NEXUS_API_BASE must be an https URL (http is allowed only for localhost tests).")
        if not KEY_RE.fullmatch(api_key or ""):
            raise SystemExit("NEXUS_API_KEY is missing or is not a workspace key (nxk_...).")
        self.base = base
        self._key = api_key
        self.site = Path(site_dir)
        self.muse = muse_url.rstrip("/")
        self.muse_token = muse_token
        self.poll = poll_seconds
        self.job_timeout = job_timeout

    # ---- NEXUS (outbound only) -------------------------------------------------------------------------------
    def _nx(self, method, path, payload=None, raw=None, ctype=None, timeout=120.0):
        headers = {"X-Api-Key": self._key, "Accept": "application/json"}
        body = None
        if raw is not None:
            body, headers["Content-Type"] = raw, ctype or "application/octet-stream"
        elif payload is not None:
            body, headers["Content-Type"] = json.dumps(payload).encode("utf-8"), "application/json"
        status, data, _h = _http(method, self.base + path, headers, body, timeout)
        if status >= 300:
            detail = str(_json_of(data).get("detail") or "")[:120]
            raise AgentError("NEXUS %s %s -> %d %s" % (method, path.split("?")[0], status, detail))
        return _json_of(data)

    # ---- local MuseTalk service ------------------------------------------------------------------------------
    def _mt(self, method, path, body=None, ctype=None, timeout=120.0):
        headers = {"X-Local-Token": self.muse_token}
        if ctype:
            headers["Content-Type"] = ctype
        status, data, h = _http(method, self.muse + path, headers, body, timeout)
        return status, data, h

    def muse_ready(self) -> bool:
        try:
            status, data, _h = self._mt("GET", "/health", timeout=5)
        except Exception:
            return False
        return status == 200 and bool(_json_of(data).get("ok"))

    # ---- announcer lookup --------------------------------------------------------------------------------------
    def announcer(self, announcer_id: str) -> dict:
        if not ID_RE.fullmatch(announcer_id or ""):
            raise AgentError("announcer id is invalid")
        doc = json.loads((self.site / "assets" / "announcers" / "announcers.json").read_text(encoding="utf-8"))
        items = []
        for v in (doc.values() if isinstance(doc, dict) else doc):
            if isinstance(v, list):
                items += [i for i in v if isinstance(i, dict)]
        for it in items:
            if it.get("id") == announcer_id:
                return it
        raise AgentError("announcer not found: %s" % announcer_id)

    def loop_bytes(self, item: dict) -> tuple[str, bytes]:
        loop = str(item.get("loop") or "")
        if not loop or ".." in loop.replace("\\", "/").split("/"):
            raise AgentError("this announcer has no loop video")
        path = (self.site / loop.lstrip("/")).resolve()
        if self.site.resolve() not in path.parents:
            raise AgentError("loop path is outside the site folder")
        if path.suffix == ".b64":
            data = base64.b64decode(path.read_text(encoding="utf-8"))
            return path.stem, data
        return path.name, path.read_bytes()

    # ---- one order -------------------------------------------------------------------------------------------
    def make_pair(self, spec: dict) -> tuple[bytes, bytes]:
        if not spec.get("rights_confirmed"):
            raise AgentError("voice rights were not confirmed for this order")
        script = str(spec.get("script") or "").strip()
        if not script or len(script) > 2000:
            raise AgentError("script is empty or too long")
        item = self.announcer(str(spec.get("announcer") or ""))
        voice = str(spec.get("voice") or item.get("voice") or "")
        if voice and not ID_RE.fullmatch(voice):
            raise AgentError("voice id is invalid")
        name, loop = self.loop_bytes(item)

        # Line breaks in the typed script made the TTS engine pause between lines (audible gaps). Read it as one
        # continuous text; the original script (with its line breaks) still goes to /jobs for the subtitles.
        spoken = re.sub(r"\s*\n\s*", " ", script)
        # Quotation marks make the TTS engine breathe mid-sentence (audible cuts around "..." phrases). Read the
        # words without the marks; the subtitles still carry the original script with its quotes.
        spoken = re.sub(r"[\u201c\u201d\u201e\u201f\"\u2018\u2019\u201a\u201b\u300c\u300d\u300e\u300f\u300a\u300b\u3008\u3009]", "", spoken)
        spoken = re.sub(r"(?<![A-Za-z0-9])'|'(?![A-Za-z0-9])", "", spoken)
        spoken = re.sub(r" {2,}", " ", spoken).strip()
        body, ctype = _multipart({"script": spoken, "preset": voice}, {})
        status, audio, _h = self._mt("POST", "/tts", body, ctype, timeout=600)
        if status != 200 or not audio:
            raise AgentError("voice could not be made (%d)" % status)

        fields = {"script": script, "srt": "1", "anchor_label": str(item.get("id") or "")[:60], "voice_label": voice[:60]}
        rate = upload_bitrate(len(audio))
        if rate:
            fields["bitrate"] = rate
        body, ctype = _multipart(
            fields,
            {"image": (name, "video/mp4", loop), "audio": ("speech.mp3", "audio/mpeg", audio)})
        status, data, _h = self._mt("POST", "/jobs", body, ctype, timeout=300)
        job = _json_of(data).get("id") or ""
        if status >= 300 or not re.fullmatch(r"[0-9a-f]{32}", str(job)):
            raise AgentError("video job was refused (%d)" % status)

        deadline = time.time() + self.job_timeout
        while True:
            status, data, _h = self._mt("GET", "/jobs/" + job, timeout=30)
            st = _json_of(data)
            if st.get("status") == "succeeded":
                break
            if st.get("status") == "failed":
                raise AgentError("video could not be made")
            if time.time() > deadline:
                raise AgentError("video took too long")
            time.sleep(self.poll)

        status, mp4, _h = self._mt("GET", "/jobs/%s/output" % job, timeout=300)
        if status != 200 or not mp4:
            raise AgentError("finished video could not be read")
        status, srt, _h = self._mt("GET", "/jobs/%s/subtitles" % job, timeout=60)
        if status != 200 or not srt:
            raise AgentError("subtitles are missing; the pair is incomplete")
        return mp4, srt

    def handle(self, order: dict) -> bool:
        rid = str(order.get("request_id") or "")
        if not re.fullmatch(r"[0-9a-fA-F-]{36}", rid):
            return False
        try:
            self._nx("POST", "/api/lipsync/orders/claim", {"request_id": rid})
        except AgentError as e:
            log("could not claim %s: %s" % (rid[:8], e))
            return False
        try:
            mp4, srt = self.make_pair(order.get("order_spec") or {})
            info = {}
            for role, data, ctype in (("mp4", mp4, "video/mp4"), ("srt", srt, "application/x-subrip")):
                info[role] = self._nx("POST", "/api/lipsync/orders/upload?request_id=%s&role=%s" % (rid, role),
                                      raw=data, ctype=ctype, timeout=600)
                if info[role].get("sha256") != hashlib.sha256(data).hexdigest() or info[role].get("bytes") != len(data):
                    raise AgentError("the uploaded %s does not match what was sent" % role)
            self._nx("POST", "/api/lipsync/orders/result", {
                "request_id": rid,
                "mp4": {"bytes": info["mp4"]["bytes"], "sha256": info["mp4"]["sha256"]},
                "srt": {"bytes": info["srt"]["bytes"], "sha256": info["srt"]["sha256"]}})
            log("order %s finished (review)" % rid[:8])
            return True
        except Exception as e:  # report every failure; the reason is one of the safe AgentError texts
            reason = str(e)[:300] if isinstance(e, AgentError) else "unexpected error on the home PC"
            log("order %s failed: %s" % (rid[:8], reason))
            try:
                self._nx("POST", "/api/lipsync/orders/fail", {"request_id": rid, "error": reason})
            except AgentError as e2:
                log("could not report the failure: %s" % e2)
            return False

    def run_once(self) -> int:
        if not self.muse_ready():
            log("MuseTalk service is not ready; orders stay queued")
            return 0
        try:
            res = self._nx("GET", "/api/lipsync/orders?limit=%d" % MAX_ORDERS_PER_PASS)
        except AgentError as e:
            log("could not list orders: %s" % e)
            return 0
        done = 0
        for order in (res.get("items") or [])[:MAX_ORDERS_PER_PASS]:
            done += 1 if self.handle(order) else 0
        return done


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--once", action="store_true", help="one pass, then exit")
    ap.add_argument("--interval", type=int, default=DEFAULT_INTERVAL, help="seconds between passes (default 900)")
    ap.add_argument("--site", default=str(Path(__file__).resolve().parents[2] / "site"))
    ap.add_argument("--muse-url", default=os.environ.get("MUSETALK_URL", DEFAULT_MUSE))
    a = ap.parse_args()
    agent = Agent(os.environ.get("NEXUS_API_BASE", ""), os.environ.get("NEXUS_API_KEY", ""), a.site, a.muse_url,
                  os.environ.get("MUSETALK_SERVICE_TOKEN", ""))
    log("started (%s); outbound requests only" % ("one pass" if a.once else "every %d s; Ctrl+C to stop" % a.interval))
    try:
        while True:
            agent.run_once()
            if a.once:
                break
            time.sleep(max(60, a.interval))
    except KeyboardInterrupt:
        log("stopped")


if __name__ == "__main__":
    main()
