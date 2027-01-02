"""Home-PC agent: takes lip-sync video orders from NEXUS, makes the video + subtitles here, hands the pair back.

Only OUTBOUND requests leave this PC (NEXUS API over https); nothing here listens on a port and nothing opens the PC to the
internet. The user starts it by hand (and stops it with Ctrl+C); it is never started or registered automatically.

Flow per order (NEXUS /api/lipsync/*, workspace X-Api-Key):
  GET  /api/lipsync/orders          -> queued orders (expired ones are closed by the server)
  POST /api/lipsync/orders/claim    -> this PC owns the order
  local: /tts (script -> mp3) -> /jobs (loop video + mp3, srt=1) -> poll -> mp4 + srt   (MuseTalk service, port 8902)
  POST /api/lipsync/orders/upload   -> mp4, then srt (raw bodies; the server returns bytes + sha256)
  POST /api/lipsync/orders/result   -> only after BOTH files are uploaded; the order then waits for a person's approval
                                       (automatic orders also send check: {advice, script, reasons})
  POST /api/lipsync/orders/fail     -> any failure, with a short reason (never a secret, never a path)

Automatic orders (order_spec.auto, script=""): the narration is written here from the measured facts only. Film / entertainment /
comedy orders carry review_flag + clip_rules: the agent never downloads or re-uploads third-party footage, it writes the
narration + subtitles, records the clip rules in check.reasons and holds the order for a person (advice="hold").

Rules: an order without the rights confirmation is refused (cloned voices); the NEXUS key is read from the environment only
(never printed, never logged, never written); nothing is published here - approval and posting happen elsewhere.

Environment (PowerShell, typed by the user):
  $env:NEXUS_API_BASE   = 'https://<the NEXUS API host>'        (https only; http only for localhost tests)
  $env:NEXUS_API_KEY    = 'nxk_...'                              (workspace key from NEXUS settings)
  $env:MUSETALK_SERVICE_TOKEN = '<the token the MuseTalk service was started with>'
  $env:AIS_AI_LOCKS_URL = 'https://ai-studio-api.onrender.com/v1/announcers/ai-locks'   (optional; this is the default)
AI lock (2027-01-03): an automatic order (order_spec.auto) for an announcer the owner locked for AI use is refused with a
reason. Orders a person typed still work. If the lock list cannot be read, automatic orders are refused too (fail closed).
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
DEFAULT_AI_LOCKS_URL = "https://ai-studio-api.onrender.com/v1/announcers/ai-locks"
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


# ---- automatic orders (order_spec.auto) -------------------------------------------------------------------
# NEXUS build 26 sends AI-picked orders as script="" plus the measured facts in order_spec.auto (title, title_ko,
# category, url, age_hours, views, rate_per_hour, first, then, markets, countries, in_korea, by, why, review_flag,
# clip_rules). The script is written here from those facts only: no made-up first-hand experience, no em dash, no
# shopping links. The default writer is a deterministic Korean template that needs no external LLM key; an optional
# hook (SCRIPT_LLM_HOOK or hook= parameter) may return a candidate script, which is accepted only when it passes the
# same checks, otherwise the template is used.
MAX_CHECK_SCRIPT = 1500  # NEXUS LipsyncCheck.script max_length
_DASH_RE = re.compile(r"\s*[\u2013\u2014]\s*")
_WS_RE = re.compile(r"\s+")
_URL_RE = re.compile(r"https?://\S+", re.I)
_EXPERIENCE_RE = re.compile(r"제가\s|저는\s|써봤|먹어봤|가봤|해봤|직접\s?(?:사용|체험|방문)")
_LINK_WORDS_RE = re.compile(r"coupang|쿠팡", re.I)

# Optional callable(auto: dict) -> str. Return a candidate narration script or None/raise to fall back to the template.
SCRIPT_LLM_HOOK = None

# Extension point for real 3-7 second clip synthesis (film / entertainment / comedy orders).
# A callable(auto: dict, spec: dict) -> dict | None returning
#   {"clip_path": <local media file>, "start": <sec>, "end": <sec>, "source_url": <https url>, "credit": <text>}
# None / raise means no verified clip is available (the current default: the agent never downloads third-party footage).
# The agent validates 0 <= start < end and end - start <= 7 s, records the descriptor in the review meta
# (stderr log) and still hands the order to a person with advice="hold". Actual clip mixing into the MuseTalk job is
# deliberately NOT implemented yet; see tools/local_musetalk/README.md "자동 주문" for the limits and wiring plan.
SHORT_CLIP_COMPOSER = None


def _clean_fact(value, limit: int = 300) -> str:
    """One fact as a single line without a long dash, URLs or shopping-link words."""
    text = _DASH_RE.sub("-", str(value or ""))
    text = _URL_RE.sub(" ", text)
    text = _LINK_WORDS_RE.sub("", text)
    return _WS_RE.sub(" ", text).strip()[:limit].strip()


def _end(text: str) -> str:
    text = text.strip()
    if not text:
        return ""
    return text if text[-1] in ".!?" else text + "."


def _hours(value) -> str:
    hours = float(value)
    return ("%d" % int(hours)) if hours == int(hours) else ("%.1f" % hours)


def _facts_list(auto: dict, key: str, limit: int, item_limit: int) -> list:
    out = []
    for value in (auto.get(key) or [])[:limit] if isinstance(auto.get(key), list) else []:
        text = _clean_fact(value, item_limit)
        if text:
            out.append(text)
    return out


def _template_script(auto: dict) -> str:
    """Deterministic Korean briefing script built only from order_spec.auto facts."""
    parts = []
    category = _clean_fact(auto.get("category"), 60)
    parts.append((category + " 분야에서 지금 주목받고 있는 영상입니다.") if category
                 else "지금 주목받고 있는 영상입니다.")
    title_ko = _clean_fact(auto.get("title_ko"), 260)
    title = _clean_fact(auto.get("title"), 260)
    if title_ko:
        parts.append("제목은 " + _end(title_ko))
    elif title:
        parts.append("원본 제목은 " + _end(title))

    views, age, rate = auto.get("views"), auto.get("age_hours"), auto.get("rate_per_hour")
    try:
        views = int(views) if views is not None else None
    except (TypeError, ValueError):
        views = None
    try:
        age = float(age) if age is not None and float(age) >= 0 else None
    except (TypeError, ValueError):
        age = None
    try:
        rate = int(rate) if rate is not None else None
    except (TypeError, ValueError):
        rate = None
    if views:
        if age is not None and age < 1:
            parts.append("공개 직후부터 조회수 %s회를 기록하고 있습니다." % format(views, ","))
        elif age is not None:
            parts.append("공개된 지 %s시간 만에 조회수 %s회를 기록했습니다." % (_hours(age), format(views, ",")))
        else:
            parts.append("현재 조회수는 %s회입니다." % format(views, ","))
    elif age is not None and age >= 1:
        parts.append("공개된 지 %s시간이 지났습니다." % _hours(age))
    if rate and rate > 0:
        parts.append("시간당 조회수 증가는 약 %s회입니다." % format(rate, ","))

    first = _facts_list(auto, "first", 3, 40)
    then = _facts_list(auto, "then", 4, 40)
    markets = _facts_list(auto, "markets", 5, 40)
    try:
        countries = int(auto.get("countries")) if auto.get("countries") is not None else 0
    except (TypeError, ValueError):
        countries = 0
    if first:
        line = "처음에는 %s에서 시작했습니다." % ", ".join(first)
        if then:
            line += " 이어서 %s에서도 퍼지고 있습니다." % ", ".join(then)
        parts.append(line)
    elif markets:
        line = "%s에서 화제가 되고 있습니다." % ", ".join(markets)
        if countries > len(markets):
            line += " 모두 %d개국에서 감지됐습니다." % countries
        parts.append(line)
    elif countries > 0:
        parts.append("모두 %d개국에서 퍼지고 있습니다." % countries)
    in_korea = auto.get("in_korea")
    if in_korea is True:
        parts.append("한국 차트에서도 확인되고 있습니다.")
    elif in_korea is False and (first or markets or countries):
        parts.append("아직 한국 차트에는 오르지 않았습니다.")

    why = _facts_list(auto, "why", 2, 140)
    if why:
        parts.append("AI가 고른 이유는 이렇습니다. " + " ".join(_end(w) for w in why))

    review = bool(auto.get("review_flag")) or bool(auto.get("clip_rules"))
    if review:
        parts.append("짧은 클립 검토가 필요한 주제라 해설과 자막으로 핵심만 정리했습니다.")
        parts.append("원본 영상의 출처는 화면 표기에 함께 남깁니다.")
        parts.append("공개 전에 비공개 선테스트로 먼저 확인해 주세요.")
    else:
        parts.append("자세한 내용은 원본 영상을 확인해 주세요.")
    return " ".join(p for p in parts if p)


def _finalize_script(text: str, strict: bool = False) -> str:
    """Clean and bound a script; strict=True rejects (ValueError) anything unsafe instead of repairing it."""
    raw = str(text or "")
    if strict:
        if not raw.strip():
            raise ValueError("empty script")
        if _DASH_RE.search(raw):
            raise ValueError("long dash is not allowed")
        if _LINK_WORDS_RE.search(raw):
            raise ValueError("shopping link words are not allowed")
        if _EXPERIENCE_RE.search(raw):
            raise ValueError("first-hand claims are not allowed")
    cleaned = _WS_RE.sub(" ", _DASH_RE.sub("-", raw)).strip()
    if not cleaned:
        raise ValueError("empty script")
    if _LINK_WORDS_RE.search(cleaned):
        raise ValueError("shopping link words are not allowed")
    if len(cleaned) > MAX_CHECK_SCRIPT:
        cut = cleaned[:MAX_CHECK_SCRIPT]
        idx = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
        cleaned = (cut[:idx + 1] if idx > MAX_CHECK_SCRIPT // 2 else cut).rstrip()
    return cleaned


def generate_auto_script(auto: dict, hook=None) -> tuple[str, str]:
    """Return (script, source) for an automatic order; source is 'llm' or 'template'.

    Facts only: the deterministic template is always available. The optional hook may supply a candidate, which is
    accepted only when it has no em dash, no shopping-link words, no first-hand claims and fits the 1500-char limit
    of the NEXUS check field; otherwise the template is used.
    """
    if not isinstance(auto, dict) or not auto:
        raise ValueError("auto facts are missing")
    fn = hook if hook is not None else SCRIPT_LLM_HOOK
    if callable(fn):
        try:
            candidate = fn(dict(auto))
            if candidate:
                return _finalize_script(candidate, strict=True), "llm"
        except Exception as e:  # a broken hook never stops the order from being made
            log("script hook rejected, using the template (%s)" % type(e).__name__)
    try:
        script = _finalize_script(_template_script(auto))
    except ValueError:
        category = _clean_fact(auto.get("category"), 60)
        script = _finalize_script((category + " 분야에서 주목받는 영상입니다.") if category
                                  else "지금 주목받는 영상입니다.")
    if not _clean_fact(auto.get("title_ko"), 260) and not _clean_fact(auto.get("title"), 260) \
            and not any(auto.get(k) for k in ("views", "age_hours", "rate_per_hour", "first", "then", "markets", "countries")) \
            and not category:
        raise ValueError("auto facts are empty")
    return script, "template"


def build_auto_script(auto: dict, hook=None) -> str:
    """The script text only (see generate_auto_script)."""
    return generate_auto_script(auto, hook)[0]


def build_check(spec: dict, script: str, auto: dict | None, clip: dict | None = None) -> dict:
    """The agent's own review for the NEXUS approval screen: {advice, script, reasons}.

    advice is 'hold' for film / entertainment / comedy short-clip orders (review_flag or clip_rules) because a person
    must check the 3-7 second cut, the source credit and the unlisted pre-test (Content ID). Otherwise 'approve'.
    The shape fits NEXUS LipsyncCheck: script <= 1500 chars, at most 8 reasons, each <= 200 chars.
    """
    auto = auto if isinstance(auto, dict) else {}
    raw_rules = auto.get("clip_rules") if isinstance(auto.get("clip_rules"), list) else []
    rules = [_clean_fact(r, 150) for r in raw_rules]
    rules = [r for r in rules if r][:6]
    review = bool(auto.get("review_flag")) or bool(rules)
    reasons = []
    if review:
        advice = "hold"
        reasons.append("짧은 클립 검토 필요: 사람이 3~7초 핵심 컷과 Content ID를 확인해야 합니다.")
        reasons.extend(rules)
        url = str(auto.get("url") or "").strip()
        if url.startswith("https://") and len(url) <= 300:
            reasons.append("출처 표기: 원본 영상 주소 " + url)
        if isinstance(clip, dict) and clip.get("source_url"):
            reasons.append(_clean_fact("짧은 클립 후보: %.1f~%.1f초 (%s)" % (clip.get("start", 0.0), clip.get("end", 0.0), clip["source_url"]), 200))
    else:
        advice = "approve"
        reasons.append("자동 주문: 수집 기록의 수치와 원본 제목만으로 대본을 만들었습니다.")
        reasons.append("사실과 다른 내용이 없는지 확인한 뒤 승인해 주세요.")
    reasons = [_WS_RE.sub(" ", str(r)).strip()[:200] for r in reasons if str(r).strip()][:8]
    return {"advice": advice, "script": _WS_RE.sub(" ", str(script or "")).strip()[:MAX_CHECK_SCRIPT], "reasons": reasons}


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
                 poll_seconds: float = 3.0, job_timeout: float = JOB_TIMEOUT, short_clip_composer=None,
                 ai_locks_url: str | None = None):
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
        self.short_clip_composer = short_clip_composer if short_clip_composer is not None else SHORT_CLIP_COMPOSER
        locks = (ai_locks_url or "").strip()
        if locks:
            lp = urllib.parse.urlparse(locks)
            if lp.scheme != "https" and not (lp.scheme == "http" and lp.hostname in ("127.0.0.1", "localhost", "::1")):
                raise SystemExit("AIS_AI_LOCKS_URL must be an https URL (http is allowed only for localhost tests).")
        self.ai_locks_url = locks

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

    # ---- owner's AI lock -----------------------------------------------------------------------------------------
    def check_ai_lock(self, announcer_id: str, item: dict | None = None) -> None:
        """Refuse an automatic (AI-picked) order for an announcer the owner locked for AI use. Fails closed."""
        if item is not None and item.get("aiLocked") is True:
            raise AgentError("the owner locked this announcer for AI use; automatic orders cannot use it")
        if not self.ai_locks_url:
            return
        try:
            status, data, _h = _http("GET", self.ai_locks_url, {"Accept": "application/json"}, None, 20)
        except Exception:
            status, data = 0, b""
        ids = _json_of(data).get("ai_locked") if status == 200 else None
        if not isinstance(ids, list):
            raise AgentError("the owner's AI lock list could not be read; automatic order not made")
        if announcer_id in [str(x) for x in ids]:
            raise AgentError("the owner locked this announcer for AI use; automatic orders cannot use it")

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

    # ---- automatic-order review ---------------------------------------------------------------------------------
    def _clip_candidate(self, auto: dict, spec: dict) -> dict | None:
        """Ask the optional short-clip composer for a 3-7 s clip descriptor; None when none is verified."""
        if not callable(self.short_clip_composer):
            return None
        try:
            clip = self.short_clip_composer(dict(auto), dict(spec))
        except Exception as e:
            log("short clip composer failed: %s" % type(e).__name__)
            return None
        if not isinstance(clip, dict):
            return None
        try:
            start, end = float(clip.get("start")), float(clip.get("end"))
        except (TypeError, ValueError):
            return None
        source_url = str(clip.get("source_url") or "").strip()
        if start < 0 or end <= start or end - start > 7.0 or not source_url.startswith("https://"):
            return None
        return {"clip_path": str(clip.get("clip_path") or "")[:200], "start": start, "end": end,
                "source_url": source_url[:300], "credit": _clean_fact(clip.get("credit"), 200)}

    def _log_auto_meta(self, rid: str, auto: dict, source: str, check: dict, clip: dict | None) -> None:
        """One ASCII log line per automatic order: how the script was made and what the review holds on."""
        meta = {"kind": "auto", "script_source": source, "advice": check.get("advice"),
                "category": _clean_fact(auto.get("category"), 60),
                "review_flag": bool(auto.get("review_flag")), "clip_rules": len(auto.get("clip_rules") or []),
                "source_url": str(auto.get("url") or "")[:120],
                "clip": ({k: clip[k] for k in ("start", "end", "source_url", "credit")} if clip else None)}
        log("order %s check meta %s" % (rid[:8], json.dumps(meta, ensure_ascii=True)))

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
            spec = dict(order.get("order_spec") or {})
            auto = spec.get("auto") if isinstance(spec.get("auto"), dict) else None
            check = None
            if auto:
                aid = str(spec.get("announcer") or "")
                self.check_ai_lock(aid, self.announcer(aid))
                script = str(spec.get("script") or "").strip()
                script_source = "provided"
                if not script:
                    try:
                        script, script_source = generate_auto_script(auto)
                    except ValueError as e:
                        raise AgentError("auto script could not be made: %s" % str(e)[:80])
                    spec["script"] = script
                review = bool(auto.get("review_flag")) or bool(auto.get("clip_rules"))
                clip = self._clip_candidate(auto, spec) if review else None
                check = build_check(spec, script, auto, clip)
                self._log_auto_meta(rid, auto, script_source, check, clip)
            mp4, srt = self.make_pair(spec)
            info = {}
            for role, data, ctype in (("mp4", mp4, "video/mp4"), ("srt", srt, "application/x-subrip")):
                info[role] = self._nx("POST", "/api/lipsync/orders/upload?request_id=%s&role=%s" % (rid, role),
                                      raw=data, ctype=ctype, timeout=600)
                if info[role].get("sha256") != hashlib.sha256(data).hexdigest() or info[role].get("bytes") != len(data):
                    raise AgentError("the uploaded %s does not match what was sent" % role)
            result = {
                "request_id": rid,
                "mp4": {"bytes": info["mp4"]["bytes"], "sha256": info["mp4"]["sha256"]},
                "srt": {"bytes": info["srt"]["bytes"], "sha256": info["srt"]["sha256"]}}
            if check is not None:
                result["check"] = check
            self._nx("POST", "/api/lipsync/orders/result", result)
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
                  os.environ.get("MUSETALK_SERVICE_TOKEN", ""),
                  ai_locks_url=os.environ.get("AIS_AI_LOCKS_URL", DEFAULT_AI_LOCKS_URL))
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
