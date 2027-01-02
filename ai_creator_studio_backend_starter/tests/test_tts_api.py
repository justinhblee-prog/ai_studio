"""Server TTS (POST /v1/tts): the public Video Studio page makes the announcer voice on the
engine server, so listening works with the home PC off. Synthesis is stubbed; no network."""
import pytest
from fastapi.testclient import TestClient

from app import tts
from app.main import app
from tests.test_photo_steps_api import auth, env  # noqa: F401  (wa: owner a + viewer c, wb: owner b)

client = TestClient(app)
MP3 = b"\xff\xfb" + b"\x00" * 2048


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    tts._recent.clear()
    monkeypatch.delenv("TTS_DISABLE_SUPERTONIC", raising=False)
    calls = []

    async def fake(script, voice, rate, pitch):
        calls.append((script, voice, rate, pitch))
        return MP3

    monkeypatch.setattr(tts, "_synthesize", fake)
    yield calls
    tts._recent.clear()


def post(body, who="a"):
    return client.post("/v1/tts", headers=auth(who), json=body)


def test_script_becomes_mp3_on_the_server(env, fresh):
    r = post({"script": "안녕하세요. 오늘의 소식입니다.", "voice": "ko-KR-SunHiNeural", "rate": "+8%", "pitch": "+3Hz"})
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("audio/mpeg")
    assert r.content == MP3
    assert fresh == [("안녕하세요. 오늘의 소식입니다.", "ko-KR-SunHiNeural", "+8%", "+3Hz")]


def test_defaults_and_clamping(env, fresh):
    r = post({"script": "hello", "rate": "+999%", "pitch": "-999Hz"})
    assert r.status_code == 200, r.text
    assert fresh[0][1:] == ("ko-KR-SunHiNeural", "+100%", "-50Hz")


def test_token_is_required(env):
    r = client.post("/v1/tts", json={"script": "안녕"})
    assert r.status_code in (401, 403)


@pytest.mark.parametrize("body", [
    {"script": ""},
    {"script": "   "},
    {"script": "x" * 2001},
    {"script": "안녕", "voice": "ko-KR-NotARealVoice"},
    {"script": "안녕", "rate": "fast"},
    {"script": "안녕", "pitch": "high"},
    {"script": "안녕", "extra": 1},
    {"script": "a\u0000b\u202e\x07"},
])
def test_invalid_input_is_refused(env, body):
    assert post(body).status_code == 422


def test_rate_limit(env, monkeypatch):
    monkeypatch.setenv("TTS_RATE_PER_MINUTE", "2")
    assert post({"script": "하나"}).status_code == 200
    assert post({"script": "둘"}).status_code == 200
    r = post({"script": "셋"})
    assert r.status_code == 429
    assert r.json()["detail"]["code"] == "TTS_RATE_LIMITED"


def test_missing_edge_tts_is_a_clear_503(env, monkeypatch):
    from fastapi import HTTPException

    async def unavailable(script, voice, rate, pitch):
        raise HTTPException(status_code=503, detail={"code": "TTS_UNAVAILABLE", "message": "edge-tts is not installed on this server."})

    monkeypatch.setattr(tts, "_synthesize", unavailable)
    r = post({"script": "안녕"})
    assert r.status_code == 503
    assert r.json()["detail"]["code"] == "TTS_UNAVAILABLE"


def test_health_lists_voices(env):
    r = client.get("/v1/tts/health", headers=auth("a"))
    assert r.status_code == 200
    assert "ko-KR-SunHiNeural" in r.json()["voices"]


def test_public_page_uses_server_tts_then_browser_voice():
    """Static contract: ko/en Video Studio try the engine server, keep the local relay, and
    fall back to the browser voice for listening only (no LIVE gate on the listen button)."""
    from pathlib import Path

    site = Path(__file__).resolve().parents[2] / "site"
    for lang in ("ko", "en"):
        page = (site / lang / "studio-video.html").read_text(encoding="utf-8")
        assert "ais_engine_conn.js" in page
        assert "data-ais-engine-conn" in page
        assert "srv.base+'/v1/tts'" in page
        assert "'/__musetalk/tts'" in page
        assert "speechSynthesis" in page
        assert "makeTTS(true)" in page
        assert "preset:v.id" in page and "fd.append('preset',v.id)" in page


def test_preset_korean_female_are_distinct_supertonic_voices(env, monkeypatch):
    """seoa/dain/yujin/dana map to four different Supertonic styles, never one shared voice."""
    assert [tts.PRESETS[i][4] for i in ("seoa", "dain", "yujin", "dana")] == ["F3", "F2", "F4", "F5"]
    seen = []

    async def fake_preset(script, preset):
        seen.append((script, preset))
        return MP3, "supertonic"

    monkeypatch.setattr(tts, "_synthesize_preset", fake_preset)
    r = post({"script": "안녕하세요", "preset": "yujin"})
    assert r.status_code == 200, r.text
    assert r.headers["x-tts-engine"] == "supertonic" and r.headers["x-tts-preset"] == "yujin"
    assert seen == [("안녕하세요", "yujin")]
    assert post({"script": "안녕", "preset": "nobody"}).status_code == 422


def test_health_lists_presets(env):
    r = client.get("/v1/tts/health", headers=auth("a"))
    assert {"seoa", "dain", "yujin", "dana", "yurim", "hayeon", "seorin"} <= set(r.json()["presets"])


def test_hosted_presets_stay_in_sync_with_voices_json():
    """Every voices.json preset (now 25, including the seven general-zone announcers) has the same hosted fallback in app/tts.py."""
    import json
    from pathlib import Path
    doc = json.loads((Path(__file__).resolve().parents[2] / "site" / "assets" / "announcers" / "voices.json").read_text(encoding="utf-8"))
    presets = doc["presets"]
    assert len(presets) == 25 and len(tts.PRESETS) == 25
    assert set(tts.PRESETS) == {p["id"] for p in presets}
    for p in presets:
        assert tts.PRESETS[p["id"]] == (p["voice"], p["rate"], p["pitch"], p["engine"], p.get("style", "")), p["id"]


def test_seorin_preset_has_its_own_hosted_fallback(env, monkeypatch):
    """seorin speaks Supertonic 3 F3 at -4% / -1Hz on the hosted endpoint (not Seoa's exact fallback tone)."""
    assert tts.PRESETS["seorin"] == ("ko-KR-SunHiNeural", "-4%", "-1Hz", "supertonic", "F3")
    assert tts.PRESETS["seorin"] != tts.PRESETS["seoa"]
    seen = []

    async def fake_preset(script, preset):
        seen.append((script, preset))
        return MP3, "supertonic"

    monkeypatch.setattr(tts, "_synthesize_preset", fake_preset)
    r = post({"script": "안녕하세요. 서린입니다.", "preset": "seorin"})
    assert r.status_code == 200, r.text
    assert r.headers["x-tts-preset"] == "seorin" and r.headers["x-tts-engine"] == "supertonic"
    assert seen == [("안녕하세요. 서린입니다.", "seorin")]


def _supertonic_installed(monkeypatch, synth):
    monkeypatch.setattr(tts, "_supertonic_available", lambda: True)
    monkeypatch.setattr(tts, "_synthesize_supertonic_sync", synth)


def test_supertonic_failure_falls_back_to_plain_edge_voice(env, fresh, monkeypatch):
    def broken(script, style, rate):
        raise OSError("model download failed")

    _supertonic_installed(monkeypatch, broken)
    r = post({"script": "안녕", "preset": "yujin"})
    assert r.status_code == 200, r.text
    assert r.headers["x-tts-engine"] == "edge" and r.content == MP3
    assert fresh == [("안녕", "ko-KR-SunHiNeural", "+18%", "+2Hz")]


def test_slow_supertonic_falls_back_to_edge(env, fresh, monkeypatch):
    import time

    monkeypatch.setattr(tts, "SUPERTONIC_TIMEOUT_SECONDS", 0.05)
    _supertonic_installed(monkeypatch, lambda *a: time.sleep(0.3) or MP3)
    r = post({"script": "안녕", "preset": "dana"})
    assert r.status_code == 200, r.text
    assert r.headers["x-tts-engine"] == "edge" and len(fresh) == 1


@pytest.mark.parametrize("preset", ["dain", "yujin", "dana", "siu", "minjae"])
def test_edge_voice_is_never_timbre_shifted(env, monkeypatch, preset):
    def no_ffmpeg(*a, **k):
        raise AssertionError("edge-tts audio must be returned as spoken")

    monkeypatch.setattr(tts, "_supertonic_available", lambda: False)
    monkeypatch.setattr(tts.subprocess, "run", no_ffmpeg)
    r = post({"script": "안녕", "preset": preset})
    assert r.status_code == 200, r.text
    assert r.headers["x-tts-engine"] == "edge" and r.content == MP3


def test_both_engines_failing_is_a_502(env, monkeypatch):
    async def down(*a):
        raise ConnectionError("no network")

    monkeypatch.setattr(tts, "_supertonic_available", lambda: False)
    monkeypatch.setattr(tts, "_synthesize", down)
    r = post({"script": "안녕", "preset": "seoa"})
    assert r.status_code == 502 and r.json()["detail"]["code"] == "TTS_FAILED"


# --- TTS_DISABLE_SUPERTONIC: Render 512 MB OOM guard (Supertonic 3 ~400 MB is skipped) -----------------------
SUPERTONIC_PRESETS = ["seoa", "dain", "yujin", "dana", "yurim", "hayeon", "seorin", "harin", "rua", "mari", "thea", "adele", "sera", "ria"]


@pytest.fixture
def supertonic_find_spec(monkeypatch):
    """Simulate the Supertonic package being installed and record which modules are looked up."""
    import importlib.util

    real = importlib.util.find_spec
    seen = []

    def fake(name, *args, **kwargs):
        seen.append(name)
        if name == "supertonic":
            return object()
        return real(name, *args, **kwargs)

    monkeypatch.setattr(importlib.util, "find_spec", fake)
    yield seen


@pytest.mark.parametrize("value", ["1", "true", "TRUE", "Yes", "on", " 1 "])
def test_disable_supertonic_flag_truthy_values(monkeypatch, value):
    monkeypatch.setenv("TTS_DISABLE_SUPERTONIC", value)
    assert tts._supertonic_disabled() is True


@pytest.mark.parametrize("value", ["", "0", "false", "no", "off", "disabled"])
def test_disable_supertonic_flag_falsy_values(monkeypatch, value):
    monkeypatch.setenv("TTS_DISABLE_SUPERTONIC", value)
    assert tts._supertonic_disabled() is False


def test_disable_supertonic_flag_unset_means_supertonic_allowed(monkeypatch):
    monkeypatch.delenv("TTS_DISABLE_SUPERTONIC", raising=False)
    assert tts._supertonic_disabled() is False


@pytest.mark.parametrize("preset", SUPERTONIC_PRESETS)
def test_disable_supertonic_bypasses_supertonic_for_korean_female_presets(env, fresh, monkeypatch, supertonic_find_spec, preset):
    """TTS_DISABLE_SUPERTONIC=1 never touches Supertonic and speaks the preset with its edge fallback."""
    monkeypatch.setenv("TTS_DISABLE_SUPERTONIC", "1")

    def must_not_load(*a, **k):
        raise AssertionError("Supertonic must not be loaded when TTS_DISABLE_SUPERTONIC=1")

    monkeypatch.setattr(tts, "_synthesize_supertonic_sync", must_not_load)
    r = post({"script": "안녕하세요", "preset": preset})
    assert r.status_code == 200, r.text
    assert r.content == MP3
    assert r.headers["x-tts-engine"] == "edge" and r.headers["x-tts-preset"] == preset
    voice, rate, pitch = tts.PRESETS[preset][:3]
    assert r.headers["x-tts-voice"] == voice
    assert fresh == [("안녕하세요", voice, rate, pitch)]
    assert "supertonic" not in supertonic_find_spec


@pytest.mark.parametrize("preset", ["doyun", "siu", "minjae", "hyunsu", "jenny", "aria"])
def test_disable_supertonic_keeps_edge_presets_on_edge(env, fresh, monkeypatch, preset):
    monkeypatch.setenv("TTS_DISABLE_SUPERTONIC", "1")
    r = post({"script": "안녕하세요", "preset": preset})
    assert r.status_code == 200, r.text
    assert r.headers["x-tts-engine"] == "edge"
    assert fresh == [("안녕하세요", *tts.PRESETS[preset][:3])]


def test_unset_disable_flag_keeps_supertonic_path(env, monkeypatch, supertonic_find_spec):
    """Without the flag, an installed Supertonic is still used exactly as before."""
    monkeypatch.delenv("TTS_DISABLE_SUPERTONIC", raising=False)
    calls = []

    def synth(script, style, rate):
        calls.append((script, style, rate))
        return MP3

    monkeypatch.setattr(tts, "_synthesize_supertonic_sync", synth)
    r = post({"script": "안녕하세요", "preset": "seorin"})
    assert r.status_code == 200, r.text
    assert r.headers["x-tts-engine"] == "supertonic"
    assert calls == [("안녕하세요", "F3", "-4%")]
    assert "supertonic" in supertonic_find_spec


def test_health_reports_supertonic_disabled_honestly(env, monkeypatch, supertonic_find_spec):
    monkeypatch.setenv("TTS_DISABLE_SUPERTONIC", "1")
    r = client.get("/v1/tts/health", headers=auth("a"))
    assert r.status_code == 200
    body = r.json()
    assert body["supertonic_ready"] is False
    assert body["supertonic_disabled"] is True
    assert body["tts_ready"] is True
    assert {"seorin", "seoa"} <= set(body["presets"])


def test_health_reports_supertonic_ready_when_not_disabled(env, monkeypatch, supertonic_find_spec):
    monkeypatch.delenv("TTS_DISABLE_SUPERTONIC", raising=False)
    body = client.get("/v1/tts/health", headers=auth("a")).json()
    assert body["supertonic_ready"] is True
    assert body["supertonic_disabled"] is False


def test_voice_header_is_the_synthesized_voice_not_the_request_default(env, fresh, monkeypatch):
    """A preset request reports the preset's own edge voice (not the ignored body.voice); plain requests echo theirs."""
    monkeypatch.setenv("TTS_DISABLE_SUPERTONIC", "1")
    r = post({"script": "안녕하세요", "preset": "seorin", "voice": "ko-KR-InJoonNeural"})
    assert r.status_code == 200, r.text
    assert r.headers["x-tts-voice"] == "ko-KR-SunHiNeural"
    assert fresh[-1] == ("안녕하세요", "ko-KR-SunHiNeural", "-4%", "-1Hz")
    r = post({"script": "hello", "voice": "en-US-JennyNeural", "rate": "+5%", "pitch": "-1Hz"})
    assert r.status_code == 200, r.text
    assert r.headers["x-tts-voice"] == "en-US-JennyNeural" and r.headers["x-tts-preset"] == ""
