"""Home-PC NEXUS agent (tools/local_musetalk/nexus_agent.py) against a fake NEXUS and a fake MuseTalk service."""
from __future__ import annotations

import hashlib
import http.server
import importlib.util
import json
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "tools" / "local_musetalk" / "nexus_agent.py"
KEY = "nxk_" + "k" * 43
RID = "11111111-1111-4111-8111-111111111111"
JOB = "a" * 32
MP4 = b"\x00\x00\x00\x18ftypmp42" + b"\x07" * 3000
SRT = "1\n00:00:00,000 --> 00:00:02,000\n안녕하세요\n".encode("utf-8")


def _load():
    spec = importlib.util.spec_from_file_location("nexus_agent_under_test", SRC)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Fake:
    def __init__(self, handler):
        self.calls = []
        self.state = {}
        outer = self

        class H(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def _do(self):
                n = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(n) if n else b""
                outer.calls.append((self.command, self.path, dict(self.headers), body))
                code, data, ctype = handler(outer, self.command, self.path, dict(self.headers), body)
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            do_GET = do_POST = _do

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = "http://127.0.0.1:%d" % self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def paths(self):
        return [(m, p.split("?")[0]) for m, p, _h, _b in self.calls]


def _j(obj, code=200):
    return code, json.dumps(obj).encode("utf-8"), "application/json"


def nexus_handler(outer, method, path, headers, body):
    outer.state.setdefault("uploads", {})
    p = path.split("?")[0]
    if headers.get("X-Api-Key") != KEY:
        return _j({"detail": "Valid X-Api-Key required"}, 401)
    if p == "/api/lipsync/orders":
        return _j({"items": outer.state.get("orders", [])})
    if p == "/api/lipsync/orders/claim":
        return _j({"item": {}})
    if p == "/api/lipsync/orders/upload":
        role = path.split("role=")[1]
        outer.state["uploads"][role] = body
        return _j({"role": role, "bytes": len(body), "sha256": hashlib.sha256(body).hexdigest()})
    if p == "/api/lipsync/orders/result":
        outer.state["result"] = json.loads(body)
        return _j({"item": {"status": "review"}})
    if p == "/api/lipsync/orders/fail":
        outer.state["fail"] = json.loads(body)
        return _j({"item": {}})
    return _j({"detail": "nope"}, 404)


def muse_handler(outer, method, path, headers, body):
    if headers.get("X-Local-Token") != "tok":
        return _j({"detail": "token required"}, 401)
    if path == "/health":
        return _j({"ok": True})
    if path == "/tts":
        outer.state["tts"] = body
        return 200, b"ID3fakeaudio", "audio/mpeg"
    if path == "/jobs":
        outer.state["job_body"] = body
        return _j({"id": JOB, "status": "queued", "kind": "video"})
    if path == "/jobs/" + JOB:
        return _j({"status": outer.state.get("status", "succeeded")})
    if path == "/jobs/%s/output" % JOB:
        return 200, MP4, "video/mp4"
    if path == "/jobs/%s/subtitles" % JOB:
        if outer.state.get("no_srt"):
            return _j({"detail": "no subtitles"}, 404)
        return 200, SRT, "application/x-subrip"
    return _j({"detail": "nope"}, 404)


@pytest.fixture()
def env(tmp_path):
    mod = _load()
    site = tmp_path / "site"
    ann = site / "assets" / "announcers"
    ann.mkdir(parents=True)
    (ann / "loop1.mp4").write_bytes(MP4)
    (ann / "announcers.json").write_text(json.dumps({"version": 1, "items": [
        {"id": "a1", "loop": "/assets/announcers/loop1.mp4", "voice": "seoa"},
        {"id": "noloop", "image": "/x.png"}]}), encoding="utf-8")
    nexus, muse = Fake(nexus_handler), Fake(muse_handler)
    nexus.state["orders"] = [{"request_id": RID, "title": "t", "order_spec": {
        "announcer": "a1", "script": "안녕하세요", "voice": "", "srt": True, "rights_confirmed": True}}]
    agent = mod.Agent(nexus.url, KEY, site, muse.url, "tok", poll_seconds=0.01, job_timeout=5)
    yield mod, agent, nexus, muse
    nexus.close()
    muse.close()


def test_refuses_bad_configuration():
    mod = _load()
    with pytest.raises(SystemExit):
        mod.Agent("http://example.com", KEY, ".", DEFAULT := "http://127.0.0.1:1", "t")   # plain http to a remote host
    with pytest.raises(SystemExit):
        mod.Agent("https://nexus.example.com", "not-a-key", ".")
    mod.Agent("https://nexus.example.com", KEY, ".")   # https is fine


def test_full_order_uploads_both_files_then_reports(env):
    _mod, agent, nexus, muse = env
    assert agent.run_once() == 1
    paths = nexus.paths()
    assert paths == [("GET", "/api/lipsync/orders"), ("POST", "/api/lipsync/orders/claim"),
                     ("POST", "/api/lipsync/orders/upload"), ("POST", "/api/lipsync/orders/upload"),
                     ("POST", "/api/lipsync/orders/result")]
    assert nexus.state["uploads"] == {"mp4": MP4, "srt": SRT}
    res = nexus.state["result"]
    assert res["request_id"] == RID and res["mp4"]["sha256"] == hashlib.sha256(MP4).hexdigest()
    assert "fail" not in nexus.state
    # the announcer's recommended voice was used when the order named none; the srt flag was sent to the job
    assert b'name="preset"\r\n\r\nseoa' in muse.state["tts"]
    assert b'name="srt"\r\n\r\n1' in muse.state["job_body"]


def test_result_is_never_sent_when_the_srt_is_missing(env):
    _mod, agent, nexus, muse = env
    muse.state["no_srt"] = True
    assert agent.run_once() == 0
    assert ("POST", "/api/lipsync/orders/result") not in nexus.paths()
    assert nexus.state["uploads"] == {}              # nothing half-delivered
    assert "subtitles" in nexus.state["fail"]["error"]


def test_order_without_rights_confirmation_is_refused_before_any_work(env):
    _mod, agent, nexus, muse = env
    nexus.state["orders"][0]["order_spec"]["rights_confirmed"] = False
    assert agent.run_once() == 0
    assert "rights" in nexus.state["fail"]["error"]
    assert not any(c[1] in ("/tts", "/jobs") for c in muse.calls)


def test_unknown_announcer_and_missing_loop_fail_with_a_reason(env):
    _mod, agent, nexus, _muse = env
    nexus.state["orders"][0]["order_spec"]["announcer"] = "zzz"
    agent.run_once()
    assert "not found" in nexus.state["fail"]["error"]
    nexus.state.pop("fail")
    nexus.state["orders"][0]["order_spec"]["announcer"] = "noloop"
    agent.run_once()
    assert "loop" in nexus.state["fail"]["error"]


def test_failed_video_job_is_reported_as_failed(env):
    _mod, agent, nexus, muse = env
    muse.state["status"] = "failed"
    assert agent.run_once() == 0
    assert nexus.state["fail"]["request_id"] == RID
    assert "result" not in nexus.state


def test_nothing_is_attempted_when_the_local_service_is_down(env):
    _mod, agent, nexus, muse = env
    muse.close()
    assert agent.run_once() == 0
    assert nexus.calls == []                          # the queue is not even asked: orders stay queued


def test_wrong_key_makes_no_progress_and_is_never_leaked(env, capsys):
    mod, _agent, nexus, muse = env
    bad = mod.Agent(nexus.url, "nxk_" + "z" * 43, ROOT / "site", muse.url, "tok")
    assert bad.run_once() == 0
    err = capsys.readouterr().err
    assert "nxk_" not in err and KEY not in err


def test_source_is_outbound_only_and_never_prints_the_key():
    src = SRC.read_text(encoding="utf-8")
    for forbidden in ("serve_forever", "HTTPServer", "socket.bind", "ThreadingHTTPServer", "subprocess", "os.system",
                      "write_text", "write_bytes", "print("):
        assert forbidden not in src, forbidden
    for line in src.splitlines():
        if "log(" in line or "raise " in line or "SystemExit(" in line:
            assert "_key" not in line.replace("NEXUS_API_KEY", "") and "api_key" not in line, line
    assert "allow_auto_publish" not in src and "youtube" not in src.lower()


def test_long_video_gets_a_bitrate_that_fits_the_upload_limit():
    mod = _load()
    # 154 s of 64 kbps mp3 (the 2.5 minute order that got a 413 at 5.4 MB)
    rate = mod.upload_bitrate(int(154 * 64_000 / 8))
    assert rate.endswith("k") and 80 <= int(rate[:-1]) <= 140
    total_bytes = (int(rate[:-1]) * 1000 + mod.AUDIO_COPY_BPS) * 154 / 8
    assert total_bytes < 4_000_000
    # a short clip needs no cap (the service keeps its CRF 18 output)
    assert mod.upload_bitrate(int(10 * 64_000 / 8)) == ""
    # never below the floor, even for a very long script
    assert mod.upload_bitrate(int(1200 * 64_000 / 8)) == "80k"
