"""Video Studio x MuseTalk 1.5 lip-sync: the local PC worker (tools/local_musetalk/musetalk_service.py), the run_demo.py relay
(/__musetalk/*, /__engine/musetalk) and the new "AI announcer lip-sync" section of site/ko|en/studio-video.html.

The worker is standard library only (it runs inside the existing C:\\dev\\seoa_musetalk venv, so nothing is pip-installed),
runs its HTTP API on a real ThreadingHTTPServer here and is driven with a fake runner (no GPU, no MuseTalk weights).

Inputs: a portrait photo (.png .jpg .jpeg .webp .bmp) OR a base loop video (.mp4 .mov .webm .m4v) in the `image` field (alias
`video`), plus speech audio (.wav .mp3 ...), optional fps / bitrate / batch_size. A still photo makes only the mouth move;
a loop video keeps blink / head / hand motion - the site says so and recommends a 5-10 s loop video.
"""
from __future__ import annotations

import base64
import functools
import http.server
import io
import json
import os
import re
import sys
import threading
import time
import types
import urllib.error
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SERVICE = ROOT / "tools" / "local_musetalk" / "musetalk_service.py"
RUN_DEMO = ROOT / "tools" / "run_demo.py"
SITE = ROOT / "site"
KO = SITE / "ko" / "studio-video.html"
EN = SITE / "en" / "studio-video.html"

PHOTO_ACCEPT = "image/png,image/jpeg,image/webp,image/*,video/mp4,video/quicktime,video/webm,.mp4,.mov,.webm"
FAKE_MP4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 16000   # bigger than MIN_MP4_BYTES; the fake runner writes this
BOUNDARY = "----musetalk-test-boundary"


# --- helpers ------------------------------------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def service():
    import importlib.util
    spec = importlib.util.spec_from_file_location("musetalk_service_under_test", SERVICE)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _part(name, data, filename=None, ctype=None):
    head = '--%s\r\nContent-Disposition: form-data; name="%s"' % (BOUNDARY, name)
    if filename is not None:
        head += '; filename="%s"\r\nContent-Type: %s' % (filename, ctype or "application/octet-stream")
    return (head + "\r\n\r\n").encode("utf-8") + data + b"\r\n"


def _multipart(fields=None, files=None):
    """files: list of (field, filename, content_type, bytes)."""
    body = b""
    for k, v in (fields or {}).items():
        body += _part(k, str(v).encode("utf-8"))
    for name, filename, ctype, data in (files or []):
        body += _part(name, data, filename, ctype)
    body += ("--%s--\r\n" % BOUNDARY).encode("utf-8")
    return body, "multipart/form-data; boundary=" + BOUNDARY


def _request(url, method="GET", body=None, headers=None):
    req = urllib.request.Request(url, data=body, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()


def _json_request(url, method="GET", body=None, headers=None):
    status, hdrs, raw = _request(url, method, body, headers)
    return status, json.loads(raw.decode("utf-8"))


class _Server:
    def __init__(self, service, worker):
        self.service = service
        self.worker = worker
        self.server = service.make_server(worker, "127.0.0.1", 0)
        self.port = self.server.server_address[1]
        self.base = "http://127.0.0.1:%d" % self.port
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()


def _fake_runner(calls, payload=None, progress_at=("inference", 40)):
    data = FAKE_MP4 if payload is None else payload

    def runner(job_id, work, spec, progress):
        calls.append({"job_id": job_id, "work": Path(work), "spec": dict(spec),
                      "files": sorted(p.name for p in Path(work).iterdir())})
        progress(progress_at[0], progress_at[1])
        out = Path(work) / "out.mp4"
        out.write_bytes(data)
        return out
    return runner


def _worker(service, tmp_path, runner=None, **kw):
    return service.MuseTalkWorker(tmp_path / "jobs", tmp_path / "MuseTalk", tmp_path / "ffmpeg", runner=runner, **kw).start()


def _post_job(base, files, fields=None, headers=None):
    body, ctype = _multipart(fields, files)
    h = {"Content-Type": ctype}
    h.update(headers or {})
    return _json_request(base + "/jobs", "POST", body, h)


def _image(w=64, h=64):
    """A real tiny PNG via ffmpeg is unnecessary: the worker stores the bytes and the (fake) runner never decodes them."""
    return b"\x89PNG\r\n\x1a\n" + b"\x00" * 256


def _wait(base, job_id, statuses=("succeeded", "failed"), timeout=10.0, headers=None):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        status, job = _json_request(base + "/jobs/" + job_id, headers=headers)
        assert status == 200, job
        last = job
        if job["status"] in statuses:
            return job
        time.sleep(0.02)
    raise AssertionError("job did not finish: %r" % (last,))


# --- worker: health, job flow, output -------------------------------------------------------------------------------------

def test_health_reports_engine_and_readiness(service, tmp_path):
    calls = []
    worker = _worker(service, tmp_path, _fake_runner(calls))
    with _Server(service, worker) as srv:
        status, health = _json_request(srv.base + "/health")
    assert health["ok"] is True
    assert health["engine"] == "musetalk-1.5" and health["version"] == "v15" and health["service"] == "musetalk"
    assert health["repo_ready"] is False   # tmp dirs have no MuseTalk source yet
    assert health["busy"] is False and health["queued"] == 0 and health["jobs"] == 0
    # readiness flips when the MuseTalk source and an ffmpeg binary are there
    (tmp_path / "MuseTalk" / "scripts").mkdir(parents=True)
    (tmp_path / "MuseTalk" / "scripts" / "inference.py").write_text("# stub", encoding="utf-8")
    (tmp_path / "ffmpeg").mkdir()
    (tmp_path / "ffmpeg" / ("ffmpeg.exe" if sys.platform == "win32" else "ffmpeg")).write_bytes(b"")
    with _Server(service, worker) as srv:
        status, health = _json_request(srv.base + "/health")
    assert health["repo_ready"] is True and health["ffmpeg_ready"] is True
    assert worker._ffmpeg_exe() == tmp_path / "ffmpeg" / ("ffmpeg.exe" if sys.platform == "win32" else "ffmpeg")


def test_image_job_runs_and_output_is_served(service, tmp_path):
    calls = []
    worker = _worker(service, tmp_path, _fake_runner(calls))
    with _Server(service, worker) as srv:
        status, ans = _post_job(srv.base, [("image", "announcer.webp", "image/webp", _image()),
                                            ("audio", "voice.wav", "audio/wav", b"RIFF" + b"\x00" * 512)])
        assert status == 200 and re.fullmatch(r"[0-9a-f]{32}", ans["id"])
        assert ans["status"] == "queued" and ans["kind"] == "image"
        job = _wait(srv.base, ans["id"])
        assert job["status"] == "succeeded" and job["stage"] == "done" and job["progress"] == 100
        assert job["kind"] == "image" and job["error"] is None and job["bytes"] == len(FAKE_MP4)
        assert job["elapsed"] >= 0
        status, headers, data = _request(srv.base + "/jobs/" + ans["id"] + "/output")
    assert status == 200
    assert headers.get("Content-Type") == "video/mp4"
    assert 'filename="musetalk_%s.mp4"' % ans["id"][:8] in headers.get("Content-Disposition", "")
    assert data == FAKE_MP4
    spec = calls[0]["spec"]
    assert spec == {"kind": "image", "media": "upload.webp", "audio": "audio.wav", "fps": 25, "bitrate": "", "batch_size": 8,
                    "script": "", "srt": False, "gestures": {}, "meta": {"anchor": "", "voice": ""}}
    # the uploads are stored under ASCII-only names inside the job folder (OpenCV on Windows cannot read Korean paths)
    assert {"upload.webp", "audio.wav"} <= set(calls[0]["files"])


@pytest.mark.parametrize("field,filename,ctype,kind,stored", [
    ("image", "loop.mp4", "video/mp4", "video", "upload.mp4"),
    ("image", "loop.mov", "video/quicktime", "video", "upload.mov"),
    ("image", "loop.webm", "video/webm", "video", "upload.webm"),
    ("video", "loop.mp4", "video/mp4", "video", "upload.mp4"),      # field alias `video`
    ("image", "portrait.JPEG", "image/jpeg", "image", "upload.jpeg"),
    ("image", "noext", "image/png", "image", "upload.png"),          # extension missing: content type decides
    ("image", "noext", "video/webm", "video", "upload.webm"),
])
def test_video_and_image_inputs_are_told_apart(service, tmp_path, field, filename, ctype, kind, stored):
    calls = []
    worker = _worker(service, tmp_path, _fake_runner(calls))
    with _Server(service, worker) as srv:
        status, ans = _post_job(srv.base, [(field, filename, ctype, b"\x01" * 2048), ("audio", "v.mp3", "audio/mpeg", b"ID3" + b"\x00" * 64)])
        assert status == 200 and ans["kind"] == kind
        job = _wait(srv.base, ans["id"])
    assert job["status"] == "succeeded"
    assert calls[0]["spec"]["kind"] == kind and calls[0]["spec"]["media"] == stored


def test_options_reach_the_runner(service, tmp_path):
    calls = []
    worker = _worker(service, tmp_path, _fake_runner(calls))
    with _Server(service, worker) as srv:
        status, ans = _post_job(srv.base, [("image", "loop.mp4", "video/mp4", b"\x00" * 4096), ("audio", "v.wav", "audio/wav", b"RIFF" + b"\x00" * 64)],
                                fields={"fps": "30", "bitrate": "4M", "batch_size": "4"})
        assert status == 200
        _wait(srv.base, ans["id"])
        status, ans2 = _post_job(srv.base, [("image", "a.png", "image/png", _image()), ("audio", "v.wav", "audio/wav", b"RIFF" + b"\x00" * 64)],
                                 fields={"fps": "30"})
        assert status == 200
        _wait(srv.base, ans2["id"])
    assert calls[0]["spec"]["fps"] == 30 and calls[0]["spec"]["bitrate"] == "4M" and calls[0]["spec"]["batch_size"] == 4
    assert calls[1]["spec"]["fps"] == 30 and calls[1]["spec"]["bitrate"] == ""


# --- worker: validation and error handling --------------------------------------------------------------------------------

def test_missing_files_are_422(service, tmp_path):
    worker = _worker(service, tmp_path, _fake_runner([]))
    with _Server(service, worker) as srv:
        status, j = _post_job(srv.base, [("audio", "v.wav", "audio/wav", b"RIFF" + b"\x00" * 32)])
        assert status == 422 and "image file is required" in j["detail"]
        status, j = _post_job(srv.base, [("image", "a.png", "image/png", _image())])
        assert status == 422 and "audio file is required" in j["detail"]


@pytest.mark.parametrize("files,fields,want_status,want_detail", [
    ([("image", "a.png", "image/png", b""), ("audio", "v.wav", "audio/wav", b"RIFF")], None, 422, "image: empty file"),
    ([("image", "a.png", "image/png", b"x"), ("audio", "v.wav", "audio/wav", b"")], None, 422, "audio: empty file"),
    ([("image", "notes.txt", "text/plain", b"hello"), ("audio", "v.wav", "audio/wav", b"RIFF")], None, 422, "image: unsupported file type .txt"),
    ([("image", "a.png", "image/png", b"x"), ("audio", "v.txt", "text/plain", b"hello")], None, 422, "audio: unsupported file type .txt"),
    ([("image", "a.png", "image/png", b"x"), ("audio", "v.wav", "audio/wav", b"RIFF")], {"fps": "abc"}, 422, "fps must be an integer"),
    ([("image", "a.png", "image/png", b"x"), ("audio", "v.wav", "audio/wav", b"RIFF")], {"fps": "0"}, 422, "fps must be between 1 and 60"),
    ([("image", "a.png", "image/png", b"x"), ("audio", "v.wav", "audio/wav", b"RIFF")], {"fps": "61"}, 422, "fps must be between 1 and 60"),
    ([("image", "a.png", "image/png", b"x"), ("audio", "v.wav", "audio/wav", b"RIFF")], {"batch_size": "17"}, 422, "batch_size must be between 1 and 16"),
    ([("image", "a.png", "image/png", b"x"), ("audio", "v.wav", "audio/wav", b"RIFF")], {"bitrate": "fast"}, 422, "bitrate must look like"),
    ([("image", "a.png", "image/png", b"x"), ("audio", "v.wav", "audio/wav", b"RIFF")], {"bitrate": "4M; rm -rf"}, 422, "bitrate must look like"),
])
def test_invalid_input_is_422(service, tmp_path, files, fields, want_status, want_detail):
    worker = _worker(service, tmp_path, _fake_runner([]))
    with _Server(service, worker) as srv:
        status, j = _post_job(srv.base, files, fields)
    assert status == want_status and want_detail in j["detail"]
    assert worker.queue.qsize() == 0 and len(worker.jobs) == 0


def test_size_limits_are_413(service, tmp_path, monkeypatch):
    monkeypatch.setattr(service, "MAX_IMAGE_BYTES", 1024)
    monkeypatch.setattr(service, "MAX_VIDEO_BYTES", 2048)
    monkeypatch.setattr(service, "MAX_AUDIO_BYTES", 512)
    worker = _worker(service, tmp_path, _fake_runner([]))
    with _Server(service, worker) as srv:
        status, j = _post_job(srv.base, [("image", "big.png", "image/png", b"\x00" * 1025), ("audio", "v.wav", "audio/wav", b"RIFF")])
        assert status == 413 and "image: too large" in j["detail"]
        status, j = _post_job(srv.base, [("image", "big.mp4", "video/mp4", b"\x00" * 2049), ("audio", "v.wav", "audio/wav", b"RIFF")])
        assert status == 413 and "video" in j["detail"]
        status, j = _post_job(srv.base, [("image", "a.png", "image/png", b"x"), ("audio", "big.wav", "audio/wav", b"RIFF" + b"\x00" * 600)])
        assert status == 413 and "audio: too large" in j["detail"]
        # body over MAX_BODY_BYTES is refused before it is read
        monkeypatch.setattr(service, "MAX_BODY_BYTES", 4096)
        status, j = _post_job(srv.base, [("image", "a.png", "image/png", b"x" * 5000), ("audio", "v.wav", "audio/wav", b"RIFF")])
        assert status == 413 and "request too large" in j["detail"]


def test_non_multipart_post_is_415_and_missing_boundary_is_400(service, tmp_path):
    worker = _worker(service, tmp_path, _fake_runner([]))
    with _Server(service, worker) as srv:
        status, j = _json_request(srv.base + "/jobs", "POST", b'{"image": 1}', {"Content-Type": "application/json"})
        assert status == 415
        status, j = _json_request(srv.base + "/jobs", "POST", b"--x\r\n\r\n", {"Content-Type": "multipart/form-data"})
        assert status == 400 and j["detail"] == "bad multipart body"


def test_unknown_and_malformed_job_ids_are_404(service, tmp_path):
    worker = _worker(service, tmp_path, _fake_runner([]))
    with _Server(service, worker) as srv:
        for path in ("/jobs/" + "0" * 32, "/jobs/not-a-job", "/jobs/../../etc/passwd", "/jobs/" + "0" * 32 + "/output", "/nope"):
            status, j = _json_request(srv.base + path)
            assert status == 404, path


def test_output_before_finishing_is_409_then_200(service, tmp_path):
    gate = threading.Event()
    entered = threading.Event()

    def blocking(job_id, work, spec, progress):
        entered.set()
        gate.wait(10)
        out = Path(work) / "out.mp4"
        out.write_bytes(FAKE_MP4)
        return out

    worker = _worker(service, tmp_path, blocking)
    with _Server(service, worker) as srv:
        status, ans = _post_job(srv.base, [("image", "a.png", "image/png", _image()), ("audio", "v.wav", "audio/wav", b"RIFF" + b"\x00" * 64)])
        assert status == 200
        assert entered.wait(5)
        status, j = _json_request(srv.base + "/jobs/" + ans["id"])
        assert status == 200 and j["status"] == "running" and j["stage"] == "prepare"
        status, hdrs, raw = _request(srv.base + "/jobs/" + ans["id"] + "/output")
        assert status == 409 and json.loads(raw)["detail"] == "not ready"
        status, health = _json_request(srv.base + "/health")
        assert health["busy"] is True
        gate.set()
        job = _wait(srv.base, ans["id"])
        assert job["status"] == "succeeded"
        status, hdrs, data = _request(srv.base + "/jobs/" + ans["id"] + "/output")
        assert status == 200 and data == FAKE_MP4


def test_runner_failure_hides_details_and_marks_failed(service, tmp_path, monkeypatch):
    def boom(job_id, work, spec, progress):
        progress("inference", 30)
        raise RuntimeError("C:\\secret\\path exploded")

    worker = _worker(service, tmp_path, boom)
    with _Server(service, worker) as srv:
        status, ans = _post_job(srv.base, [("image", "a.png", "image/png", _image()), ("audio", "v.wav", "audio/wav", b"RIFF" + b"\x00" * 64)])
        job = _wait(srv.base, ans["id"])
        status, hdrs, raw = _request(srv.base + "/jobs/" + ans["id"] + "/output")
    assert job["status"] == "failed" and job["stage"] == "failed" and job["error"] == "RuntimeError"
    assert job["progress"] == 30                      # progress does not move backwards on failure
    assert b"secret" not in raw and status == 409
    assert "secret" not in json.dumps(job)           # the error text stays on the PC: only the type name is sent


def test_tiny_or_missing_output_counts_as_failure(service, tmp_path):
    calls = []
    worker = _worker(service, tmp_path, _fake_runner(calls, payload=b"\x00" * 10))
    with _Server(service, worker) as srv:
        status, ans = _post_job(srv.base, [("image", "a.png", "image/png", _image()), ("audio", "v.wav", "audio/wav", b"RIFF" + b"\x00" * 64)])
        job = _wait(srv.base, ans["id"])
    assert job["status"] == "failed" and job["error"] == "RuntimeError"

    def no_file(job_id, work, spec, progress):
        return Path(work) / "does-not-exist.mp4"

    worker2 = _worker(service, tmp_path / "b", no_file)
    with _Server(service, worker2) as srv:
        status, ans = _post_job(srv.base, [("image", "a.png", "image/png", _image()), ("audio", "v.wav", "audio/wav", b"RIFF" + b"\x00" * 64)])
        job = _wait(srv.base, ans["id"])
    assert job["status"] == "failed" and job["error"] == "RuntimeError"


def test_queue_full_returns_429(service, tmp_path):
    gate = threading.Event()
    entered = threading.Event()

    def blocking(job_id, work, spec, progress):
        entered.set()
        gate.wait(10)
        out = Path(work) / "out.mp4"
        out.write_bytes(FAKE_MP4)
        return out

    worker = _worker(service, tmp_path, blocking, max_queue=1)
    files = [("image", "a.png", "image/png", _image()), ("audio", "v.wav", "audio/wav", b"RIFF" + b"\x00" * 64)]
    try:
        with _Server(service, worker) as srv:
            assert _post_job(srv.base, files)[0] == 200          # picked up by the worker
            assert entered.wait(5)
            assert _post_job(srv.base, files)[0] == 200          # fills the single queue slot
            status, j = _post_job(srv.base, files)
            assert status == 429 and "busy" in j["detail"]
            assert len(worker.jobs) == 2                          # the refused job left no state behind
    finally:
        gate.set()


def test_old_jobs_are_evicted_with_their_folders(service, tmp_path):
    calls = []
    worker = _worker(service, tmp_path, _fake_runner(calls), keep_jobs=2)
    files = [("image", "a.png", "image/png", _image()), ("audio", "v.wav", "audio/wav", b"RIFF" + b"\x00" * 64)]
    with _Server(service, worker) as srv:
        ids = []
        for _ in range(3):
            status, ans = _post_job(srv.base, files)
            assert status == 200
            ids.append(ans["id"])
            _wait(srv.base, ans["id"])
            # a previous job may still be finishing; wait for the queue to drain so eviction has run
            deadline = time.time() + 5
            while time.time() < deadline and (len(worker.jobs) > 2 or any(j["status"] == "running" for j in worker.jobs.values())):
                time.sleep(0.02)
    assert len(worker.jobs) <= 2 and ids[0] not in worker.jobs
    assert not (tmp_path / "jobs" / ids[0]).exists()
    assert (tmp_path / "jobs" / ids[-1] / "out.mp4").is_file()


def test_token_auth(service, tmp_path):
    calls = []
    worker = _worker(service, tmp_path, _fake_runner(calls), token="s3cret-token")
    files = [("image", "a.png", "image/png", _image()), ("audio", "v.wav", "audio/wav", b"RIFF" + b"\x00" * 64)]
    with _Server(service, worker) as srv:
        assert _json_request(srv.base + "/health")[0] == 200            # health stays open
        assert _post_job(srv.base, files)[0] == 401
        assert _post_job(srv.base, files, headers={"X-Local-Token": "wrong"})[0] == 401
        status, ans = _post_job(srv.base, files, headers={"X-Local-Token": "s3cret-token"})
        assert status == 200
        assert _json_request(srv.base + "/jobs/" + ans["id"])[0] == 401
        assert _request(srv.base + "/jobs/" + ans["id"] + "/output")[0] == 401
        status, job = _json_request(srv.base + "/jobs/" + ans["id"], headers={"X-Local-Token": "s3cret-token"})
        assert status == 200
        _wait(srv.base, ans["id"], headers={"X-Local-Token": "s3cret-token"})
        status, headers, data = _request(srv.base + "/jobs/" + ans["id"] + "/output", headers={"X-Local-Token": "s3cret-token"})
        assert status == 200 and data == FAKE_MP4


# --- worker: the real runner's command lines (run_command is faked) -------------------------------------------------------

def test_real_runner_builds_the_musetalk_command_and_retries_on_oom(service, tmp_path, monkeypatch):
    calls = []
    inf_calls = []

    def fake_run(cmd, cwd=None, env=None, log=None, on_progress=None, timeout=None):
        cmd = [str(c) for c in cmd]
        calls.append({"cmd": cmd, "cwd": cwd, "env": env, "log": str(log) if log else None})
        if "-m" in cmd and "scripts.inference" in cmd:
            inf_calls.append(cmd)
            if on_progress:
                on_progress(50)
            if len(inf_calls) == 1:      # first attempt: GPU out of memory, no video
                Path(log).write_text("RuntimeError: CUDA out of memory. Tried to allocate 2.00 GiB\n", encoding="utf-8")
                return 1
            cfg_path = Path(cmd[cmd.index("--inference_config") + 1])
            out_dir = Path(cmd[cmd.index("--result_dir") + 1]) / "v15"
            name = re.search(r'result_name:\s*"([^"]+)"', cfg_path.read_text(encoding="utf-8")).group(1)
            out_dir.mkdir(parents=True, exist_ok=True)
            (out_dir / name).write_bytes(FAKE_MP4)
            return 0
        if "-i" in cmd and cmd[-1].endswith("in.mp4") and "libx264" in cmd and "-an" in cmd:
            Path(cmd[-1]).write_bytes(b"converted-video")           # loop video -> in.mp4
        elif "-frames:v" in cmd:
            Path(cmd[-1]).write_bytes(b"converted-photo")            # photo -> in.png
        elif "-c:a" in cmd and "pcm_s16le" in cmd:
            Path(cmd[-1]).write_bytes(b"converted-voice")            # audio -> voice.wav
        elif "-b:v" in cmd:
            Path(cmd[-1]).write_bytes(FAKE_MP4)                      # bitrate re-encode -> out.mp4
        return 0

    monkeypatch.setattr(service, "run_command", fake_run)
    (tmp_path / "ffmpeg").mkdir(parents=True, exist_ok=True)
    (tmp_path / "ffmpeg" / ("ffmpeg.exe" if sys.platform == "win32" else "ffmpeg")).write_bytes(b"")
    worker = _worker(service, tmp_path)
    still = tmp_path / "jobs" / ("a" * 32)
    still.mkdir(parents=True)
    (still / "upload.webp").write_bytes(b"photo-bytes")
    (still / "audio.mp3").write_bytes(b"voice-bytes")
    spec = {"kind": "image", "media": "upload.webp", "audio": "audio.mp3", "fps": 30, "bitrate": "", "batch_size": 8}
    stages = []
    out = worker._run_muse("a" * 32, still, spec, lambda stage, pct: stages.append((stage, pct)))
    assert out == still / "out.mp4" and out.read_bytes() == FAKE_MP4
    # the photo went through ffmpeg to in.png and the audio to a 16 kHz mono wav
    assert (still / "in.png").read_bytes() == b"converted-photo"
    assert (still / "voice.wav").read_bytes() == b"converted-voice"
    cfg = (still / "inference.yaml").read_text(encoding="utf-8")
    assert cfg == 'task_0:\n video_path: "%s"\n audio_path: "%s"\n result_name: "%s.mp4"\n' % (
        (still / "in.png").as_posix(), (still / "voice.wav").as_posix(), "a" * 32)
    assert len(inf_calls) == 2
    first, second = inf_calls
    assert first[0] == sys.executable and first[1:3] == ["-m", "scripts.inference"]
    assert first[first.index("--version") + 1] == "v15"
    assert first[first.index("--fps") + 1] == "30"
    assert first[first.index("--batch_size") + 1] == "8"
    assert first[first.index("--unet_model_path") + 1] == os.path.join("models", "musetalkV15", "unet.pth")
    assert first[first.index("--unet_config") + 1] == os.path.join("models", "musetalkV15", "musetalk.json")
    assert first[first.index("--ffmpeg_path") + 1] == str(tmp_path / "ffmpeg")
    assert "--use_float16" in first
    assert second[second.index("--batch_size") + 1] == "4"      # OOM retry once at batch 4
    assert calls[2]["cwd"] == tmp_path / "MuseTalk"
    assert any(s == "inference" for s, _ in stages) and stages[-1][1] >= 92
    # without a bitrate the MuseTalk CRF 18 file is kept as out.mp4 (moved, not re-encoded)
    assert not any("-b:v" in c["cmd"] for c in calls)

    # a loop video: ffmpeg converts it to in.mp4 (an, h264, the 1920 px cap), MuseTalk gets that video path
    calls.clear()
    inf_calls.clear()
    loop = tmp_path / "jobs" / ("b" * 32)
    loop.mkdir(parents=True)
    (loop / "upload.webm").write_bytes(b"loop-bytes")
    (loop / "audio.wav").write_bytes(b"voice-bytes")
    spec_v = {"kind": "video", "media": "upload.webm", "audio": "audio.wav", "fps": 25, "bitrate": "4M", "batch_size": 8}
    out_v = worker._run_muse("b" * 32, loop, spec_v, lambda stage, pct: None)
    assert out_v == loop / "out.mp4" and out_v.read_bytes() == FAKE_MP4
    conv = [c["cmd"] for c in calls if c["cmd"][1:3] == ["-y", "-v"] and "-an" in c["cmd"] and "libx264" in c["cmd"]]
    assert len(conv) == 1
    assert conv[0][conv[0].index("-i") + 1] == str(loop / "upload.webm") and conv[0][-1] == str(loop / "in.mp4")
    vf = conv[0][conv[0].index("-vf") + 1]
    assert vf == "scale='min(1920,iw)':'min(1920,ih)':force_original_aspect_ratio=decrease,scale=trunc(iw/2)*2:trunc(ih/2)*2"
    assert Path(inf_calls[0][inf_calls[0].index("--inference_config") + 1]).read_text(encoding="utf-8").count('video_path: "%s"' % (loop / "in.mp4").as_posix()) == 1
    recode = [c["cmd"] for c in calls if "-b:v" in c["cmd"]]
    assert len(recode) == 1 and recode[0][recode[0].index("-b:v") + 1] == "4M" and recode[0][recode[0].index("-bufsize") + 1] == "8M"


def test_real_runner_fails_cleanly_when_musetalk_writes_no_video(service, tmp_path, monkeypatch):
    def fake_run(cmd, cwd=None, env=None, log=None, on_progress=None, timeout=None):
        cmd = [str(c) for c in cmd]
        if "-m" in cmd and "scripts.inference" in cmd:
            Path(log).write_text("Error occurred during processing: boom\n", encoding="utf-8")
            return 0
        if "-frames:v" in cmd:
            Path(cmd[-1]).write_bytes(b"photo")
        elif "-c:a" in cmd and "pcm_s16le" in cmd:
            Path(cmd[-1]).write_bytes(b"voice")
        return 0

    monkeypatch.setattr(service, "run_command", fake_run)
    (tmp_path / "ffmpeg").mkdir(parents=True, exist_ok=True)
    (tmp_path / "ffmpeg" / ("ffmpeg.exe" if sys.platform == "win32" else "ffmpeg")).write_bytes(b"")
    worker = _worker(service, tmp_path)
    work = tmp_path / "jobs" / ("c" * 32)
    work.mkdir(parents=True)
    (work / "upload.png").write_bytes(b"photo")
    (work / "audio.wav").write_bytes(b"voice")
    with pytest.raises(RuntimeError):
        worker._run_muse("c" * 32, work, {"kind": "image", "media": "upload.png", "audio": "audio.wav", "fps": 25, "bitrate": "", "batch_size": 8},
                         lambda stage, pct: None)


def test_real_ffmpeg_prepares_webp_and_webm_inputs(service, tmp_path, monkeypatch):
    """The prepare step really runs: a .webp photo becomes in.png, a .webm loop video becomes an h264 in.mp4, audio becomes 16 kHz wav."""
    import shutil
    import subprocess
    if shutil.which("ffmpeg") is None:
        pytest.skip("ffmpeg is not installed on this machine")
    src = tmp_path / "src"
    src.mkdir()
    def ff(*args):
        return subprocess.run(["ffmpeg", "-y", "-v", "error", *[str(a) for a in args]], capture_output=True, timeout=60)
    if ff("-f", "lavfi", "-i", "testsrc=size=320x240", "-frames:v", "1", src / "photo.webp").returncode or \
       ff("-f", "lavfi", "-i", "testsrc=size=320x240:rate=25:duration=1", "-c:v", "libvpx", src / "loop.webm").returncode or \
       ff("-f", "lavfi", "-i", "sine=frequency=440:duration=1", src / "voice.mp3").returncode:
        pytest.skip("this ffmpeg build cannot make the test inputs")

    real_run = service.run_command

    def fake_run(cmd, cwd=None, env=None, log=None, on_progress=None, timeout=None):
        cmd = [str(c) for c in cmd]
        if "-m" in cmd and "scripts.inference" in cmd:      # no GPU here: stand in for MuseTalk with a file big enough to pass the size gate
            out_dir = Path(cmd[cmd.index("--result_dir") + 1]) / "v15"
            out_dir.mkdir(parents=True, exist_ok=True)
            name = re.search(r'result_name:\s*"([^"]+)"', Path(cmd[cmd.index("--inference_config") + 1]).read_text(encoding="utf-8")).group(1)
            (out_dir / name).write_bytes(FAKE_MP4)
            return 0
        return real_run(cmd, cwd=cwd, env=env, log=log, on_progress=on_progress, timeout=timeout)

    monkeypatch.setattr(service, "run_command", fake_run)
    worker = service.MuseTalkWorker(tmp_path / "jobs", tmp_path / "MuseTalk", Path(shutil.which("ffmpeg")).parent)
    for kind, upload, expected in [("image", "upload.webp", "in.png"), ("video", "upload.webm", "in.mp4")]:
        work = tmp_path / "jobs" / ("e" * 32 if kind == "image" else "f" * 32)
        work.mkdir(parents=True)
        shutil.copyfile(src / upload.replace("upload", "photo" if kind == "image" else "loop"), work / upload)
        shutil.copyfile(src / "voice.mp3", work / "audio.mp3")
        out = worker._run_muse(work.name, work, {"kind": kind, "media": upload, "audio": "audio.mp3", "fps": 25, "bitrate": "", "batch_size": 8}, lambda s, p: None)
        assert out == work / "out.mp4" and out.stat().st_size == len(FAKE_MP4)
        assert (work / expected).is_file() and (work / expected).stat().st_size > 0
        assert (work / "voice.wav").read_bytes()[:4] == b"RIFF"
        cfg = (work / "inference.yaml").read_text(encoding="utf-8")
        assert ("video_path: \"%s\"" % (work / expected).as_posix()) in cfg


def test_run_command_streams_progress_and_honours_timeout(service, tmp_path):
    seen = []
    log = tmp_path / "out.log"
    code = service.run_command([sys.executable, "-u", "-c",
                                "import sys,time; print('0%|          | 0/10'); time.sleep(0.05); print('45%|#####     | 4/10', end='\\r'); time.sleep(0.05); print('100%|##########| 10/10', file=sys.stderr); print('done')"],
                               log=log, on_progress=seen.append, timeout=30)
    assert code == 0 and seen and max(seen) == 100 and 45 in seen
    assert "100%|##########| 10/10" in log.read_text(encoding="utf-8", errors="replace")

    t0 = time.time()
    code = service.run_command([sys.executable, "-c", "import time; time.sleep(30)"], log=tmp_path / "t.log", timeout=0.5)
    assert code == -9 and time.time() - t0 < 15


def test_multipart_parser_handles_binary_files_and_fields(service):
    payload = bytes(range(256)) * 4 + b"\r\n--not-the-boundary\r\n"
    body, ctype = _multipart({"fps": "30", "bitrate": "4M"},
                             [("image", "my photo.jpg", "image/jpeg", payload), ("audio", "v.wav", "audio/wav", b"RIFF....WAVE")])
    fields, files = service.parse_multipart(body, ctype)
    assert fields == {"fps": "30", "bitrate": "4M"}
    assert files["image"] == ("my photo.jpg", "image/jpeg", payload)
    assert files["audio"] == ("v.wav", "audio/wav", b"RIFF....WAVE")


# --- run_demo.py: /__musetalk relay and /__engine/musetalk -------------------------------------------------------------------

def _load_run_demo(tmp_path):
    """Execute tools/run_demo.py with its docker bootstrap and the blocking serve_forever() removed, so its real H handler and
    switch_engine() can be exercised on this machine (no Docker, no GPU)."""
    src = RUN_DEMO.read_text(encoding="utf-8")
    a = src.index('sh("docker", "stop", "ais-engine", check=False)')
    b = src.index("DEMO_USER = json.dumps(")
    c = src.index('print(f"engine ready:')
    cut = src[:a] + "pass   # docker bootstrap skipped by the test\n" + src[b:c]
    ns = {"__file__": str(RUN_DEMO), "__name__": "run_demo_under_test"}
    old_argv = sys.argv
    sys.argv = [str(RUN_DEMO)]
    try:
        exec(compile(cut, str(RUN_DEMO), "exec"), ns)
    finally:
        sys.argv = old_argv
    return ns


def test_run_demo_relays_musetalk_and_guards_the_post(service, tmp_path):
    ns = _load_run_demo(tmp_path)
    calls = []
    worker = _worker(service, tmp_path, _fake_runner(calls), token="relay-token")
    worker_srv = service.make_server(worker, "127.0.0.1", 0)
    threading.Thread(target=worker_srv.serve_forever, daemon=True).start()
    ns["MUSETALK_URL"] = "http://127.0.0.1:%d" % worker_srv.server_address[1]
    ns["MUSETALK_TOKEN"] = "relay-token"
    site_server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(ns["H"], directory=str(SITE)))
    threading.Thread(target=site_server.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d" % site_server.server_address[1]
    try:
        status, hdrs, raw = _request(base + "/__musetalk/health")
        assert status == 200 and json.loads(raw)["engine"] == "musetalk-1.5"
        body, ctype = _multipart(None, [("image", "a.png", "image/png", _image()), ("audio", "v.wav", "audio/wav", b"RIFF" + b"\x00" * 64)])
        # without the page's X-Ais-Demo header the relay refuses to start GPU work
        assert _request(base + "/__musetalk/jobs", "POST", body, {"Content-Type": ctype})[0] == 403
        status, hdrs, raw = _request(base + "/__musetalk/jobs", "POST", body, {"Content-Type": ctype, "X-Ais-Demo": "1"})
        assert status == 200
        job_id = json.loads(raw)["id"]
        job = _wait(base + "/__musetalk", job_id)
        assert job["status"] == "succeeded"
        status, hdrs, data = _request(base + "/__musetalk/jobs/" + job_id + "/output")
        assert status == 200 and hdrs.get("Content-Type") == "video/mp4" and data == FAKE_MP4
        # the relay only forwards the four known paths
        assert _request(base + "/__musetalk/jobs/../../secret")[0] == 404
        assert _request(base + "/__musetalk/other")[0] == 404
        # worker stopped: the page gets a 503 instead of a hung request
        worker_srv.shutdown()
        worker_srv.server_close()
        status, hdrs, raw = _request(base + "/__musetalk/health")
        assert status == 503 and "offline" in json.loads(raw)["detail"]
        status, hdrs, raw = _request(base + "/__musetalk/jobs", "POST", body, {"Content-Type": ctype, "X-Ais-Demo": "1"})
        assert status == 503
        # the relay never exposes the local token to the browser and the page HTML gets AIS_LIVE_CONFIG injected
        page = _request(base + "/ko/studio-video.html")[2].decode("utf-8")
        assert "AIS_LIVE_CONFIG" in page and "relay-token" not in page and "id=\"mtlroot\"" in page
    finally:
        site_server.shutdown()
        site_server.server_close()


def test_run_demo_engine_switch_knows_musetalk(service, tmp_path, monkeypatch):
    ns = _load_run_demo(tmp_path)
    assert set(ns["_ENG"]) == {"vton", "i23d", "musetalk"}
    mt = ns["_ENG"]["musetalk"]
    assert mt["port"] == 8902 and mt["match"] == "musetalk_service" and mt["script"] == "musetalk_service.py"
    assert mt["py"] == r"C:\dev\seoa_musetalk\venv\Scripts\python.exe"
    assert mt["args"][:4] == ["--host", "127.0.0.1", "--port", "8902"]
    assert mt["args"][4] == "--token" and mt["args"][5] == ns["MUSETALK_TOKEN"]
    assert mt["dir"].endswith("local_musetalk")

    ran, popen, freed = [], [], []
    healthy_ports = set()
    monkeypatch.setattr(ns["subprocess"], "run", lambda *a, **k: ran.append((a, k)) or types.SimpleNamespace(returncode=0, stderr="", stdout=""))
    monkeypatch.setattr(ns["subprocess"], "Popen", lambda *a, **k: popen.append((a, k)) or types.SimpleNamespace())
    monkeypatch.setattr(ns["time"], "sleep", lambda *a: None)
    monkeypatch.setitem(ns, "_healthy", lambda port: port in healthy_ports)
    monkeypatch.setitem(ns, "_stop_lhm", lambda: None)
    monkeypatch.setattr(urllib.request, "urlopen", lambda rq, *a, **k: freed.append(rq.full_url) or types.SimpleNamespace(status=200, read=lambda: b"{}"))

    # switch off: nothing happens
    ns["ENGINE_SWITCH"] = False
    assert ns["switch_engine"]("musetalk") == (False, "switch disabled")

    # start musetalk: other PC engines are stopped by name, ComfyUI models are freed, the worker starts in its own venv
    ns["ENGINE_SWITCH"] = True
    mt["dir"] = str(tmp_path)
    mt["py"] = sys.executable
    monkeypatch.setitem(ns, "_healthy", lambda port: port in healthy_ports or (popen and port == 8902))
    ok, info = ns["switch_engine"]("musetalk")
    assert (ok, info) == (True, "started")
    assert ran and "powershell" in ran[0][0][0][0]
    kill_cmd = ran[0][0][0][-1]
    assert "local_qwen_service|local_vton_service|local_i23d_service" in kill_cmd and "musetalk_service" not in kill_cmd
    assert "http://127.0.0.1:8188/free" in freed
    assert popen and popen[0][0][0] == [sys.executable, "musetalk_service.py", "--host", "127.0.0.1", "--port", "8902", "--token", ns["MUSETALK_TOKEN"]]

    # already running and nothing else is holding the GPU -> no kill / no second process
    ran.clear(); popen.clear(); freed.clear()
    healthy_ports.add(8902)
    assert ns["switch_engine"]("musetalk") == (True, "already running")
    assert not ran and not popen

    # asking for vton stops the MuseTalk worker too
    monkeypatch.setitem(ns, "_healthy", lambda port: port in healthy_ports)
    healthy_ports.clear()
    ok, info = ns["switch_engine"]("vton")
    assert ok is False and info == "python not found"   # C:\dev paths do not exist here; the kill command was still built
    assert "musetalk_service" in ran[0][0][0][-1] and "local_i23d_service" in ran[0][0][0][-1]


# --- site/ko|en/studio-video.html: slideshow intact + the new lip-sync section ----------------------------------------------

def _ids(html):
    return re.findall(r'\sid="([^"]+)"', html)


@pytest.mark.parametrize("path", [KO, EN], ids=["ko", "en"])
def test_slideshow_is_intact(path):
    s = path.read_text(encoding="utf-8")
    for marker in ('id="rail"', 'id="pans"', 'id="cv"', 'id="clips"', 'id="mk"', 'id="pv"', 'id="aigen"', 'id="out"', 'id="dl"',
                   "function frame(", "function timeline(", "MediaRecorder", "AISLIB.fullstage", "function sheet()", "function play()"):
        assert marker in s, marker
    # the slideshow section still comes first under <main>, the lip-sync section is a second <section> child (AIS.gate hides only those)
    main = s[s.index('<main id="main">'):s.index("</main>")]
    assert main.count('<section id="lipsync"') == 1
    assert main.index('<div class="mb vd">') < main.index('<section id="lipsync"')
    assert main.index('<section id="lipsync"') < len(main)
    assert main.count("<section") == main.count("</section>")
    # no duplicate element id anywhere on the page after the addition
    ids = _ids(s)
    dups = sorted({x for x in ids if ids.count(x) > 1})
    assert not dups, dups


@pytest.mark.parametrize("path,lang", [(KO, "ko"), (EN, "en")])
def test_lipsync_section_is_complete_and_warns_correctly(path, lang):
    s = path.read_text(encoding="utf-8")
    section = s[s.index('<section id="lipsync"'):s.index("</section>", s.index('<section id="lipsync"'))]
    for marker in ('id="mtlroot"', 'id="mtl-tab-lib"', 'id="mtl-lib"', 'id="mtl-tab-up"', 'id="mtl-rights"', 'id="mtl-file"',
                   'id="mtl-pv"', 'id="mtl-audio"', 'id="mtl-fps"', 'id="mtl-bitrate"', 'id="mtl-go"', 'id="mtl-progwrap"',
                   'id="mtl-bar"', 'id="mtl-out"', 'id="mtl-dl"', 'id="mtl-save"', 'id="mtl-off"', "MuseTalk 1.5"):
        assert marker in section, marker
    # a photo OR a base loop video can be uploaded, and the audio is .wav/.mp3
    assert 'accept="%s"' % PHOTO_ACCEPT in section
    assert 'accept=".wav,.mp3,audio/wav,audio/mpeg"' in section
    # fps choices include the verified 25 and an optional bitrate (auto by default)
    assert '<option value="25" selected>' in section and 'value="30"' in section and 'value="24"' in section
    assert '<option value="" selected>' in section and 'value="4M"' in section and 'value="2M"' in section
    # disclosure: still photo = mouth only; loop video with blink / head / hand motion recommended; MuseTalk #431 licence caveat
    if lang == "ko":
        assert "입만 움직이고 고개·눈깜빡임·손은 고정" in section
        assert "자연스러운 눈·고개·손 움직임이 든 5~10초 루프 영상" in section and "루프 영상 권장" in section
        assert "TMElyralab/MuseTalk #431" in section and "NOTICE 2" in section and "상업적 이용 전 라이선스 확인" in section
        assert "musetalk_service.py" in section and "8902" in section
    else:
        assert "head, blink and hands stay frozen" in section
        assert "5–10 s loop video with natural eye, head and hand motion" in section and "loop video recommended" in section
        assert "TMElyralab/MuseTalk #431" in section and "NOTICE 2" in section and "confirm the licence before commercial use" in section
        assert "musetalk_service.py" in section and "8902" in section
    # the script wires the relay and the engine switch
    script = s[s.index('<script id="mtl-js">'):s.index("</script>", s.index('<script id="mtl-js">'))]
    for marker in ("/__musetalk/jobs", "/__musetalk/jobs/'+jobId", "/output", "/__engine/musetalk", "'X-Ais-Demo':'1'",
                   "fd.append('image'", "fd.append('audio'", "if(sel.kind==='image') fd.append('fps'", "bitrate", "mtl-progwrap",
                   "AISLIB.addRender", "AIS.download", "AIS_LIVE_CONFIG", "mtl-save"):
        assert marker in script, marker
    # the browser never talks to the worker directly nor handles the local token
    assert "127.0.0.1" not in script and "X-Local-Token" not in script and "http://" not in script and "https://" not in script
    assert "/__musetalk/" in script and "fetch('/__musetalk" in script


# --- script to voice (POST /tts): presets, mock synthesis, edge-tts missing -> 503 ---------------------------------------------

FAKE_MP3 = b"ID3\x04\x00\x00\x00\x00\x00\x00" + b"\x00" * 2048     # bigger than MIN_MP3_BYTES
ANNOUNCERS_JSON = SITE / "assets" / "announcers" / "announcers.json"
VOICES_JSON = SITE / "assets" / "announcers" / "voices.json"
# Real ShortNames returned by edge_tts.list_voices() on 2026-12-26 (309 voices total; ko-KR has only these three).
REAL_EDGE_TTS_VOICES = {
    "ko-KR-SunHiNeural", "ko-KR-InJoonNeural", "ko-KR-HyunsuMultilingualNeural",
    "en-US-JennyNeural", "en-US-AriaNeural", "en-US-AvaMultilingualNeural", "en-US-EmmaMultilingualNeural",
    "en-US-GuyNeural", "en-US-AndrewMultilingualNeural", "en-US-BrianMultilingualNeural",
}


def _post_tts(base, fields, headers=None):
    body, ctype = _multipart(fields, None)
    h = {"Content-Type": ctype}
    h.update(headers or {})
    return _request(base + "/tts", "POST", body, h)


def _fake_tts(calls, payload=None):
    data = FAKE_MP3 if payload is None else payload

    def runner(script, voice, rate, pitch, out):
        calls.append({"script": script, "voice": voice, "rate": rate, "pitch": pitch, "out": Path(out)})
        Path(out).write_bytes(data)
    return runner


def _tts_worker(service, tmp_path, tts_runner=None, **kw):
    return _worker(service, tmp_path, _fake_runner([]), tts_runner=tts_runner, **kw)


def test_tts_returns_audio_mpeg_with_voice_rate_pitch(service, tmp_path):
    calls = []
    worker = _tts_worker(service, tmp_path, _fake_tts(calls))
    with _Server(service, worker) as srv:
        status, hdrs, data = _post_tts(srv.base, {"script": "안녕하세요. 오늘의 소식을 전해 드립니다.",
                                                  "voice": "ko-KR-SunHiNeural", "rate": "+8%", "pitch": "+3Hz"})
    assert status == 200 and data == FAKE_MP3
    assert hdrs.get("Content-Type") == "audio/mpeg"
    assert 'filename="tts.mp3"' in hdrs.get("Content-Disposition", "")
    assert calls and calls[0]["script"] == "안녕하세요. 오늘의 소식을 전해 드립니다."
    assert calls[0]["voice"] == "ko-KR-SunHiNeural" and calls[0]["rate"] == "+8%" and calls[0]["pitch"] == "+3Hz"
    # the temporary mp3 folder is removed after the bytes are read
    assert not calls[0]["out"].exists() and not calls[0]["out"].parent.exists()
    assert not worker.jobs          # TTS never touches the GPU job queue


def test_dain_preset_uses_private_qwen_clone_runner(service, tmp_path):
    calls = []
    def clone_runner(script, out_path):
        calls.append(script)
        Path(out_path).write_bytes(FAKE_MP3)
    worker = _tts_worker(service, tmp_path, None, qwen_clone_runner=clone_runner)
    with _Server(service, worker) as srv:
        status, headers, data = _post_tts(srv.base, {
            "script": "\uC548\uB155\uD558\uC138\uC694. \uB2E4\uC778\uC785\uB2C8\uB2E4. \uC624\uB298\uB3C4 \uC88B\uC740 \uD558\uB8E8 \uBCF4\uB0B4\uC138\uC694.", "preset": "dain"
        })
    assert status == 200 and data == FAKE_MP3
    assert headers.get("Content-Type") == "audio/mpeg"
    assert calls == ["\uC548\uB155\uD558\uC138\uC694. \uB2E4\uC778\uC785\uB2C8\uB2E4. \uC624\uB298\uB3C4 \uC88B\uC740 \uD558\uB8E8 \uBCF4\uB0B4\uC138\uC694."]


def test_dain_clone_does_not_fall_back_to_generic_voice_when_unconfigured(service, tmp_path, monkeypatch):
    monkeypatch.setattr(service, "qwen_tts_available", lambda: False)
    monkeypatch.setenv("DAIN_CLONE_BACKEND", "qwen3_tts")
    worker = _tts_worker(service, tmp_path, None)
    with _Server(service, worker) as srv:
        status, _headers, raw = _post_tts(srv.base, {
            "script": "\uC548\uB155\uD558\uC138\uC694. \uB2E4\uC778\uC785\uB2C8\uB2E4.", "preset": "dain"
        })
    assert status == 503
    assert "Qwen3-TTS clone engine" in json.loads(raw)["detail"]


def test_tts_defaults_and_normalises_rate_and_pitch(service, tmp_path):
    calls = []
    worker = _tts_worker(service, tmp_path, _fake_tts(calls))
    with _Server(service, worker) as srv:
        assert _post_tts(srv.base, {"script": "hello", "voice": "en-US-JennyNeural"})[0] == 200
        assert _post_tts(srv.base, {"script": "hello", "voice": "ko-KR-InJoonNeural", "rate": "8%", "pitch": "-2hz"})[0] == 200
    assert calls[0]["rate"] == "+0%" and calls[0]["pitch"] == "+0Hz"
    assert calls[1]["rate"] == "+8%" and calls[1]["pitch"] == "-2Hz"


def test_tts_without_edge_tts_is_503_with_install_hint_and_server_survives(service, tmp_path, monkeypatch):
    monkeypatch.setattr(service, "edge_tts_available", lambda: False)
    worker = _tts_worker(service, tmp_path, None)
    with _Server(service, worker) as srv:
        status, hdrs, raw = _post_tts(srv.base, {"script": "hi", "voice": "en-US-GuyNeural"})
        j = json.loads(raw)
        assert status == 503
        assert "edge-tts is not installed" in j["detail"] and "pip install edge-tts" in j["detail"]
        # the worker did not crash: health still answers and says TTS is not ready, and /tts keeps answering 503
        status, health = _json_request(srv.base + "/health")
        assert status == 200 and health["ok"] is True and health["tts_ready"] is False
        status, hdrs, raw = _post_tts(srv.base, {"script": "hi", "voice": "en-US-GuyNeural"})
        assert status == 503 and "pip install edge-tts" in json.loads(raw)["detail"]


def test_health_reports_tts_ready_when_edge_tts_or_a_runner_is_there(service, tmp_path, monkeypatch):
    monkeypatch.setattr(service, "edge_tts_available", lambda: False)
    worker = _tts_worker(service, tmp_path, _fake_tts([]))
    with _Server(service, worker) as srv:
        assert _json_request(srv.base + "/health")[1]["tts_ready"] is True
    monkeypatch.setattr(service, "edge_tts_available", lambda: True)
    plain = _tts_worker(service, tmp_path, None)
    with _Server(service, plain) as srv:
        assert _json_request(srv.base + "/health")[1]["tts_ready"] is True


@pytest.mark.parametrize("fields,want_detail", [
    ({"voice": "ko-KR-SunHiNeural"}, "script is required"),
    ({"script": "   \n ", "voice": "ko-KR-SunHiNeural"}, "script is required"),
    ({"script": "x" * 2001, "voice": "ko-KR-SunHiNeural"}, "script is too long"),
    ({"script": "hi", "voice": "ko-KR-JiMinNeural"}, "voice must be a real edge-tts voice"),   # not offered by edge-tts any more
    ({"script": "hi", "voice": "en-US-NotAVoiceNeural"}, "voice must be a real edge-tts voice"),
    ({"script": "hi", "voice": "en-US-JennyNeural", "rate": "fast"}, "rate must look like"),
    ({"script": "hi", "voice": "en-US-JennyNeural", "rate": "+150%"}, "rate must be between -50% and +100%"),
    ({"script": "hi", "voice": "en-US-JennyNeural", "pitch": "high"}, "pitch must look like"),
    ({"script": "hi", "voice": "en-US-JennyNeural", "pitch": "+60Hz"}, "pitch must be between -50Hz and +50Hz"),
])
def test_tts_invalid_input_is_422(service, tmp_path, fields, want_detail):
    calls = []
    worker = _tts_worker(service, tmp_path, _fake_tts(calls))
    with _Server(service, worker) as srv:
        status, hdrs, raw = _post_tts(srv.base, fields)
    assert status == 422 and want_detail in json.loads(raw)["detail"]
    assert not calls


def test_tts_auth_format_and_size(service, tmp_path, monkeypatch):
    calls = []
    worker = _tts_worker(service, tmp_path, _fake_tts(calls), token="tts-secret")
    with _Server(service, worker) as srv:
        body, ctype = _multipart({"script": "hi", "voice": "en-US-GuyNeural"}, None)
        assert _request(srv.base + "/tts", "POST", body, {"Content-Type": ctype})[0] == 401
        assert _request(srv.base + "/tts", "POST", body, {"Content-Type": ctype, "X-Local-Token": "wrong"})[0] == 401
        assert _request(srv.base + "/tts", "POST", json.dumps({"script": "hi"}).encode(),
                        {"Content-Type": "application/json", "X-Local-Token": "tts-secret"})[0] == 415
        assert _request(srv.base + "/tts")[0] == 404          # GET /tts is not a path
        monkeypatch.setattr(service, "MAX_TTS_BODY_BYTES", 128)
        body, ctype = _multipart({"script": "x" * 300, "voice": "en-US-GuyNeural"}, None)
        assert _request(srv.base + "/tts", "POST", body, {"Content-Type": ctype, "X-Local-Token": "tts-secret"})[0] == 413
    assert not calls


def test_tts_synthesis_failure_is_502_without_details(service, tmp_path):
    def boom(script, voice, rate, pitch, out):
        raise RuntimeError("C:\\secret\\edge_tts exploded")

    worker = _tts_worker(service, tmp_path, boom)
    with _Server(service, worker) as srv:
        status, hdrs, raw = _post_tts(srv.base, {"script": "hi", "voice": "en-US-GuyNeural"})
        j = json.loads(raw)
        assert status == 502 and "secret" not in raw.decode("utf-8") and "failed" in j["detail"]
        # an empty/short file is a failure too
        status2, _, raw2 = _post_tts(srv.base, {"script": "hi", "voice": "en-US-GuyNeural"})
        assert status2 == 502
    tiny = _tts_worker(service, tmp_path, _fake_tts([], payload=b"ID3"))
    with _Server(service, tiny) as srv:
        status, hdrs, raw = _post_tts(srv.base, {"script": "hi", "voice": "en-US-GuyNeural"})
    assert status == 502 and "no audio" in json.loads(raw)["detail"]


def test_edge_tts_runner_uses_communicate_with_voice_rate_pitch(service, tmp_path, monkeypatch):
    seen = []

    def fake_run(cmd, **kw):
        seen.append(([str(c) for c in cmd], kw))
        Path(cmd[6]).write_bytes(FAKE_MP3)      # argv: voice, rate, pitch, out, text
        return 0

    monkeypatch.setattr(service, "run_command", fake_run)
    worker = _tts_worker(service, tmp_path, None)
    worker._run_edge_tts("안녕하세요", "ko-KR-SunHiNeural", "+18%", "+2Hz", tmp_path / "voice.mp3")
    cmd, kw = seen[0]
    assert cmd[:3] == [sys.executable, "-c", service._EDGE_TTS_CODE]
    assert "edge_tts.Communicate(text, voice, rate=rate, pitch=pitch)" in cmd[2]
    assert cmd[3:6] == ["ko-KR-SunHiNeural", "+18%", "+2Hz"] and cmd[6] == str(tmp_path / "voice.mp3") and cmd[7] == "안녕하세요"
    assert kw.get("timeout") == worker.tts_timeout

    monkeypatch.setattr(service, "run_command", lambda cmd, **kw: 1)
    with pytest.raises(RuntimeError):
        worker._run_edge_tts("hi", "en-US-GuyNeural", "+0%", "+0Hz", tmp_path / "v2.mp3")


def test_edge_tts_available_checks_the_running_interpreter(service, monkeypatch):
    monkeypatch.setattr(service.importlib.util, "find_spec", lambda name: object() if name == "edge_tts" else None)
    assert service.edge_tts_available() is True
    monkeypatch.setattr(service.importlib.util, "find_spec", lambda name: None)
    assert service.edge_tts_available() is False

    def broken(name):
        raise ValueError(name)
    monkeypatch.setattr(service.importlib.util, "find_spec", broken)
    assert service.edge_tts_available() is False


def test_voice_presets_are_real_edge_tts_voices_and_match_the_site_manifest(service):
    doc = json.loads(VOICES_JSON.read_text(encoding="utf-8"))
    presets = doc["presets"]
    assert len(presets) >= 10 and len(presets) == len(service.VOICE_PRESETS)
    assert len({p["id"] for p in presets}) == len(presets)
    site = [(p["id"], p["voice"], p["rate"], p["pitch"], p["gender"], p["lang"], p["engine"], p["style"], p["timbre"], p.get("pitch_shift", 0)) for p in presets]
    srv = [(p["id"], p["voice"], p["rate"], p["pitch"], p["gender"], p["lang"], p["engine"], p["style"], p["timbre"], p.get("pitch_shift", 0)) for p in service.VOICE_PRESETS]
    assert site == srv
    for p in presets:
        assert p["voice"] in REAL_EDGE_TTS_VOICES, p["voice"]
        assert p["voice"] in service.VOICE_IDS
        assert service._rate_field(p["rate"]) == p["rate"] and service._pitch_field(p["pitch"]) == p["pitch"]
        assert p["gender"] in ("f", "m") and p["lang"] in ("ko", "en")
        for key in ("name", "tone", "desc"):
            assert p[key]["ko"] and p[key]["en"]
    by_id = {p["id"]: p for p in presets}
    assert by_id["dain"]["clone_engine"] == "qwen3_tts"
    assert [i for i, v in by_id.items() if v.get("clone_engine")] == ["seoa", "dain", "yujin", "dana", "yurim", "hayeon", "seorin", "doyun"]
    # Hosted compatibility retains Supertonic metadata; local Dain synthesis overrides it with Qwen3-TTS cloning.
    assert [by_id[i]["style"] for i in ("seoa", "dain", "yujin", "dana")] == ["F3", "F2", "F4", "F5"]
    assert all(by_id[i]["engine"] == "supertonic" for i in ("seoa", "dain", "yujin", "dana"))
    # the two added clone voices keep their own hosted-fallback styles (F1/F2) and local reference voices
    assert [by_id[i]["style"] for i in ("yurim", "hayeon")] == ["F1", "F2"]
    assert all(by_id[i]["clone_engine"] == "qwen3_tts" and by_id[i]["gender"] == "f" for i in ("yurim", "hayeon"))
    # Seorin: dedicated clone voice, own private reference (private_assets/voices/seorin) and its own hosted fallback
    # (Supertonic 3 F3 at -4% / -1Hz edge): shares the F3 style with Seoa but not Seoa's exact fallback tone.
    assert by_id["seorin"]["clone_engine"] == "qwen3_tts" and by_id["seorin"]["gender"] == "f" and by_id["seorin"]["lang"] == "ko"
    assert by_id["seorin"]["name"] == {"ko": "서린", "en": "Seorin"}
    assert (by_id["seorin"]["style"], by_id["seorin"]["rate"], by_id["seorin"]["pitch"]) == ("F3", "-4%", "-1Hz")
    assert (by_id["seorin"]["style"], by_id["seorin"]["rate"], by_id["seorin"]["pitch"]) != (by_id["seoa"]["style"], by_id["seoa"]["rate"], by_id["seoa"]["pitch"])
    assert len({by_id[i]["timbre"] for i in ("dain", "yujin", "dana")}) == 3  # fallback formant shifts differ too
    for i in ("seoa", "dain", "yujin", "dana", "yurim", "hayeon", "seorin"):
        sample = SITE / by_id[i]["sample"].lstrip("/")
        assert sample.name.endswith(".mp3.b64") and sample.is_file()
        import base64 as _b64
        raw = _b64.b64decode(sample.read_text())
        assert len(raw) > 10_000 and (raw[:3] == b"ID3" or raw[0] == 0xFF)  # a real MP3 preview of that voice
    # edge fallback voices stay real ShortNames: Korean male InJoon/Hyunsu, English Jenny/Aria/Guy/Andrew
    assert by_id["seoa"]["voice"] == "ko-KR-SunHiNeural" and (by_id["seoa"]["rate"], by_id["seoa"]["pitch"]) == ("+0%", "+0Hz")
    assert by_id["dain"]["voice"] == "ko-KR-SunHiNeural" and (by_id["dain"]["rate"], by_id["dain"]["pitch"]) == ("-12%", "+0Hz")
    assert by_id["yujin"]["voice"] == "ko-KR-SunHiNeural" and (by_id["yujin"]["rate"], by_id["yujin"]["pitch"]) == ("+18%", "+2Hz")
    assert by_id["dana"]["voice"] == "ko-KR-SunHiNeural" and (by_id["dana"]["rate"], by_id["dana"]["pitch"]) == ("-6%", "-2Hz")
    assert by_id["doyun"]["voice"] == "ko-KR-InJoonNeural" and (by_id["doyun"]["rate"], by_id["doyun"]["pitch"]) == ("+0%", "+0Hz")
    assert by_id["siu"]["voice"] == "ko-KR-InJoonNeural" and (by_id["siu"]["rate"], by_id["siu"]["pitch"]) == ("+14%", "+2Hz")
    assert by_id["minjae"]["voice"] == "ko-KR-InJoonNeural" and (by_id["minjae"]["rate"], by_id["minjae"]["pitch"]) == ("-6%", "-3Hz")
    assert by_id["hyunsu"]["voice"] == "ko-KR-HyunsuMultilingualNeural"
    assert by_id["jenny"]["voice"] == "en-US-JennyNeural" and by_id["aria"]["voice"] == "en-US-AriaNeural"
    assert by_id["guy"]["voice"] == "en-US-GuyNeural" and by_id["andrew"]["voice"] == "en-US-AndrewMultilingualNeural"
    ko_f = [p for p in presets if p["lang"] == "ko" and p["gender"] == "f"]
    ko_m = [p for p in presets if p["lang"] == "ko" and p["gender"] == "m"]
    en = [p for p in presets if p["lang"] == "en"]
    assert len(ko_f) >= 4 and len(ko_m) >= 4 and len(en) >= 4
    # never a made-up Korean voice id (edge-tts has no JiMin/SeoHyeon/SoonBok/YuJin Korean voices)
    assert all(p["voice"] in REAL_EDGE_TTS_VOICES for p in presets)
    assert "ko-KR-JiMinNeural" not in service.VOICE_IDS


# --- announcer library manifest (site/assets/announcers/announcers.json) -------------------------------------------------------

def _blob_file(ref):
    h = ref.rsplit("/", 1)[-1]
    for folder in ("_blob_local", "_blob_hires", "_blob_cat"):
        p = SITE / folder / (h + ".webp")
        if p.is_file():
            return p
    return None


def _manifest():
    return json.loads(ANNOUNCERS_JSON.read_text(encoding="utf-8"))["items"]


def test_announcer_manifest_has_the_presets_and_real_light_assets(service):
    items = _manifest()
    assert [x["id"] for x in items] == ["seoa_3d", "seoa", "cg17", "cg17_front", "cg10", "cg10_front", "cg12", "cg12_front", "cg13", "cg13_front", "cg14", "cg14_front", "cg4", "doyun", "cg10_ots", "seorin_ots", "cg10_stand", "seorin_stand", "cg10_full", "seorin_full", "chaewon_front", "chaewon_stand", "soyul_front", "soyul_stand", "nayeon_front", "nayeon_stand", "jia_front", "jia_stand", "sofia_front", "sofia_stand", "harin_front", "harin_stand", "rua_front", "rua_stand", "mari_front", "mari_stand", "thea_front", "thea_stand", "adele_front", "adele_stand", "sera_front", "sera_stand", "ria_front", "ria_stand", "harin_adj_front", "harin_adj_stand", "rua_adj_front", "rua_adj_stand", "mari_adj_front", "mari_adj_stand", "thea_adj_front", "thea_adj_stand", "adele_adj_front", "adele_adj_stand", "sera_adj_front", "sera_adj_stand", "ria_adj_front", "ria_adj_stand"]
    names = {x["id"]: (x["name"]["ko"], x["name"]["en"]) for x in items}
    assert names["seoa_3d"] == ("서아 3D", "Seoa 3D") and names["seoa"] == ("서아", "Seoa")
    assert names["cg17"][0] == "다인" and names["cg10"][0] == "유진" and names["cg12"][0] == "하연"
    assert names["cg13"][0] == "단아" and names["cg14"][0] == "유림" and names["cg4"][0] == "지수" and names["doyun"][0] == "도윤"
    # frontal variants sit next to their originals as separate cards (originals unchanged)
    assert names["cg17_front"][0] == "다인 정면" and names["cg10_front"][0] == "유진 정면"
    assert names["cg10_ots"] == ("유진 OTS", "Yujin OTS") and names["seorin_ots"] == ("서린 OTS", "Seorin OTS")
    assert names["cg10_stand"] == ("유진 스탠딩", "Yujin Standing") and names["seorin_stand"] == ("서린 스탠딩", "Seorin Standing")
    assert names["cg10_full"] == ("유진 전신", "Yujin Full") and names["seorin_full"] == ("서린 전신", "Seorin Full")
    assert names["chaewon_front"] == ("채원 정면", "Chaewon Front") and names["chaewon_stand"] == ("채원 스탠딩", "Chaewon Standing")
    assert names["soyul_front"] == ("소율 정면", "Soyul Front") and names["soyul_stand"] == ("소율 스탠딩", "Soyul Standing")
    assert names["nayeon_front"] == ("나연 정면", "Nayeon Front") and names["nayeon_stand"] == ("나연 스탠딩", "Nayeon Standing")
    assert names["jia_front"] == ("지아 정면", "Jia Front") and names["jia_stand"] == ("지아 스탠딩", "Jia Standing")
    assert names["sofia_front"] == ("소피아 정면", "Sofia Front") and names["sofia_stand"] == ("소피아 스탠딩", "Sofia Standing")
    # special zone (locked, hidden): original names, alias keeps the former stage name
    assert names["harin_front"] == ("지수 정면", "Jisoo Front") and names["harin_stand"] == ("지수 스탠딩", "Jisoo Standing")
    assert names["rua_front"] == ("카리나 정면", "Karina Front") and names["rua_stand"] == ("카리나 스탠딩", "Karina Standing")
    assert names["mari_front"] == ("모니카 벨루치 정면", "Monica Bellucci Front") and names["mari_stand"] == ("모니카 벨루치 스탠딩", "Monica Bellucci Standing")
    assert names["thea_front"] == ("엘리자베스 테일러 정면", "Elizabeth Taylor Front") and names["thea_stand"] == ("엘리자베스 테일러 스탠딩", "Elizabeth Taylor Standing")
    assert names["adele_front"] == ("오드리 헵번 정면", "Audrey Hepburn Front") and names["adele_stand"] == ("오드리 헵번 스탠딩", "Audrey Hepburn Standing")
    assert names["sera_front"] == ("세라 정면", "Sera Front") and names["sera_stand"] == ("세라 스탠딩", "Sera Standing")
    assert names["ria_front"] == ("리아 정면", "Ria Front") and names["ria_stand"] == ("리아 스탠딩", "Ria Standing")
    # general zone face-adjusted counterparts keep the stage names under new *_adj ids
    assert names["harin_adj_front"] == ("하린 정면", "Harin Front") and names["harin_adj_stand"] == ("하린 스탠딩", "Harin Standing")
    assert names["rua_adj_front"] == ("루아 정면", "Rua Front") and names["rua_adj_stand"] == ("루아 스탠딩", "Rua Standing")
    assert names["mari_adj_front"] == ("마리 정면", "Mari Front") and names["mari_adj_stand"] == ("마리 스탠딩", "Mari Standing")
    assert names["thea_adj_front"] == ("테아 정면", "Thea Front") and names["thea_adj_stand"] == ("테아 스탠딩", "Thea Standing")
    assert names["adele_adj_front"] == ("아델 정면", "Adele Front") and names["adele_adj_stand"] == ("아델 스탠딩", "Adele Standing")
    assert names["sera_adj_front"] == ("세라 정면", "Sera Front") and names["sera_adj_stand"] == ("세라 스탠딩", "Sera Standing")
    assert names["ria_adj_front"] == ("리아 정면", "Ria Front") and names["ria_adj_stand"] == ("리아 스탠딩", "Ria Standing")
    assert names["cg12_front"][0] == "하연 정면" and names["cg13_front"][0] == "단아 정면" and names["cg14_front"][0] == "유림 정면"
    # fifty-six loop-video cards (the eighteen below plus Chaewon/Soyul/Nayeon/Jia/Sofia/Harin/Rua/Mari/Thea/Adele/Sera/Ria and their face-adjusted *_adj counterparts x frontal/standing) (3D Seoa + five cg announcers + their five frontal variants + the Doyun loop + 4 OTS/standing loops + 2 full-body weather-anchor loops); seoa / cg4 stay still photos
    loops = [x["id"] for x in items if x.get("loop")]
    assert loops == ["seoa_3d", "cg17", "cg17_front", "cg10", "cg10_front", "cg12", "cg12_front", "cg13", "cg13_front", "cg14", "cg14_front", "doyun", "cg10_ots", "seorin_ots", "cg10_stand", "seorin_stand", "cg10_full", "seorin_full", "chaewon_front", "chaewon_stand", "soyul_front", "soyul_stand", "nayeon_front", "nayeon_stand", "jia_front", "jia_stand", "sofia_front", "sofia_stand", "harin_front", "harin_stand", "rua_front", "rua_stand", "mari_front", "mari_stand", "thea_front", "thea_stand", "adele_front", "adele_stand", "sera_front", "sera_stand", "ria_front", "ria_stand", "harin_adj_front", "harin_adj_stand", "rua_adj_front", "rua_adj_stand", "mari_adj_front", "mari_adj_stand", "thea_adj_front", "thea_adj_stand", "adele_adj_front", "adele_adj_stand", "sera_adj_front", "sera_adj_stand", "ria_adj_front", "ria_adj_stand"]
    loop = next(x for x in items if x["id"] == "seoa_3d")
    assert loop["loop"].endswith(".mp4") and loop["image"].endswith(".webp") and loop["fps"] == 24
    lp = SITE / loop["loop"]
    assert lp.is_file() and 10_000 < lp.stat().st_size < 2_000_000       # web-optimised loop (silent, CRF 25 -> ~260KB)
    assert lp.read_bytes()[4:8] == b"ftyp"                              # a real MP4 container
    # the eleven base64 loops (the ten cg loops + the Doyun loop) ship as base64 text (.mp4.b64, decoded in the browser by blobOf);
    # each must decode to a real MP4 container of a sane size, at the loop's 24 fps
    for x in items:
        if x["id"] == "seoa_3d" or not x.get("loop"):
            continue
        assert x["loop"].endswith(".mp4.b64") and x["fps"] == 24, x["id"]
        raw = base64.b64decode((SITE / x["loop"]).read_text(encoding="ascii"))
        assert 100_000 < len(raw) < 2_000_000, (x["id"], len(raw))
        assert raw[4:8] == b"ftyp", x["id"]                             # a real MP4 container once decoded
    voices = {p["id"] for p in service.VOICE_PRESETS}
    referenced = set()
    for x in items:
        assert x["origin"] == "ai-generated"
        assert x["voice"] in voices
        assert isinstance(x["fps"], int) and 1 <= x["fps"] <= 60
        for lang in ("ko", "en"):
            assert x["name"][lang] and x["role"][lang]
        for key in ("image", "thumb", "loop"):
            ref = x.get(key)
            if not ref:
                continue
            assert ref.startswith("assets/announcers/") or ref.startswith("/_blob/"), ref
            f = (SITE / ref) if ref.startswith("assets/") else _blob_file(ref)
            assert f is not None and f.is_file(), ref
            if key != "loop":
                assert f.stat().st_size < 300_000, (ref, f.stat().st_size)
            if ref.startswith("assets/"):
                referenced.add(f.name)
    # the cg cards reuse the site's existing /_blob images as their still (no duplicate copies);
    # the original cards also keep their /_blob thumb, while each frontal card shows its own
    # frontal thumb (a .webp.b64 frame from its frontal loop), never the original card photo
    cg = [x for x in items if x["id"].startswith("cg") and not x["id"].endswith(("_ots", "_stand", "_full"))]
    assert len(cg) == 11 and all(x["image"].startswith("/_blob/") and x["model"] == x["id"].removesuffix("_front") for x in cg)
    assert all(_blob_file(x["image"]) for x in cg)
    by_id = {x["id"]: x for x in items}
    for x in cg:
        if x["id"].endswith("_front"):
            assert x["thumb"].startswith("assets/announcers/") and x["thumb"].endswith("_front_thumb.webp.b64"), x["id"]
            assert x["thumb"] != by_id[x["model"]]["thumb"], x["id"]
            raw = base64.b64decode((SITE / x["thumb"]).read_text(encoding="ascii"))
            assert raw[:4] == b"RIFF" and raw[8:12] == b"WEBP", x["id"]   # a real WebP once decoded
        else:
            assert _blob_file(x["thumb"]), x["id"]
    # the two separately generated look-alikes (mc_hayeon / mc_dain) were dropped in favour of cg12 / cg17
    # gesture clips are referenced in the manifest ahead of the asset files landing (separate production step):
    # the file set must match image/thumb/loop references plus whichever gesture files are present, and the
    # gesture set must be either fully absent or fully present - a partial set is a broken integration
    gesture_refs = {Path(ref).name for x in items for ref in (x.get("gestures") or {}).values()}
    files = {p.name for p in (SITE / "assets" / "announcers").iterdir() if p.is_file() and p.suffix != ".json"}
    present_gestures = files & gesture_refs
    assert present_gestures in (set(), gesture_refs), ("partial gesture asset set", sorted(gesture_refs - files))
    assert files == referenced | present_gestures, (files, referenced, present_gestures)
    assert "hayeon_studio_closed_16x9.webp" not in files and "dain_studio_closed_16x9.webp" not in files


# --- site/ko|en/studio-video.html: announcer library, TTS panel, rights emphasis, notes clearance ---------------------------

@pytest.mark.parametrize("path,lang", [(KO, "ko"), (EN, "en")], ids=["ko", "en"])
def test_pages_wire_announcer_library_tts_and_the_two_ux_fixes(path, lang):
    s = path.read_text(encoding="utf-8")
    section = s[s.index('<section id="lipsync"'):s.index("</section>", s.index('<section id="lipsync"'))]
    css = s[s.index('<style id="mtl-css">'):s.index("</style>", s.index('<style id="mtl-css">'))]
    script = s[s.index('<script id="mtl-js">'):s.index("</script>", s.index('<script id="mtl-js">'))]
    # announcer library + voice tabs exist next to the untouched upload / library picker
    for marker in ('id="mtl-ann"', 'id="mtl-annnote"', 'id="mtl-chips"', 'id="mtl-lib"', 'id="mtl-tab-up"', 'id="mtl-file"',
                   'id="mtl-atab-tts"', 'id="mtl-atab-file"', 'id="mtl-ttspane"', 'id="mtl-filepane"', 'id="mtl-vfilt"',
                   'id="mtl-vlist"', 'id="mtl-vcur"', 'id="mtl-script"', 'id="mtl-tts-mk"', 'id="mtl-tts-audio"', 'id="mtl-tts-info"',
                   'id="mtl-apick"', 'id="mtl-audio"', 'id="mtl-aname"'):
        assert marker in section, marker
    # a card click opens the large view and its select button picks; the loop badge name is in the page and the manifest holds the data
    assert "announcers.json" in script and "voices.json" in script
    assert "'루프 영상','Loop video'" in script and "mtl-badge" in script and "mtl-annc" in script
    # a card whose manifest entry has a loop is a loop card: the loop is fetched instead of the still and selected at once
    assert "var useLoop=!!it.loop;" in script and "useLoop?blobOf(it.loop,'video/mp4'):blobOf(it.image,'image/webp')" in script
    # a .b64 card thumb (frontal cards) is decoded via blobOf; plain thumbs load directly
    assert "var tp=it.thumb||it.image;" in script and "blobOf(tp,'image/webp')" in script
    assert "if(preset&&!isLocked(preset)){ $('mtl-rights').checked=true; rightsAuto=true; }" in script  # general-zone AI preset auto-satisfies; special zone never does
    assert "if(!lib && rightsAuto){ $('mtl-rights').checked=false; rightsAuto=false; }" in script   # own uploads still need the tick
    assert "if(!$('mtl-rights').checked){ syncNeed(); return mmsg(" in script
    assert "if(!$('mtl-rights').checked) return mmsg(" in script
    # UX fix 1: the unchecked rights box is emphasised with the site's existing rt-need shake + rtGlow pulse, warning colour
    assert 'class="chk mtl-rt" data-need=' in section
    assert '<input type="checkbox" id="mtl-rights">' in section       # unchecked by default
    assert "#lipsync label.mtl-rt.mtl-need{" in css and "rtShake" in css and "rtGlow" in css and "#c2410c" in css
    assert "classList.toggle('mtl-need'" in script
    # UX fix 2: room for the fixed zoom bar / fox bubble below the notes
    assert 'style="padding-block:8px 180px"' in section
    assert "#lipsync{padding-bottom:180px!important;scroll-margin-bottom:240px}" in css and "#lipsync .mtl-notes{scroll-margin-bottom:240px}" in css
    # TTS wiring: script + voice + rate + pitch go to /__musetalk/tts, one button also runs TTS before the job
    for marker in ("'/__musetalk/tts'", "fd.append('script'", "fd.append('voice'", "fd.append('rate'", "fd.append('pitch'",
                   "'X-Ais-Demo':'1'", "pip install edge-tts", "ko-f", "ko-m", "mtl-vc", "ttsFail", "needTTS", "makeTTS()"):
        assert marker in script, marker
    assert "음성 먼저 듣기" in section if lang == "ko" else "Listen first" in section
    assert "needTTS" in script and "makeTTS()" in script
    # the voice list is data-driven (25 presets in voices.json), not hard-coded in the HTML
    assert "ko-KR-SunHiNeural" not in section


# --- run_demo.py: /__musetalk/tts relay with the same guards -------------------------------------------------------------------

def test_run_demo_relays_tts_with_the_same_guards(service, tmp_path):
    ns = _load_run_demo(tmp_path)
    calls = []
    worker = _tts_worker(service, tmp_path, _fake_tts(calls), token="relay-token")
    worker_srv = service.make_server(worker, "127.0.0.1", 0)
    threading.Thread(target=worker_srv.serve_forever, daemon=True).start()
    ns["MUSETALK_URL"] = "http://127.0.0.1:%d" % worker_srv.server_address[1]
    ns["MUSETALK_TOKEN"] = "relay-token"
    site_server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(ns["H"], directory=str(SITE)))
    threading.Thread(target=site_server.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d" % site_server.server_address[1]
    try:
        body, ctype = _multipart({"script": "안녕하세요", "voice": "ko-KR-SunHiNeural", "rate": "+8%", "pitch": "+3Hz"}, None)
        # without the page's X-Ais-Demo header the relay refuses (403), GET is not a route (404)
        assert _request(base + "/__musetalk/tts", "POST", body, {"Content-Type": ctype})[0] == 403
        assert _request(base + "/__musetalk/tts")[0] == 404
        status, hdrs, raw = _request(base + "/__musetalk/tts", "POST", body, {"Content-Type": ctype, "X-Ais-Demo": "1"})
        assert status == 200 and hdrs.get("Content-Type") == "audio/mpeg" and raw == FAKE_MP3
        assert "relay-token" not in json.dumps(dict(hdrs))
        assert calls and calls[0]["script"] == "안녕하세요" and calls[0]["rate"] == "+8%" and calls[0]["pitch"] == "+3Hz"
        # the relay's own 64KB cap for /tts
        big, bctype = _multipart({"script": "x" * 70000, "voice": "ko-KR-SunHiNeural"}, None)
        assert _request(base + "/__musetalk/tts", "POST", big, {"Content-Type": bctype, "X-Ais-Demo": "1"})[0] == 413
        # a validation error from the worker is passed through with its status and detail
        bad, badct = _multipart({"script": "hi", "voice": "ko-KR-JiMinNeural"}, None)
        status, hdrs, raw = _request(base + "/__musetalk/tts", "POST", bad, {"Content-Type": badct, "X-Ais-Demo": "1"})
        assert status == 422 and "real edge-tts voice" in json.loads(raw)["detail"]
        # the relay still serves the page and never exposes the local token
        page = _request(base + "/ko/studio-video.html")[2].decode("utf-8")
        assert 'id="mtl-vlist"' in page and "relay-token" not in page
    finally:
        site_server.shutdown()
        site_server.server_close()
        worker_srv.shutdown()
        worker_srv.server_close()


def test_run_demo_tts_reports_worker_offline_as_503(service, tmp_path):
    ns = _load_run_demo(tmp_path)
    ns["MUSETALK_URL"] = "http://127.0.0.1:9"          # nothing listens there
    ns["MUSETALK_TOKEN"] = "relay-token"
    site_server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(ns["H"], directory=str(SITE)))
    threading.Thread(target=site_server.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d" % site_server.server_address[1]
    try:
        body, ctype = _multipart({"script": "hi", "voice": "en-US-GuyNeural"}, None)
        status, hdrs, raw = _request(base + "/__musetalk/tts", "POST", body, {"Content-Type": ctype, "X-Ais-Demo": "1"})
        assert status == 503 and "offline" in json.loads(raw)["detail"]
    finally:
        site_server.shutdown()
        site_server.server_close()


# --- instant voice sample preview (site/assets/announcers/samples/<id>.mp3 + ▶ 미리듣기 on each voice card) --------------------

SAMPLES_DIR = SITE / "assets" / "announcers" / "samples"


def _mp3_info(path):
    """Walk the MPEG Layer III frames of a plain (no ID3) MP3 and return (duration_s, sample_rate_hz, frame_count)."""
    data = path.read_bytes()
    assert data[:3] != b"ID3", "plain MP3 frames expected (no ID3 tag)"
    n = len(data)
    br_m1 = [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320]   # MPEG1 Layer III kbps
    br_m2 = [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160]       # MPEG2 / 2.5 Layer III kbps
    sr_tab = {3: [44100, 48000, 32000], 2: [22050, 24000, 16000], 0: [11025, 12000, 8000]}
    i, total, rate, frames = 0, 0, None, 0
    while i + 4 <= n:
        b0, b1, b2 = data[i], data[i + 1], data[i + 2]
        assert b0 == 0xFF and (b1 & 0xE0) == 0xE0, "bad MP3 frame sync at byte %d" % i
        ver, layer = (b1 >> 3) & 3, (b1 >> 1) & 3
        assert layer == 1 and ver in (0, 2, 3), "MPEG Layer III expected"
        bi, si, pad = (b2 >> 4) & 0xF, (b2 >> 2) & 3, (b2 >> 1) & 1
        assert bi not in (0, 15) and si != 3, "bad bitrate/sample-rate index"
        rate = sr_tab[ver][si]
        if ver == 3:
            flen = 144 * br_m1[bi] * 1000 // rate + pad
            samples = 1152
        else:
            flen = 72 * br_m2[bi] * 1000 // rate + pad
            samples = 576
        assert flen >= 24 and i + flen <= n, (i, flen, n)
        total += samples
        frames += 1
        i += flen
    assert i == n, "trailing bytes after the last MP3 frame: %d" % (n - i)
    assert frames >= 100, frames
    return total / float(rate), rate, frames


def test_voice_samples_cover_all_twentyfive_presets_with_real_light_mp3s(service):
    import base64, hashlib, tempfile
    presets = json.loads(VOICES_JSON.read_text(encoding="utf-8"))["presets"]
    assert len(presets) == 25
    assert SAMPLES_DIR.is_dir(), "site/assets/announcers/samples is missing"
    hashes, durations, total = {}, [], 0
    for p in presets:
        sample = SITE / p["sample"].lstrip("/")
        assert sample.is_file(), p["sample"]
        # Korean female samples are Supertonic syntheses shipped as .mp3.b64 text; the rest are plain MP3s
        data = base64.b64decode(sample.read_text()) if sample.name.endswith(".b64") else sample.read_bytes()
        assert 1024 < len(data) < 65_536, (sample.name, len(data))
        with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as fh:
            fh.write(data)
            tmp = Path(fh.name)
        try:
            dur, rate, frames = _mp3_info(tmp)
        finally:
            tmp.unlink(missing_ok=True)
        assert rate in (24000, 44100) and frames > 100, (sample.name, rate, frames)
        assert 2.5 <= dur <= 5.5, (sample.name, round(dur, 2))
        durations.append(dur)
        total += len(data)
        h = hashlib.sha256(data).hexdigest()
        assert h not in hashes, "duplicated sample audio: %s == %s" % (sample.name, hashes.get(h))
        hashes[h] = sample.name
    assert len(hashes) == 25 and total < 1_000_000, total
    # the fourteen Korean female previews are fourteen different voices, not one file repeated
    ko_f = [p["id"] for p in presets if p["lang"] == "ko" and p["gender"] == "f"]
    assert len({hashes_inv for hashes_inv in hashes.values() if hashes_inv.split(".")[0] in ko_f}) == 14


def test_voices_json_maps_every_preset_to_its_static_sample_file(service):
    doc = json.loads(VOICES_JSON.read_text(encoding="utf-8"))
    presets = doc["presets"]
    assert len(presets) == 25
    for p in presets:
        suffix = ".mp3.b64" if p["engine"] == "supertonic" else ".mp3"
        want = "/assets/announcers/samples/%s%s" % (p["id"], suffix)
        assert p.get("sample") == want, (p["id"], p.get("sample"))
        f = SITE / want.lstrip("/")
        assert f.is_file() and f.stat().st_size > 1024, want
    assert len({p["sample"] for p in presets}) == 25
    assert "Supertonic" in doc["note"]
    assert all(p["voice"] in REAL_EDGE_TTS_VOICES for p in presets)


@pytest.mark.parametrize("path,lang,max_height", [(KO, "ko", 332), (EN, "en", 332)], ids=["ko", "en"])
def test_pages_wire_instant_voice_sample_preview_without_the_worker(path, lang, max_height):
    s = path.read_text(encoding="utf-8")
    section = s[s.index('<section id="lipsync"'):s.index("</section>", s.index('<section id="lipsync"'))]
    css = s[s.index('<style id="mtl-css">'):s.index("</style>", s.index('<style id="mtl-css">'))]
    script = s[s.index('<script id="mtl-js">'):s.index("</script>", s.index('<script id="mtl-js">'))]
    # one shared hidden <audio> for the samples sits in the voice panel next to the untouched TTS audio element
    assert '<audio id="mtl-pv-audio" preload="none" hidden></audio>' in section
    assert '<audio id="mtl-tts-audio" controls hidden></audio>' in section
    # each voice card stays a radio (.mtl-vc[data-vid][aria-checked]) and carries its own ▶ 미리듣기 (■ 정지) button
    assert "b.className='mtl-vc'; b.setAttribute('role','radio'); b.setAttribute('tabindex','0'); b.setAttribute('data-vid',v.id)" in script
    assert "pb.className='mtl-vplay'; pb.setAttribute('data-pvid',v.id)" in script
    assert "pb.onclick=function(ev){ ev.stopPropagation(); ev.preventDefault(); togglePreview(v); };" in script
    assert "function pvText(on){ return on ? T('■ 정지','■ Stop') : T('▶ 미리듣기','▶ Preview'); }" in script
    # the preview plays the static sample file mapped in voices.json ("sample" -> /assets/announcers/samples/<id>.mp3),
    # straight from Cloudflare Pages: no fetch(), no /__musetalk/tts worker call, no edge-tts
    assert "var src=v.sample?assetUrl(v.sample):('/assets/announcers/samples/'+v.id+'.mp3');" in script
    preview_fn = script[script.index("function togglePreview(v){"):script.index("$('mtl-pv-audio').onended=")]
    assert "a.src=src;" in preview_fn and "a.play()" in preview_fn
    # Generic voices still play static samples without a worker; Dain alone generates its private clone locally.
    assert "if(v.clone_engine==='qwen3_tts')" in preview_fn
    assert "if(!LIVE)" in preview_fn and "ttsFetchBlob('/__musetalk/tts'" in preview_fn
    assert "a.src=src;" in preview_fn and "a.play()" in preview_fn
    # one audio element = only one sample at a time; switching stops the previous one; the end resets the label
    assert "if(pvId===v.id){ stopPreview(); return; }" in preview_fn and "stopPreview();" in preview_fn
    assert "function stopPreview(){ var a=$('mtl-pv-audio'); if(a){ try{a.pause()}catch(e){} } if(pvId!==null){ pvId=null; syncPreview(); } }" in script
    assert "$('mtl-pv-audio').onended=function(){ if(pvId!==null){ pvId=null; syncPreview(); } };" in script
    assert "$('mtl-pv-audio').onerror=function(){ if(pvId!==null) previewFail(); };" in script
    assert "syncPreview();" in script and "document.querySelectorAll('#mtl-vlist .mtl-vplay')" in script
    # TTS pause/listen interplay and the existing script-to-voice path stay intact
    assert "$('mtl-tts-audio').addEventListener('play', function(){ if(pvId!==null) stopPreview(); });" in script
    assert "function makeTTS(forPreview){" in script and "'/__musetalk/tts'" in script and "needTTS" in script
    # server TTS first (public page, PC off), browser voice as listen-only fallback
    assert "srv.base+'/v1/tts'" in script and "speechSynthesis" in script and "makeTTS(true)" in script
    # CSS: compact card (radio check + name/tone + right-hand preview pill + faint engine meta),
    # selected state is a check badge + tinted background + ring, not just a border
    assert "#lipsync .mtl-vplay{grid-area:play;align-self:center;" in css
    assert '#lipsync .mtl-vplay[aria-pressed="true"]{background:var(--violet);border-color:var(--violet);color:var(--violet-ink)}' in css
    assert "#lipsync .mtl-vlist{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;max-height:%dpx;" % max_height in css
    assert "max-height:236px" not in css
    assert 'grid-template-areas:"check name play" "check desc play" ". meta meta"' in css
    assert "#lipsync .mtl-vc[aria-checked=\"true\"]{border-color:var(--violet);" in css
    assert '#lipsync .mtl-vc[aria-checked="true"]::before{content:"\\2713";background:var(--violet)' in css
    assert "vn.className='mtl-vname'" in script and "vt.className='mtl-vtone'" in script
    assert "@media(max-width:620px){#lipsync .mtl-vlist{grid-template-columns:1fr;" in css


def test_tts_preset_korean_female_uses_distinct_supertonic_style(service, tmp_path, monkeypatch):
    """preset=dana synthesizes with Supertonic style F5 (a different person), not SunHiNeural."""
    # the hosted/fallback path: these presets speak through Supertonic/edge only when no local clone is wired in
    monkeypatch.setattr(service, "PRESET_BY_ID", {k: {a: b for a, b in v.items() if a != "clone_engine"} for k, v in service.PRESET_BY_ID.items()})
    seen = {}

    def fake_supertonic(script, spec, rate, out_wav):
        seen.update(script=script, style=spec["style"], rate=rate)
        Path(out_wav).write_bytes(b"RIFF" + b"\x00" * 4096)

    def fake_convert(src, dst, factor):
        seen["convert"] = (Path(src).name, factor)
        Path(dst).write_bytes(FAKE_MP3)

    monkeypatch.setattr(service, "supertonic_available", lambda: True)
    worker = _tts_worker(service, tmp_path, None)
    monkeypatch.setattr(worker, "_run_supertonic", fake_supertonic)
    monkeypatch.setattr(worker, "_ffmpeg_convert", fake_convert)
    with _Server(service, worker) as srv:
        status, _hdrs, data = _post_tts(srv.base, {"script": "안녕하세요", "preset": "dana"})
    assert status == 200 and data == FAKE_MP3
    assert seen["style"] == "F5" and seen["rate"] == "-6%" and seen["convert"] == ("voice.wav", None)


def test_tts_preset_without_supertonic_keeps_plain_voice_without_timbre_shift(service, tmp_path, monkeypatch):
    """Before `pip install supertonic`, dana/yujin use the plain SunHiNeural voice - the formant shift is OFF."""
    # the hosted/fallback path: these presets speak through Supertonic/edge only when no local clone is wired in
    monkeypatch.setattr(service, "PRESET_BY_ID", {k: {a: b for a, b in v.items() if a != "clone_engine"} for k, v in service.PRESET_BY_ID.items()})
    calls, converts = [], []
    monkeypatch.setattr(service, "supertonic_available", lambda: False)
    worker = _tts_worker(service, tmp_path, _fake_tts(calls))

    def fake_convert(src, dst, factor):
        converts.append(factor)
        Path(dst).write_bytes(FAKE_MP3)

    monkeypatch.setattr(worker, "_ffmpeg_convert", fake_convert)
    with _Server(service, worker) as srv:
        status, _h, dana = _post_tts(srv.base, {"script": "안녕", "preset": "dana"})
        assert status == 200 and dana == FAKE_MP3
        status, _h, yujin = _post_tts(srv.base, {"script": "안녕", "preset": "yujin"})
        assert status == 200 and yujin == FAKE_MP3
        assert _post_tts(srv.base, {"script": "안녕", "preset": "nobody"})[0] == 422
    # the timbre (formant) shift is off by default: no ffmpeg asetrate/rubberband pass, bytes come back as spoken
    assert service.TIMBRE_SHIFT is False
    assert converts == []
    assert [c["voice"] for c in calls] == ["ko-KR-SunHiNeural", "ko-KR-SunHiNeural"]
    assert [c["rate"] for c in calls] == ["-6%", "+18%"] and [c["pitch"] for c in calls] == ["-2Hz", "+2Hz"]
    # the manifest's `timbre` metadata is kept (voices.json sync) even though it is no longer applied
    by_id = {p["id"]: p for p in service.VOICE_PRESETS}
    assert (by_id["dana"]["timbre"], by_id["yujin"]["timbre"]) == (0.89, 1.17)
    # the timbre filters still exist for the contract, and none of them is built into the edge-tts path
    assert "asetrate" in service.timbre_filter_fallback(1.09) and "rubberband" in service.timbre_filter(1.09)


# --- script-matched gestures (plan_gestures + gesture_* job parts + assembled base video) --------------------------------
# The five frontal cards carry greet/point/explain/question/closing clips in announcers.json ("gestures"); the page
# sends the script plus those clips with the job and the worker assembles a base video per sentence instead of
# looping. The asset files land in a separate step, so the manifest tests validate the references now and the
# files themselves only once present (all-or-none, never partial).

GESTURE_SCRIPT = ("안녕하세요, 오늘의 소식입니다. 첫째, 수출이 12% 늘었습니다. 왜 이런 일이 생겼을까요? "
                  "전문가들은 반도체 수요를 핵심 원인으로 꼽습니다. 시장은 조용히 반응했습니다. 감사합니다.")
ALL_GESTURES = {"greet", "point", "explain", "question", "closing"}


def test_plan_gestures_three_stage_structure(service):
    """Fixed three stages: opening greet (<=4 s) -> one neutral body -> closing greet (<=4 s); no point/explain/question."""
    for script, dur in [(GESTURE_SCRIPT, 24.0), (GESTURE_SCRIPT, 30.0),
                        ("Hello everyone. Sales rose 12 percent today. Why did that happen? "
                         "Experts point to demand. Thank you for watching.", 20.0)]:
        plan = service.plan_gestures(script, dur, ALL_GESTURES)
        assert [g for g, _ in plan] == ["greet", "neutral", "closing"], plan
        assert 0 < plan[0][1] <= service.GREETING_MAX_S + 0.001 and plan[0][1] >= service.MIN_SEGMENT_S
        assert 0 < plan[-1][1] <= service.GREETING_MAX_S + 0.001 and plan[-1][1] >= service.MIN_SEGMENT_S
        assert plan[1][1] >= service.MIN_SEGMENT_S
        assert abs(sum(secs for _, secs in plan) - dur) < 0.001
    # whatever the length: never point/explain/question, neighbours differ, the sum is the audio length
    for script in (GESTURE_SCRIPT, "Hello everyone. Sales rose 12 percent today. Thank you for watching."):
        for dur in (7.0, 12.0, 18.5, 24.0, 45.0):
            plan = service.plan_gestures(script, dur, ALL_GESTURES)
            assert not ({"point", "explain", "question"} & {g for g, _ in plan}), plan
            assert [g for g, _ in plan] in (["neutral"], ["greet", "neutral"], ["neutral", "closing"],
                                            ["greet", "neutral", "closing"]), plan
            assert all(a != b for (a, _), (b, _) in zip(plan, plan[1:])), plan
            assert abs(sum(secs for _, secs in plan) - dur) < 0.001
            if plan[0][0] == "greet":
                assert plan[0][1] <= service.GREETING_MAX_S + 0.001
            if plan[-1][0] == "closing":
                assert plan[-1][1] <= service.GREETING_MAX_S + 0.001
    # the greeting share follows the first/last sentence length up to the 4 s cap: a short opener gets its share,
    # a long closer is capped at 4 s (never a full-clip hand-wave on one sentence)
    long_script = ("안녕하세요. 첫째, 수출이 12% 늘었습니다. 전문가들은 반도체 수요를 핵심 원인으로 꼽습니다. "
                   "시장은 조용히 반응했습니다. 오늘 정말로 여러분께 꼭 전해 드리고 싶은 이야기가 아주 많이 "
                   "남았으며 끝까지 들어 주셔서 진심으로 감사합니다.")
    plan = service.plan_gestures(long_script, 30.0, ALL_GESTURES)
    assert [g for g, _ in plan] == ["greet", "neutral", "closing"]
    weights = service._sentence_weights(service.split_sentences(long_script))
    assert plan[0][1] == pytest.approx(round(30.0 * weights[0] / sum(weights), 3))   # its own share, under the cap
    assert plan[0][1] < service.GREETING_MAX_S
    assert plan[-1][1] == pytest.approx(service.GREETING_MAX_S)                       # capped
    assert abs(sum(secs for _, secs in plan) - 30.0) < 0.001


def test_plan_gestures_short_scripts_and_missing_clips_stay_neutral(service):
    # short (<= 6 s) scripts or a one-sentence script: greet + closing would be too much -> neutral alone
    assert service.plan_gestures("", 10.0, ALL_GESTURES) == [("neutral", 10.0)]
    assert service.plan_gestures(GESTURE_SCRIPT, 0, ALL_GESTURES) == []
    assert service.plan_gestures("안녕하세요, 오늘의 소식입니다.", 20.0, ALL_GESTURES) == [("neutral", 20.0)]
    assert service.plan_gestures(GESTURE_SCRIPT, 6.0, ALL_GESTURES) == [("neutral", 6.0)]
    assert service.plan_gestures(GESTURE_SCRIPT, 4.0, ALL_GESTURES) == [("neutral", 4.0)]
    # two sentences at 7 s would leave no body for neutral -> neutral alone as well
    assert service.plan_gestures("안녕하세요 여러분. 감사합니다.", 7.0, ALL_GESTURES) == [("neutral", 7.0)]
    # missing clips are simply left to neutral: no point/explain/question fallback is ever used
    assert service.plan_gestures(GESTURE_SCRIPT, 30.0, set()) == [("neutral", 30.0)]
    assert service.plan_gestures(GESTURE_SCRIPT, 30.0, {"point", "explain", "question"}) == [("neutral", 30.0)]
    plan = service.plan_gestures(GESTURE_SCRIPT, 24.0, {"greet"})
    assert [g for g, _ in plan] == ["greet", "neutral"] and abs(sum(s for _, s in plan) - 24.0) < 0.001
    plan = service.plan_gestures(GESTURE_SCRIPT, 24.0, {"closing"})
    assert [g for g, _ in plan] == ["neutral", "closing"] and abs(sum(s for _, s in plan) - 24.0) < 0.001
    # a share shorter than MIN_SEGMENT_S is not worth its own stage (a tiny opener is left to neutral)
    tiny_opener = "네. " + "시장은 조용히 반응했습니다. " * 6 + "참. 감사합니다."
    plan = service.plan_gestures(tiny_opener, 20.0, ALL_GESTURES)
    assert [g for g, _ in plan] == ["neutral", "closing"], plan
    weights = service._sentence_weights(service.split_sentences(tiny_opener))
    assert plan[1][1] == pytest.approx(round(20.0 * weights[-1] / sum(weights), 3))
    assert abs(sum(secs for _, secs in plan) - 20.0) < 0.001
    assert all(a != b for (a, _), (b, _) in zip(plan, plan[1:])), plan
    for script, dur in [(GESTURE_SCRIPT, 12.0), ("안녕하세요. " + "시장은 조용했습니다. " * 8 + "감사합니다.", 40.0)]:
        plan = service.plan_gestures(script, dur, ALL_GESTURES)
        assert all(a != b for (a, _), (b, _) in zip(plan, plan[1:])), plan
        assert abs(sum(secs for _, secs in plan) - dur) < 0.001


def test_gesture_filter_graph_uses_xfade_without_changing_total_length(service):
    """Adjacent stages dissolve (xfade 0.4 s at the planned boundary) and the graph has no hard concat cut."""
    plan = [("greet", 4.0), ("neutral", 18.46), ("closing", 1.54)]
    frames = [96, 443, 37]
    graph = service._gesture_filter_graph(plan, frames)
    assert "concat" not in graph
    assert graph.count("xfade=transition=fade:duration=0.40") == len(plan) - 1
    # offsets are the planned boundaries (cumulative base time); the 0.4 s dissolve starts there
    assert "xfade=transition=fade:duration=0.40:offset=4.0000[x1]" in graph
    assert "xfade=transition=fade:duration=0.40:offset=22.4583[v]" in graph
    # every stage except the last is lengthened by the dissolve overlap (round(0.4 * 24) = 10 frames)
    assert "trim=end_frame=106," in graph and "trim=end_frame=453," in graph
    assert "trim=end_frame=37," in graph and "trim=end_frame=47," not in graph
    # a single segment has nothing to dissolve: no xfade at all (the caller uses the plain loop)
    single = service._gesture_filter_graph([("neutral", 10.0)], [240])
    assert "xfade" not in single and "trim=end_frame=240," in single


def _gesture_files(names=("greet", "point", "explain", "question", "closing")):
    return [("gesture_" + n, n + ".mp4", "video/mp4", FAKE_MP4) for n in names]


def test_submit_keeps_script_and_gestures_for_loop_jobs(service, tmp_path):
    calls = []
    worker = _worker(service, tmp_path, runner=_fake_runner(calls))
    with _Server(service, worker) as srv:
        status, job = _post_job(srv.base,
                                [("image", "loop.mp4", "video/mp4", FAKE_MP4),
                                 ("audio", "voice.wav", "audio/wav", b"voice")] + _gesture_files(),
                                fields={"script": GESTURE_SCRIPT})
        assert status == 200 and job["kind"] == "video"
        assert job["gestures"] == ["closing", "explain", "greet", "point", "question"]
        assert _wait(srv.base, job["id"])["status"] == "succeeded"
        # without a script, or with a still photo, the gesture parts are dropped and the job is the plain one
        status, job2 = _post_job(srv.base,
                                 [("image", "loop.mp4", "video/mp4", FAKE_MP4),
                                  ("audio", "voice.wav", "audio/wav", b"voice")] + _gesture_files())
        assert status == 200 and job2["gestures"] == []
        assert _wait(srv.base, job2["id"])["status"] == "succeeded"
        status, job3 = _post_job(srv.base,
                                 [("image", "photo.png", "image/png", _image()),
                                  ("audio", "voice.wav", "audio/wav", b"voice")] + _gesture_files(),
                                 fields={"script": GESTURE_SCRIPT})
        assert status == 200 and job3["gestures"] == []
        assert _wait(srv.base, job3["id"])["status"] == "succeeded"
    spec = calls[0]["spec"]
    assert spec["script"] == GESTURE_SCRIPT
    assert spec["gestures"] == {n: "gesture_%s.mp4" % n for n in ALL_GESTURES}
    assert {"gesture_%s.mp4" % n for n in ALL_GESTURES} <= set(calls[0]["files"])
    assert calls[1]["spec"]["gestures"] == {} and calls[2]["spec"]["gestures"] == {}


def test_submit_validates_gesture_parts_and_script(service, tmp_path, monkeypatch):
    worker = _worker(service, tmp_path, runner=_fake_runner([]))
    base_files = [("image", "loop.mp4", "video/mp4", FAKE_MP4), ("audio", "voice.wav", "audio/wav", b"voice")]
    with _Server(service, worker) as srv:
        # unknown gesture name / a photo instead of a clip / an over-long script are 422
        status, err = _post_job(srv.base, base_files + [("gesture_wave", "w.mp4", "video/mp4", FAKE_MP4)],
                                fields={"script": GESTURE_SCRIPT})
        assert status == 422 and "unknown gesture" in err["detail"]
        status, err = _post_job(srv.base, base_files + [("gesture_greet", "g.png", "image/png", _image())],
                                fields={"script": GESTURE_SCRIPT})
        assert status == 422 and "must be a video" in err["detail"]
        status, err = _post_job(srv.base, base_files + _gesture_files(), fields={"script": "가" * 2001})
        assert status == 422 and "script is too long" in err["detail"]
        # per-clip and total size caps are 413 (shrunk here so the test stays light)
        monkeypatch.setattr(service, "MAX_GESTURE_BYTES", 1024)
        status, err = _post_job(srv.base, base_files + _gesture_files(("greet",)), fields={"script": GESTURE_SCRIPT})
        assert status == 413 and "gesture_greet: too large" in err["detail"]
        monkeypatch.setattr(service, "MAX_GESTURE_BYTES", 20 * 1024 * 1024)
        monkeypatch.setattr(service, "MAX_GESTURES_TOTAL_BYTES", 1024)
        status, err = _post_job(srv.base, base_files + _gesture_files(), fields={"script": GESTURE_SCRIPT})
        assert status == 413 and "too large in total" in err["detail"]


def test_health_reports_gesture_readiness(service, tmp_path):
    worker = _worker(service, tmp_path, runner=_fake_runner([]))
    with _Server(service, worker) as srv:
        status, health = _json_request(srv.base + "/health")
    assert status == 200 and health["gestures"] == ["greet", "point", "explain", "question", "closing"]
    assert health["gesture_ready"] is health["ffmpeg_ready"]


def _color_clip(ff, path, color, size="360x480", seconds=4):
    import subprocess
    r = subprocess.run([ff, "-y", "-v", "error", "-f", "lavfi",
                        "-i", "color=c=%s:size=%s:rate=24:duration=%d" % (color, size, seconds),
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)], capture_output=True, timeout=60)
    return r.returncode == 0


def test_gesture_assembly_orders_segments_and_matches_audio_length(service, tmp_path, monkeypatch):
    """Real ffmpeg: greet/neutral/closing assemble at 720x960/24fps for exactly the audio length, joined by 0.4 s xfade."""
    import shutil
    import subprocess
    import wave as wave_mod
    ff = shutil.which("ffmpeg")
    if ff is None or shutil.which("ffprobe") is None:
        pytest.skip("ffmpeg/ffprobe is not installed on this machine")
    work = tmp_path / "job"
    work.mkdir()
    colors = {"neutral": "gray", "greet": "red", "point": "lime", "explain": "blue",
              "question": "yellow", "closing": "magenta"}
    for name, color in colors.items():
        fn = "upload.mp4" if name == "neutral" else "gesture_%s.mp4" % name
        if not _color_clip(ff, work / fn, color):
            pytest.skip("this ffmpeg build cannot make the test clips")
    with wave_mod.open(str(work / "voice.wav"), "wb") as wav:      # 20 s of silence, 16 kHz mono like the worker makes
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        wav.writeframes(b"\x00\x00" * 16000 * 20)
    worker = service.MuseTalkWorker(tmp_path / "jobs", tmp_path / "MuseTalk", Path(ff).parent)
    spec = {"kind": "video", "media": "upload.mp4", "audio": "audio.wav", "fps": 24, "bitrate": "", "batch_size": 8,
            "script": GESTURE_SCRIPT, "gestures": {n: "gesture_%s.mp4" % n for n in ALL_GESTURES}}
    seen = []
    real_run = service.run_command

    def spy(cmd, **kw):
        seen.append([str(c) for c in cmd])
        return real_run(cmd, **kw)

    monkeypatch.setattr(service, "run_command", spy)
    base = worker._assemble_gesture_base(Path(ff), work, spec, work / "voice.wav", work / "prepare.log")
    assert base == work / "in_gesture.mp4" and base.stat().st_size > 0
    # the ffmpeg command actually built for the base uses xfade dissolves, never the old hard concat cut
    ff_cmds = [c for c in seen if "-filter_complex" in c]
    assert len(ff_cmds) == 1
    graph = ff_cmds[0][ff_cmds[0].index("-filter_complex") + 1]
    assert "concat=n=" not in graph and "xfade=transition=fade:duration=0.40:offset=" in graph
    assert graph.count("xfade=transition=fade:duration=0.40") == 2       # greet->neutral, neutral->closing
    probe = json.loads(subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-show_entries", "stream=width,height,r_frame_rate,nb_frames,pix_fmt", "-of", "json", str(base)],
        capture_output=True, text=True, timeout=60).stdout)
    stream = probe["streams"][0]
    assert (stream["width"], stream["height"], stream["pix_fmt"]) == (720, 960, "yuv420p")
    assert stream["r_frame_rate"] == "24/1" and int(stream["nb_frames"]) == 20 * 24
    assert abs(float(probe["format"]["duration"]) - 20.0) < 0.05
    plan_doc = json.loads((work / "gesture_plan.json").read_text(encoding="utf-8"))
    assert plan_doc["xfade"] == 0.4 and abs(plan_doc["duration"] - 20.0) < 0.01
    plan = plan_doc["plan"]
    assert [p["gesture"] for p in plan] == ["greet", "neutral", "closing"]
    assert abs(sum(p["seconds"] for p in plan) - 20.0) < 0.01
    want_rgb = {"red": (255, 0, 0), "gray": (128, 128, 128), "magenta": (255, 0, 255)}

    def pixel_at(t):
        raw = subprocess.run([ff, "-v", "error", "-ss", "%.3f" % t, "-i", str(base), "-frames:v", "1",
                              "-vf", "scale=1:1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                             capture_output=True, timeout=60).stdout
        return tuple(raw[:3])

    at = 0.0
    for seg in plan:
        mid = at + seg["seconds"] / 2
        at += seg["seconds"]
        got, want = pixel_at(mid), want_rgb[colors[seg["gesture"]]]
        assert all(abs(g - w) < 40 for g, w in zip(got, want)), (seg, mid, got, want)
    # mid-dissolve (0.2 s after each boundary) is a blend of the two neighbours, not a hard jump
    at = 0.0
    for a, b in zip(plan, plan[1:]):
        at += a["seconds"]
        got = pixel_at(at + 0.2)
        ca, cb = want_rgb[colors[a["gesture"]]], want_rgb[colors[b["gesture"]]]
        assert any(abs(g - c) > 25 for g, c in zip(got, ca)), (a, b, got, ca)
        assert any(abs(g - c) > 25 for g, c in zip(got, cb)), (a, b, got, cb)
    # fallback: no gestures, or a corrupt clip, assembles nothing and the caller keeps the plain loop
    assert worker._assemble_gesture_base(Path(ff), work, dict(spec, gestures={}), work / "voice.wav",
                                         work / "prepare.log") is None
    (work / "gesture_greet.mp4").write_bytes(b"not a video")
    assert worker._assemble_gesture_base(Path(ff), work, spec, work / "voice.wav", work / "prepare.log") is None


def test_run_muse_uses_assembled_gesture_base(service, tmp_path, monkeypatch):
    """End to end prepare step: a gesture job hands MuseTalk in_gesture.mp4; inference itself is unchanged."""
    import shutil
    import subprocess
    ff = shutil.which("ffmpeg")
    if ff is None:
        pytest.skip("ffmpeg is not installed on this machine")
    work = tmp_path / "jobs" / ("9" * 32)
    work.mkdir(parents=True)
    if not _color_clip(ff, work / "upload.mp4", "gray", seconds=8):
        pytest.skip("this ffmpeg build cannot make the test clips")
    for name in ALL_GESTURES:
        assert _color_clip(ff, work / ("gesture_%s.mp4" % name), "red")
    subprocess.run([ff, "-y", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=12",
                    str(work / "audio.wav")], check=True, capture_output=True, timeout=60)
    real_run = service.run_command

    def fake_run(cmd, cwd=None, env=None, log=None, on_progress=None, timeout=None):
        cmd = [str(c) for c in cmd]
        if "-m" in cmd and "scripts.inference" in cmd:
            out_dir = Path(cmd[cmd.index("--result_dir") + 1]) / "v15"
            out_dir.mkdir(parents=True, exist_ok=True)
            name = re.search(r'result_name:\s*"([^"]+)"',
                             Path(cmd[cmd.index("--inference_config") + 1]).read_text(encoding="utf-8")).group(1)
            (out_dir / name).write_bytes(FAKE_MP4)
            return 0
        return real_run(cmd, cwd=cwd, env=env, log=log, on_progress=on_progress, timeout=timeout)

    monkeypatch.setattr(service, "run_command", fake_run)
    worker = service.MuseTalkWorker(tmp_path / "jobs", tmp_path / "MuseTalk", Path(ff).parent)
    spec = {"kind": "video", "media": "upload.mp4", "audio": "audio.wav", "fps": 24, "bitrate": "", "batch_size": 8,
            "script": GESTURE_SCRIPT, "gestures": {n: "gesture_%s.mp4" % n for n in ALL_GESTURES}}
    out = worker._run_muse("9" * 32, work, spec, lambda stage, pct: None)
    assert out == work / "out.mp4"
    cfg = (work / "inference.yaml").read_text(encoding="utf-8")
    assert 'video_path: "%s"' % (work / "in_gesture.mp4").as_posix() in cfg
    assert (work / "gesture_plan.json").is_file()


def test_announcer_manifest_gesture_maps(service):
    """2026-12-28: the frontal cards no longer carry gesture clips. The five placeholder clips per card were byte-identical
    720x960 breathing loops that did not match the 1280x720 full-background frontal loop, so a scripted video started and
    ended on a different-looking clip than its middle. Without a gesture map the page and worker use the loop alone for the
    whole video. Wire real, distinct gesture clips back in (gestures + gesturesVerified) only when they match the loop."""
    items = _manifest()
    fronts = ["cg17_front", "cg10_front", "cg12_front", "cg13_front", "cg14_front"]
    by_id = {x["id"]: x for x in items}
    for card in fronts:
        assert by_id[card]["loop"].endswith("_front_loop_8s.mp4.b64"), card
        assert "gestures" not in by_id[card], card
        assert "gesturesVerified" not in by_id[card], card
    for x in items:
        assert "gestures" not in x, x["id"]
    # the unreferenced placeholder clips are gone from the asset folder (the manifest and the folder must agree)
    leftovers = sorted(f.name for f in (SITE / "assets" / "announcers").glob("*_4s.mp4.b64")
                       if any(g in f.name for g in ("_greet_", "_point_", "_explain_", "_question_", "_closing_")))
    assert leftovers == [], leftovers


@pytest.mark.parametrize("path", [KO, EN], ids=["ko", "en"])
def test_pages_wire_script_gestures_with_loop_fallback(path):
    s = path.read_text(encoding="utf-8")
    script = s[s.index('<script id="mtl-js">'):s.index("</script>", s.index('<script id="mtl-js">'))]
    # setSel keeps the preset's gesture map, but only while the loop video (not the still fallback) is selected
    assert "gestures:(preset&&kind==='video'&&preset.gestures)?preset.gestures:null" in script
    # gestures ride along only when the voice came from this script; uploaded audio keeps the plain loop job
    assert "function gestureParts(){" in script
    assert "if(!script||audioFrom!=='tts'||!sel||sel.kind!=='video'||!sel.gestures) return Promise.resolve(null);" in script
    assert "var names=['greet','point','explain','question','closing']" in script
    assert "blobOf(sel.gestures[n],'video/mp4')" in script
    assert ".catch(function(){return null});" in script          # gesture fetch failure -> loop-only fallback
    assert "fd.append('script',g.script);" in script
    assert "fd.append('gesture_'+part[0],part[1],sel.presetId+'_'+part[0]+'.mp4')" in script
    # honest badge: the "제스처 5 / Gesture 5" badge renders only when the manifest marks the card's clips verified
    assert "if(it.gestures && it.gesturesVerified){" in script
    assert "gb.textContent=T('제스처 5','Gesture 5')" in script
    assert "#lipsync .mtl-badge+.mtl-badge{top:30px}" in s


def test_mtl_script_is_identical_in_both_languages():
    def mtl(path):
        s = path.read_text(encoding="utf-8")
        return s[s.index('<script id="mtl-js">'):s.index("</script>", s.index('<script id="mtl-js">'))]
    assert mtl(KO) == mtl(EN)


# --- video studio polish (2026-12-27): top tabs, hidden tilted cards, opt-in fox guide, calm resting-hands frontal loops ----------

VISIBLE_ANNOUNCERS = ["seoa_3d", "cg17_front", "cg10_front", "cg12_front", "cg13_front", "cg14_front", "doyun", "cg10_ots", "seorin_ots", "cg10_stand", "seorin_stand", "cg10_full", "seorin_full", "chaewon_front", "chaewon_stand", "soyul_front", "soyul_stand", "nayeon_front", "nayeon_stand", "jia_front", "jia_stand", "sofia_front", "sofia_stand", "harin_adj_front", "harin_adj_stand", "rua_adj_front", "rua_adj_stand", "mari_adj_front", "mari_adj_stand", "thea_adj_front", "thea_adj_stand", "adele_adj_front", "adele_adj_stand", "sera_adj_front", "sera_adj_stand", "ria_adj_front", "ria_adj_stand"]
HIDDEN_ANNOUNCERS = ["seoa", "cg17", "cg10", "cg12", "cg13", "cg14", "cg4", "harin_front", "harin_stand", "rua_front", "rua_stand", "mari_front", "mari_stand", "thea_front", "thea_stand", "adele_front", "adele_stand", "sera_front", "sera_stand", "ria_front", "ria_stand"]
SPECIAL_ANNOUNCERS = ["harin_front", "harin_stand", "rua_front", "rua_stand", "mari_front", "mari_stand", "thea_front", "thea_stand", "adele_front", "adele_stand", "sera_front", "sera_stand", "ria_front", "ria_stand"]


def test_announcer_manifest_hides_tilted_nonfrontal_cards():
    """Only the five straight-on frontal loop cards, the Doyun loop card and Seoa 3D stay in the default selector; the tilted /
    clapping non-frontal loop cards, the tilted still (cg4) and the redundant static seoa photo card (seoa_3d is the real
    animated 3D Seoa) stay in the manifest with all their asset files and hidden: true."""
    items = _manifest()
    assert [x["id"] for x in items if x.get("hidden")] == HIDDEN_ANNOUNCERS
    assert [x["id"] for x in items if not x.get("hidden")] == VISIBLE_ANNOUNCERS
    by_id = {x["id"]: x for x in items}
    assert all(by_id[cid]["hidden"] is True for cid in HIDDEN_ANNOUNCERS)
    assert all("hidden" not in by_id[cid] for cid in VISIBLE_ANNOUNCERS)
    # the visible loop cards are exactly the five frontal ones + Seoa 3D + the Doyun loop card + the 4 OTS/standing loop cards + the 2 full-body weather-anchor loop cards
    assert [x["id"] for x in items if x.get("loop") and not x.get("hidden")] == [
        "seoa_3d", "cg17_front", "cg10_front", "cg12_front", "cg13_front", "cg14_front", "doyun",
        "cg10_ots", "seorin_ots", "cg10_stand", "seorin_stand", "cg10_full", "seorin_full",
        "chaewon_front", "chaewon_stand", "soyul_front", "soyul_stand", "nayeon_front", "nayeon_stand", "jia_front", "jia_stand", "sofia_front", "sofia_stand", "harin_adj_front", "harin_adj_stand", "rua_adj_front", "rua_adj_stand", "mari_adj_front", "mari_adj_stand", "thea_adj_front", "thea_adj_stand", "adele_adj_front", "adele_adj_stand", "sera_adj_front", "sera_adj_stand", "ria_adj_front", "ria_adj_stand"]
    # the static seoa photo stays in the manifest (file and still reference untouched) but is hidden, and stays a still photo
    assert by_id["seoa"]["hidden"] is True and by_id["seoa"]["loop"] is None
    assert by_id["seoa"]["image"] == "assets/announcers/seoa_studio_closed_mouth_16x9.webp"
    assert (SITE / by_id["seoa"]["image"]).is_file()
    # hidden cards keep every asset they reference (nothing was deleted) and the manifest note documents the flag
    for x in items:
        if x.get("loop") and x["loop"].endswith(".b64"):
            assert (SITE / x["loop"]).is_file(), x["id"]
    assert "hidden" in json.loads(ANNOUNCERS_JSON.read_text(encoding="utf-8"))["note"]
    # zones: every card is explicit; special cards are locked + hidden (fail-closed), general cards unlocked
    assert all(x["zone"] in ("general", "special") and isinstance(x["locked"], bool) for x in items)
    assert [x["id"] for x in items if x["zone"] == "special"] == SPECIAL_ANNOUNCERS
    assert all(x["locked"] is True and x["hidden"] is True and x["originalName"]["ko"] and x["alias"]["ko"] and x["lockReason"]["ko"]
               for x in items if x["zone"] == "special")
    assert all(x["locked"] is False for x in items if x["zone"] == "general")
    assert all(1 <= len(x["impressionTags"]) <= 3 and all(t["ko"] and t["en"] for t in x["impressionTags"]) for x in items)


@pytest.mark.parametrize("path,lang", [(KO, "ko"), (EN, "en")], ids=["ko", "en"])
def test_pages_open_on_the_lipsync_tab_with_the_slideshow_on_the_second_tab(path, lang):
    s = path.read_text(encoding="utf-8")
    main = s[s.index('<main id="main">'):s.index("</main>")]
    # tabs on top: the tab bar sits above both builders, lip-sync is the selected default, slideshow is the second tab
    tabs = main[main.index('<section id="vtop"'):main.index("</section>", main.index('<section id="vtop"'))]
    assert 'id="vtabs"' in tabs and 'role="tablist"' in tabs
    assert tabs.index('id="vt-lip"') < tabs.index('id="vt-slide"')
    lip = re.search(r'<button[^>]*id="vt-lip"[^>]*>[^<]*</button>', tabs).group(0)
    slide = re.search(r'<button[^>]*id="vt-slide"[^>]*>[^<]*</button>', tabs).group(0)
    assert 'role="tab"' in lip and 'aria-selected="true"' in lip and 'aria-controls="lipsync"' in lip
    assert 'role="tab"' in slide and 'aria-selected="false"' in slide and 'aria-controls="vslide"' in slide and 'tabindex="-1"' in slide
    assert (lip.endswith('AI 아나운서 립싱크</button>') if lang == "ko" else lip.endswith('AI Announcer Lip-sync</button>'))
    assert (slide.endswith('슬라이드쇼</button>') if lang == "ko" else slide.endswith('Slideshow</button>'))
    assert main.index('<section id="vtop"') < main.index('<section id="lipsync"')
    assert main.index('<section id="vtop"') < main.index('<section id="vslide"')
    # the lip-sync panel is visible by default (not hidden); the untouched slideshow builder waits hidden on its own tab
    assert '<section id="lipsync" role="tabpanel" aria-labelledby="vt-lip" style="padding-block:8px 180px">' in main
    assert '<section id="vslide" role="tabpanel" aria-labelledby="vt-slide" hidden style="padding-block:20px 56px">' in main
    assert main.index('<div class="mb vd">') < main.index('<section id="lipsync"')      # slideshow markup stays where it was, 100% intact
    css = s[s.index('<style id="vtabs-css">'):s.index("</style>", s.index('<style id="vtabs-css">'))]
    assert "#vslide[hidden]{display:none!important}" in css
    assert '#vtabs .vtab[aria-selected="true"]' in css and ".fox-toggle" in css
    # the tab script toggles both panels' hidden state and follows #lipsync / #slideshow
    script = s[s.index('<script id="vtabs-fox-js">'):s.index("</script>", s.index('<script id="vtabs-fox-js">'))]
    assert "panes[id].hidden=(id!==k)" in script
    assert "h==='slideshow'||h==='vslide'" in script and "h==='lipsync'" in script
    assert "window.addEventListener('hashchange',fromHash);" in script
    assert "window.dispatchEvent(new Event('resize'));" in script        # the fullscreen slideshow stage re-measures when shown
    # the announcer grid drops manifest cards flagged hidden (tilted / clapping non-frontal loops)
    mtl = s[s.index('<script id="mtl-js">'):s.index("</script>", s.index('<script id="mtl-js">'))]
    assert "ANNS=((j&&j.items)||[]).filter(function(x){return !x.hidden||x.zone==='special';});" in mtl


@pytest.mark.parametrize("path,lang", [(KO, "ko"), (EN, "en")], ids=["ko", "en"])
def test_pages_keep_the_desert_fox_guide_hidden_by_default_with_an_on_demand_toggle(path, lang):
    s = path.read_text(encoding="utf-8")
    # 2026-12-29: the roaming fox guide is NOT booted on Video Studio by default (it floated over the result box);
    # no static fox scripts - a small bottom-right toggle loads the shared fox-data.js then fox.js only when clicked
    assert '<script src="../assets/fox-data.js" defer></script>' not in s
    assert '<script src="../assets/fox.js" defer></script>' not in s
    assert 'id="foxToggle" class="fox-toggle" aria-pressed="false"' in s
    script = s[s.index('<script id="vtabs-fox-js">'):s.index("</script>", s.index('<script id="vtabs-fox-js">'))]
    assert "document.getElementById('foxToggle')" in script
    assert "d.src='../assets/fox-data.js'" in script and "f.src='../assets/fox.js'" in script
    assert "if(foxOn()) foxStop(); else foxStart();" in script
    # hiding it on this page restores whatever session preference the other pages had
    assert "sessionStorage.getItem('ais_fox_off')" in script and "sessionStorage.setItem('ais_fox_off',foxPrev)" in script
    # fox.js and fox.css themselves are shared site assets and stay as they are
    assert (SITE / "assets" / "fox.js").is_file() and (SITE / "assets" / "fox.css").is_file()


def test_vtabs_script_is_identical_in_both_languages():
    def block(path):
        s = path.read_text(encoding="utf-8")
        return s[s.index('<script id="vtabs-fox-js">'):s.index("</script>", s.index('<script id="vtabs-fox-js">'))]
    a, b = block(KO), block(EN)
    norm = lambda t: re.sub(r"var TT=\{[^}]*\};", "var TT={};", t)
    assert norm(a) == norm(b)
    for p in (KO, EN):
        s = p.read_text(encoding="utf-8")
        assert [i for i in _ids(s) if i in ("vtop", "vtabs", "vt-lip", "vt-slide", "vslide", "lipsync")] == [
            "vtop", "vtabs", "vt-lip", "vt-slide", "vslide", "lipsync"]


def test_front_loops_full_studio_16x9_breathe_blink_with_steady_head_and_hands():
    """Each of the 5 straight-on frontal 8 s loops (1280x720, 24 fps, 192 frames) is a high-contrast 16:9 full-studio
    broadcast shot like Seoa 3D / Doyun, built from one images --edit studio still of that announcer (same face, closed-
    mouth smile, hair, outfit and calm hands on the curved anchor desk, in a studio chosen for figure-ground contrast).
    ZERO left-right head sway: the head/hair band stays still for the whole loop; only a subtle vertical chest-breathing
    warp (3 px peak, zero at the head/neck and zero on the desk/hands, so the hands stay resting on the desk). Two masked
    eye blinks at the turn frames t = 2.0 s (f48) and t = 6.0 s (f144): 7 frames = 0.29 s each (40% half -> half ->
    closed -> closed -> closed -> half -> 40% half) made from half-closed and closed eyelid edits applied only inside a
    tight feathered eye mask; outside the mask the mouth/cheeks stay the still's pixels. The finished 8 s loop is a
    96-frame (4 s) ping-pong cycle (0..48, 47..1) repeated 2x."""
    import shutil
    import subprocess
    import tempfile
    ff, fp = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if ff is None or fp is None:
        pytest.skip("ffmpeg/ffprobe is not installed on this machine")
    cards = [x for x in _manifest() if x["id"].endswith("_front")]
    assert [c["id"] for c in cards] == ["cg17_front", "cg10_front", "cg12_front", "cg13_front", "cg14_front", "chaewon_front", "soyul_front", "nayeon_front", "jia_front", "sofia_front"]
    # gray 160x90 bands (1/8 scale of 1280x720): both eyes, hair crown (head), chest, lower face (nose/cheeks/mouth/chin), both hands
    bands = {
        "cg17_front": dict(eye=(22, 27, 72, 87), head=(10, 18, 68, 88), chest=(52, 64, 68, 92), mouth=(30, 34, 74, 86), hands=(77, 85, 71, 91)),
        "cg10_front": dict(eye=(16, 21, 72, 85), head=(4, 13, 70, 88), chest=(45, 58, 68, 92), mouth=(26, 30, 74, 85), hands=(77, 86, 68, 92)),  # 2027-01-02 remade square-on still, bands re-measured
        "cg12_front": dict(eye=(22, 26, 73, 86), head=(8, 18, 70, 90), chest=(52, 64, 68, 92), mouth=(32, 36, 74, 86), hands=(77, 85, 68, 92)),  # 2027-01-02 remade square-on still, bands re-measured
        "cg13_front": dict(eye=(21, 27, 74, 90), head=(9, 17, 70, 92), chest=(45, 60, 68, 92), mouth=(32, 35, 75, 86), hands=(76, 86, 67, 95)),
        # 2026-12-29: 유림 정면 루프를 정면 5인 평균 높이(정수리·눈·어깨·책상/손)에 맞춰 재구도 → 밴드를 새 구도에서 재측정
        "cg14_front": dict(eye=(20, 25, 75, 89), head=(6, 15, 75, 90), chest=(52, 65, 68, 90), mouth=(29, 33, 76, 86), hands=(76, 84, 66, 95)),
        # 2027-01-02: four new announcers (seated frontal cards), bands measured on their stills
        "chaewon_front": dict(eye=(20, 24, 72, 86), head=(6, 16, 70, 88), chest=(50, 62, 68, 92), mouth=(30, 34, 74, 86), hands=(76, 84, 68, 92)),
        "soyul_front": dict(eye=(20, 24, 72, 87), head=(6, 16, 72, 90), chest=(50, 62, 68, 92), mouth=(30, 34, 74, 87), hands=(76, 84, 68, 92)),
        "nayeon_front": dict(eye=(22, 26, 73, 86), head=(8, 18, 70, 90), chest=(52, 64, 68, 92), mouth=(32, 36, 74, 86), hands=(76, 84, 68, 92)),
        "jia_front": dict(eye=(20, 25, 73, 85), head=(6, 16, 70, 88), chest=(50, 62, 68, 92), mouth=(30, 34, 74, 85), hands=(76, 84, 68, 92)),
        # 2027-01-02 (later): Sofia frontal card kept (Lin/Elena/Layla removed same day at owner request), bands measured on her still
        "sofia_front": dict(eye=(20, 24, 72, 86), head=(8, 18, 70, 90), chest=(52, 64, 68, 92), mouth=(30, 36, 74, 86), hands=(76, 84, 68, 92)),
    }
    blink_frames = set(list(range(45, 52)) + list(range(141, 148)))
    W, H = 160, 90
    for card in cards:
        b = bands[card["id"]]
        raw = base64.b64decode((SITE / card["loop"]).read_text(encoding="ascii"))
        assert 100_000 < len(raw) < 2_000_000 and raw[4:8] == b"ftyp", card["id"]
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "loop.mp4"
            p.write_bytes(raw)
            probe = json.loads(subprocess.run(
                [fp, "-v", "error", "-show_entries", "stream=width,height,r_frame_rate,nb_frames,pix_fmt", "-of", "json", str(p)],
                capture_output=True, text=True, timeout=60).stdout)
            st = probe["streams"][0]
            assert (st["width"], st["height"], st["pix_fmt"]) == (1280, 720, "yuv420p"), card["id"]
            assert st["r_frame_rate"] == "24/1" and int(st["nb_frames"]) == 192, card["id"]
            y = subprocess.run([ff, "-v", "error", "-i", str(p), "-vf", "scale=%d:%d" % (W, H), "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                               capture_output=True, timeout=120).stdout
        frames = [y[i * W * H:(i + 1) * W * H] for i in range(len(y) // (W * H))]
        assert len(frames) == 192, card["id"]
        mad = lambda a, b2: sum(abs(x - z) for x, z in zip(a, b2)) / float(len(a))
        band = lambda f, box: b"".join(f[row * W + box[2]:row * W + box[3]] for row in range(box[0], box[1]))
        eye = lambda f: band(f, b["eye"])
        head = lambda f: band(f, b["head"])
        chest = lambda f: band(f, b["chest"])
        mouth = lambda f: band(f, b["mouth"])
        hands = lambda f: band(f, b["hands"])
        bg = lambda f: b"".join(f[row * W:row * W + 40] for row in range(H))
        # the finished 8 s loop is a 96-frame (4 s) ping-pong cycle repeated 2x (blink included)
        for i in range(192):
            assert mad(frames[i], frames[i % 96]) < 1.5, (card["id"], "cycle96", i)
            assert mad(frames[i % 96], frames[96 - (i % 96)]) < 1.5, (card["id"], "mirror96", i)
        # only the chest breathes: it rises smoothly to the peak at t = 2.0 s (f48) and relaxes; small steps, no jump cut
        assert mad(chest(frames[0]), chest(frames[48])) > 0.8, card["id"]
        assert max(mad(chest(frames[i]), chest(frames[i + 1])) for i in range(95)) < 0.8, card["id"]
        # ZERO head sway: the hair-crown band of the head (no eyes) never moves across the whole loop
        assert max(mad(head(frames[i]), head(frames[0])) for i in range(192)) < 0.8, card["id"]
        assert max(mad(frames[i], frames[i - 1]) for i in range(1, 192)) < 4.0, card["id"]
        # eyes stay open everywhere outside the two 7-frame blink windows
        for i in list(range(0, 44)) + list(range(53, 96)):
            assert mad(eye(frames[i]), eye(frames[0])) < 1.5, (card["id"], "eyes open", i)
        # two crisp natural blinks: t = 2.0 s (f48) and t = 6.0 s (f144), 7 frames = 0.29 s each
        for center in (48, 144):
            opened = eye(frames[center - 4])                   # f44 / f140, fully open
            vals = [mad(opened, eye(frames[q])) for q in range(center - 3, center + 4)]
            assert vals[0] > 1.0 and vals[6] > 1.0, (card["id"], center, "partial", vals)      # 40% half
            assert vals[1] > 3.0 and vals[5] > 3.0, (card["id"], center, "half", vals)         # half-closed edit
            assert vals[2] > 8.0 and vals[3] > 8.0 and vals[4] > 8.0, (card["id"], center, "closed", vals)   # closed edit
            assert vals[1] > vals[0] and vals[3] > vals[1], (card["id"], center, "closing", vals)
            assert mad(opened, eye(frames[center + 4])) < 1.0, (card["id"], center, "open again")
        # the eyelid edits stay inside the eye mask: mouth / cheeks do not change at any blink frame
        for q in sorted(blink_frames):
            assert mad(mouth(frames[q]), mouth(frames[44])) < 2.0, (card["id"], "mouth/cheeks", q)
        # both hands stay resting on the desk for the whole loop (no lift, no wobble) and the studio background stays still
        assert max(mad(hands(frames[i]), hands(frames[0])) for i in range(192)) < 3.0, card["id"]
        assert max(mad(hands(frames[i]), hands(frames[i - 1])) for i in range(1, 192)) < 1.0, card["id"]
        assert max(mad(bg(frames[i]), bg(frames[0])) for i in range(192)) < 1.5, card["id"]



def test_new_announcer_standing_loops_breathe_and_blink_square_on():
    """2027-01-02: Chaewon/Soyul/Nayeon/Jia standing cards are square-on frontal 1280x720 24fps 8s silent loops
    (96-frame ping-pong x2, start=end neutral) with chest-breathing warp and two masked blinks, no gesture clips."""
    import shutil
    import subprocess
    import tempfile
    ff, fp = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if ff is None or fp is None:
        pytest.skip("ffmpeg/ffprobe is not installed on this machine")
    bands = {
        "chaewon_stand": dict(eye=(16, 20, 75, 85), chest=(38, 50, 68, 92)),
        "soyul_stand": dict(eye=(17, 21, 74, 86), chest=(40, 52, 68, 92)),
        "nayeon_stand": dict(eye=(19, 23, 74, 85), chest=(42, 54, 68, 92)),
        "jia_stand": dict(eye=(18, 22, 74, 84), chest=(40, 52, 68, 92)),
        "sofia_stand": dict(eye=(20, 24, 72, 87), chest=(42, 54, 68, 92)),
    }
    by_id = {x["id"]: x for x in _manifest()}
    W, H = 160, 90
    for cid, b in bands.items():
        card = by_id[cid]
        assert "gestures" not in card and card["gesturesVerified"] is False, cid
        raw = base64.b64decode((SITE / card["loop"]).read_text(encoding="ascii"))
        assert 100_000 < len(raw) < 2_000_000 and raw[4:8] == b"ftyp", cid
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "loop.mp4"; path.write_bytes(raw)
            probe = json.loads(subprocess.run(
                [fp, "-v", "error", "-show_entries", "stream=codec_type,width,height,r_frame_rate,nb_frames,pix_fmt", "-of", "json", str(path)],
                capture_output=True, text=True, timeout=60).stdout)
            assert len(probe["streams"]) == 1, cid  # silent: video stream only
            st = probe["streams"][0]
            assert (st["width"], st["height"], st["pix_fmt"], st["r_frame_rate"], int(st["nb_frames"])) == (1280, 720, "yuv420p", "24/1", 192), cid
            y = subprocess.run([ff, "-v", "error", "-i", str(path), "-vf", "scale=%d:%d" % (W, H), "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                               capture_output=True, timeout=120).stdout
        frames = [y[i * W * H:(i + 1) * W * H] for i in range(len(y) // (W * H))]
        assert len(frames) == 192, cid
        mad = lambda a, b2: sum(abs(x - z) for x, z in zip(a, b2)) / float(len(a))
        band = lambda f, box: b"".join(f[row * W + box[2]:row * W + box[3]] for row in range(box[0], box[1]))
        for i in range(192):
            assert mad(frames[i], frames[i % 96]) < 1.5, (cid, "cycle96", i)
            assert mad(frames[i % 96], frames[96 - (i % 96)]) < 1.5, (cid, "mirror96", i)
        assert mad(band(frames[0], b["chest"]), band(frames[48], b["chest"])) > 0.8, cid
        for center in (48, 144):
            opened = band(frames[center - 4], b["eye"])
            vals = [mad(opened, band(frames[q], b["eye"])) for q in range(center - 3, center + 4)]
            assert vals[0] > 1.0 and vals[2] > 3.0 and vals[3] > vals[1] > vals[0], (cid, center, vals)
            assert mad(opened, band(frames[center + 4], b["eye"])) < 1.0, (cid, center, "open again")
        assert max(mad(frames[i], frames[i - 1]) for i in range(1, 192)) < 4.0, cid

def test_doyun_loop_breathes_and_blinks_from_his_exact_studio_still():
    """The 8 s Doyun loop turns his still photo into a loop card without any generative video (the video model refuses a
    realistic-person clip): 192 frames at 24 fps, 1280x720 yuv420p, built as a 96-frame (4.0 s) ping-pong cycle
    (frame[q] == frame[96-q]) repeated 2x. Only the chest breathes (smooth upward warp: 3 px peak at 2.0 s, zero at the
    neck/head and at the desk/hands) and both eyes blink closed once per cycle (t = 2.0 s and 6.0 s). The hands and the
    studio background never move, so there is no ghosting between poses and the hands stay resting on the desk all loop."""
    import shutil
    import subprocess
    import tempfile
    ff, fp = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if ff is None or fp is None:
        pytest.skip("ffmpeg/ffprobe is not installed on this machine")
    card = next(x for x in _manifest() if x["id"] == "doyun")
    assert card["loop"] == "assets/announcers/doyun_studio_front_loop_8s.mp4.b64" and card["fps"] == 24
    assert card["image"] == "assets/announcers/doyun_studio_closed_16x9.webp"      # the still stays as the poster
    raw = base64.b64decode((SITE / card["loop"]).read_text(encoding="ascii"))
    assert 100_000 < len(raw) < 2_000_000 and raw[4:8] == b"ftyp"
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "doyun_loop.mp4"
        p.write_bytes(raw)
        probe = json.loads(subprocess.run(
            [fp, "-v", "error", "-show_entries", "stream=width,height,r_frame_rate,nb_frames,pix_fmt", "-of", "json", str(p)],
            capture_output=True, text=True, timeout=60).stdout)
        st = probe["streams"][0]
        assert (st["width"], st["height"], st["pix_fmt"]) == (1280, 720, "yuv420p")
        assert st["r_frame_rate"] == "24/1" and int(st["nb_frames"]) == 192
        W, H = 160, 90
        y = subprocess.run([ff, "-v", "error", "-i", str(p), "-vf", "scale=%d:%d" % (W, H), "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                           capture_output=True, timeout=120).stdout
    frames = [y[i * W * H:(i + 1) * W * H] for i in range(len(y) // (W * H))]
    assert len(frames) == 192
    mad = lambda a, b: sum(abs(x - z) for x, z in zip(a, b)) / float(len(a))
    band = lambda f, r0, r1, c0, c1: b"".join(f[row * W + c0:row * W + c1] for row in range(r0, r1))
    for i in range(192):
        assert mad(frames[i], frames[i % 96]) < 1.5, ("cycle", i)                    # 2 identical 96-frame cycles
        assert mad(frames[i % 96], frames[96 - (i % 96)]) < 1.5, ("mirror", i)       # frame p == frame 96-p: ping-pong
    # breathing: chest band (x 415..865, y 306..567 at 1280x720 = cols 52..108, rows 38..71) rises smoothly to the peak at 2.0 s
    chest = lambda f: band(f, 40, 70, 53, 108)
    assert mad(chest(frames[0]), chest(frames[48])) > 0.8                         # measured 1.55: the chest really breathes
    assert max(mad(chest(frames[i]), chest(frames[i + 1])) for i in range(96)) < 0.6   # measured 0.24: smooth, no jump
    # blink: eye band (x 560..720, y 160..240 = cols 69..91, rows 20..26) closes at 2.0 s / 6.0 s, open the rest of the cycle
    eye = lambda f: band(f, 20, 26, 69, 91)
    assert mad(eye(frames[0]), eye(frames[48])) > 2.0                             # measured 4.28
    assert max(mad(eye(frames[0]), eye(frames[q])) for q in range(40)) < 0.5      # eyes open except the blink (measured 0.02)
    # hands stay resting on the desk (x 512..768, y 568..688 = cols 64..96, rows 71..86) and the background never moves
    hands = lambda f: band(f, 71, 86, 64, 96)
    assert max(mad(hands(frames[i]), hands(frames[0])) for i in range(192)) < 3.0   # measured 0.22: coding noise only
    assert max(mad(hands(frames[i]), hands(frames[i - 1])) for i in range(1, 192)) < 1.0
    assert max(mad(band(frames[i], 0, 90, 0, 50), band(frames[0], 0, 90, 0, 50)) for i in range(192)) < 1.5     # studio background
    assert max(mad(frames[i], frames[i - 1]) for i in range(1, 192)) < 4.0         # small steps only, no jump cut


def test_ots_and_standing_loops_breathe_and_blink_from_their_exact_stills(service):
    """The four 16:9 OTS / standing cards (cg10_ots, seorin_ots, cg10_stand, seorin_stand) keep Justin's exact ChatGPT
    portraits (only cropped/resized to 1280x720) and animate them without generative video: 192 frames at 24 fps, 1280x720
    yuv420p, a 96-frame (4.0 s) ping-pong cycle (frame[q] == frame[96-q]) repeated 2x. Only the central chest breathes
    (smooth upward warp, 3 px peak at 2.0 s, zero at the head/neck and zero on the hands/desk/background) and both eyes
    blink twice (t = 2.0 s / f48 and t = 6.0 s / f144), 7 frames = 0.29 s each: 40% half -> half (images --edit) ->
    closed (images --edit) x3 -> half -> 40% half, applied only inside a feathered eye-socket mask, so the mouth/cheeks,
    head, hands and studio background stay the still's pixels. Thumbs are 720x540 (4:3) WebP taken from frame 0."""
    import io
    import shutil
    import subprocess
    import tempfile
    from PIL import Image
    ff, fp = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if ff is None or fp is None:
        pytest.skip("ffmpeg/ffprobe is not installed on this machine")
    # gray 160x90 bands (1/8 scale of 1280x720): (col0, col1, row0, row1) -> both eyes, hair crown/head, chest, lower face, hands, right studio bg
    bands = {
        "cg10_ots": dict(eye=(38, 52, 15, 23), head=(36, 56, 3, 14), chest=(43, 56, 53, 72), mouth=(45, 55, 33, 40), hands=(33, 63, 79, 87), bg=(90, 160, 0, 90)),
        "seorin_ots": dict(eye=(40, 56, 16, 25), head=(37, 59, 3, 13), chest=(43, 53, 53, 71), mouth=(46, 55, 35, 43), hands=(32, 61, 77, 87), bg=(90, 160, 0, 90)),
        "cg10_stand": dict(eye=(36, 49, 14, 20), head=(35, 50, 3, 12), chest=(41, 52, 45, 62), mouth=(38, 48, 23, 29), hands=(40, 57, 71, 84), bg=(90, 160, 0, 90)),
        "seorin_stand": dict(eye=(38, 51, 12, 18), head=(37, 52, 2, 12), chest=(41, 50, 47, 65), mouth=(42, 51, 22, 29), hands=(41, 58, 77, 87), bg=(90, 160, 0, 90)),
    }
    by_id = {x["id"]: x for x in _manifest()}
    W, H = 160, 90
    for cid, b in bands.items():
        card = by_id[cid]
        assert card["loop"] == "assets/announcers/%s_loop_8s.mp4.b64" % cid and card["fps"] == 24, cid
        assert card["thumb"] == "assets/announcers/%s_thumb.webp.b64" % cid and card["image"] == card["thumb"], cid
        assert card["origin"] == "ai-generated" and card["voice"] in {p["id"] for p in service.VOICE_PRESETS}, cid
        assert card.get("gesturesVerified") is False and "gestures" not in card and "hidden" not in card, cid
        # the 720x540 (4:3) thumb decodes to a real WebP from frame 0 of the loop
        thumb = base64.b64decode((SITE / card["thumb"]).read_text(encoding="ascii"))
        assert thumb[:4] == b"RIFF" and thumb[8:12] == b"WEBP", cid
        assert Image.open(io.BytesIO(thumb)).size == (720, 540), cid
        raw = base64.b64decode((SITE / card["loop"]).read_text(encoding="ascii"))
        assert 100_000 < len(raw) < 2_000_000 and raw[4:8] == b"ftyp", cid
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "loop.mp4"
            p.write_bytes(raw)
            probe = json.loads(subprocess.run(
                [fp, "-v", "error", "-show_entries", "stream=width,height,r_frame_rate,nb_frames,pix_fmt", "-of", "json", str(p)],
                capture_output=True, text=True, timeout=60).stdout)
            st = probe["streams"][0]
            assert (st["width"], st["height"], st["pix_fmt"]) == (1280, 720, "yuv420p"), cid
            assert st["r_frame_rate"] == "24/1" and int(st["nb_frames"]) == 192, cid
            y = subprocess.run([ff, "-v", "error", "-i", str(p), "-vf", "scale=%d:%d" % (W, H), "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                               capture_output=True, timeout=120).stdout
        frames = [y[i * W * H:(i + 1) * W * H] for i in range(len(y) // (W * H))]
        assert len(frames) == 192, cid
        mad = lambda a, b2: sum(abs(x - z) for x, z in zip(a, b2)) / float(len(a))
        band = lambda f, box: b"".join(f[row * W + box[0]:row * W + box[1]] for row in range(box[2], box[3]))
        eye = lambda f: band(f, b["eye"])
        head = lambda f: band(f, b["head"])
        chest = lambda f: band(f, b["chest"])
        mouth = lambda f: band(f, b["mouth"])
        hands = lambda f: band(f, b["hands"])
        bg = lambda f: band(f, b["bg"])
        # 96-frame ping-pong cycle repeated 2x (blink included)
        for i in range(192):
            assert mad(frames[i], frames[i % 96]) < 1.5, (cid, "cycle96", i)
            assert mad(frames[i % 96], frames[96 - (i % 96)]) < 1.5, (cid, "mirror96", i)
        # only the chest breathes: rises smoothly to the peak at t = 2.0 s (f48), small steps, no jump cut
        assert mad(chest(frames[0]), chest(frames[48])) > 0.8, cid
        assert max(mad(chest(frames[i]), chest(frames[i + 1])) for i in range(95)) < 0.8, cid
        # ZERO head sway: the hair-crown band of the head never moves across the whole loop
        assert max(mad(head(frames[i]), head(frames[0])) for i in range(192)) < 0.8, cid
        assert max(mad(frames[i], frames[i - 1]) for i in range(1, 192)) < 4.0, cid
        # eyes stay open everywhere outside the two 7-frame blink windows
        for i in list(range(0, 44)) + list(range(53, 96)):
            assert mad(eye(frames[i]), eye(frames[0])) < 1.5, (cid, "eyes open", i)
        # two crisp natural blinks: t = 2.0 s (f48) and t = 6.0 s (f144), 7 frames = 0.29 s each
        for center in (48, 144):
            opened = eye(frames[center - 4])                   # f44 / f140, fully open
            vals = [mad(opened, eye(frames[q])) for q in range(center - 3, center + 4)]
            assert vals[0] > 1.0 and vals[6] > 1.0, (cid, center, "partial", vals)      # 40% half
            assert vals[1] > 3.0 and vals[5] > 3.0, (cid, center, "half", vals)         # images --edit half-closed
            assert vals[2] > 7.0 and vals[3] > 7.0 and vals[4] > 7.0, (cid, center, "closed", vals)   # images --edit closed
            assert vals[1] > vals[0] and vals[3] > vals[1], (cid, center, "closing", vals)
            assert mad(opened, eye(frames[center + 4])) < 1.0, (cid, center, "open again")
        # the eyelid edits stay inside the eye mask: mouth / cheeks do not change at any blink frame
        for q in sorted(set(list(range(45, 52)) + list(range(141, 148)))):
            assert mad(mouth(frames[q]), mouth(frames[44])) < 2.0, (cid, "mouth/cheeks", q)
        # both hands stay resting (OTS on the desk / standing clasped) for the whole loop, and the studio background stays still
        assert max(mad(hands(frames[i]), hands(frames[0])) for i in range(192)) < 3.0, cid
        assert max(mad(hands(frames[i]), hands(frames[i - 1])) for i in range(1, 192)) < 1.0, cid
        assert max(mad(bg(frames[i]), bg(frames[0])) for i in range(192)) < 1.5, cid


def test_fullbody_weather_loops_breathe_and_blink_from_their_exact_stills(service):
    """The two 16:9 full-body weather-anchor cards (cg10_full, seorin_full) keep Justin's headroom-fixed 1672x941 full-body
    studio masters (only cropped to 1672x940 and resized to 1280x720: hair crown to shoes + floor reflection, blue LED wall
    on the right two-thirds) and animate them without generative video: 192 frames at 24 fps, 1280x720 yuv420p, a 96-frame
    (4.0 s) ping-pong cycle (frame[q] == frame[96-q]) repeated 2x. Only the central chest breathes (smooth upward warp,
    2.5 px peak at 2.0 s, zero at the head/neck and zero on the clasped hands, skirt/pants, legs, shoes, floor reflection
    and studio background) and both eyes blink twice (t = 2.0 s / f48 and t = 6.0 s / f144), 7 frames = 0.29 s each:
    40% half -> half (images --edit) -> closed (images --edit) x3 -> half -> 40% half, applied only inside a tight feathered
    eye-socket mask, so the mouth/cheeks, head, hands and studio background stay the still's pixels. Thumbs are 720x540
    (4:3) WebP crops of frame 0 (full figure, generous headroom)."""
    import io
    import shutil
    import subprocess
    import tempfile
    from PIL import Image
    ff, fp = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if ff is None or fp is None:
        pytest.skip("ffmpeg/ffprobe is not installed on this machine")
    # gray 160x90 bands (1/8 scale of 1280x720): (col0, col1, row0, row1)
    bands = {
        "cg10_full": dict(eye=(38, 45, 13, 15), crown=(36, 45, 8, 11), chest=(37, 46, 25, 31), mouth=(39, 44, 16, 18),
                          hands=(37, 46, 36, 42), legs=(34, 50, 42, 78), feet=(34, 50, 78, 90), bg=(70, 150, 0, 40)),
        "seorin_full": dict(eye=(38, 45, 11, 13), crown=(36, 45, 7, 10), chest=(37, 46, 25, 31), mouth=(39, 44, 16, 18),
                            hands=(37, 46, 36, 42), legs=(34, 50, 42, 78), feet=(34, 50, 78, 90), bg=(70, 150, 0, 40)),
    }
    voices = {"cg10_full": "yujin", "seorin_full": "seorin"}
    by_id = {x["id"]: x for x in _manifest()}
    W, H = 160, 90
    for cid, b in bands.items():
        card = by_id[cid]
        assert card["loop"] == "assets/announcers/%s_loop_8s.mp4.b64" % cid and card["fps"] == 24, cid
        assert card["thumb"] == "assets/announcers/%s_thumb.webp.b64" % cid and card["image"] == card["thumb"], cid
        assert card["origin"] == "ai-generated" and card["voice"] == voices[cid], cid
        assert card["voice"] in {p["id"] for p in service.VOICE_PRESETS}, cid
        assert card.get("gesturesVerified") is False and "gestures" not in card and "hidden" not in card, cid
        # the 720x540 (4:3) thumb decodes to a real WebP from frame 0 of the loop
        thumb = base64.b64decode((SITE / card["thumb"]).read_text(encoding="ascii"))
        assert thumb[:4] == b"RIFF" and thumb[8:12] == b"WEBP", cid
        assert Image.open(io.BytesIO(thumb)).size == (720, 540), cid
        raw = base64.b64decode((SITE / card["loop"]).read_text(encoding="ascii"))
        assert 100_000 < len(raw) < 2_000_000 and raw[4:8] == b"ftyp", cid
        assert 0 <= raw.index(b"moov") < raw.index(b"mdat"), cid                       # faststart: moov before mdat
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "loop.mp4"
            p.write_bytes(raw)
            probe = json.loads(subprocess.run(
                [fp, "-v", "error", "-show_entries", "stream=codec_name,profile,level,width,height,r_frame_rate,nb_frames,pix_fmt:format=duration", "-of", "json", str(p)],
                capture_output=True, text=True, timeout=60).stdout)
            st = probe["streams"][0]
            assert (st["codec_name"], st["profile"], int(st["level"])) == ("h264", "High", 31), cid
            assert (st["width"], st["height"], st["pix_fmt"]) == (1280, 720, "yuv420p"), cid
            assert st["r_frame_rate"] == "24/1" and int(st["nb_frames"]) == 192, cid
            assert abs(float(probe["format"]["duration"]) - 8.0) < 0.01, cid
            assert len(probe["streams"]) == 1, cid                                       # silent: one video stream only
            y = subprocess.run([ff, "-v", "error", "-i", str(p), "-vf", "scale=%d:%d" % (W, H), "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                               capture_output=True, timeout=120).stdout
        frames = [y[i * W * H:(i + 1) * W * H] for i in range(len(y) // (W * H))]
        assert len(frames) == 192, cid
        mad = lambda a, b2: sum(abs(x - z) for x, z in zip(a, b2)) / float(len(a))
        band = lambda f, box: b"".join(f[row * W + box[0]:row * W + box[1]] for row in range(box[2], box[3]))
        eye = lambda f: band(f, b["eye"])
        crown = lambda f: band(f, b["crown"])
        chest = lambda f: band(f, b["chest"])
        mouth = lambda f: band(f, b["mouth"])
        hands = lambda f: band(f, b["hands"])
        legs = lambda f: band(f, b["legs"])
        feet = lambda f: band(f, b["feet"])
        bg = lambda f: band(f, b["bg"])
        # 96-frame ping-pong cycle repeated 2x (blink included)
        for i in range(192):
            assert mad(frames[i], frames[i % 96]) < 1.5, (cid, "cycle96", i)
            assert mad(frames[i % 96], frames[96 - (i % 96)]) < 1.5, (cid, "mirror96", i)
        # only the chest breathes: rises smoothly to the peak at t = 2.0 s (f48), small steps, no jump cut
        assert mad(chest(frames[0]), chest(frames[48])) > 0.8, cid                       # measured 2.67~3.32
        assert max(mad(chest(frames[i]), chest(frames[i + 1])) for i in range(95)) < 0.8, cid   # measured 0.37~0.41
        # ZERO head sway: the hair-crown band of the head never moves across the whole loop
        assert max(mad(crown(frames[i]), crown(frames[0])) for i in range(192)) < 0.8, cid      # measured 0.11~0.19
        assert max(mad(frames[i], frames[i - 1]) for i in range(1, 192)) < 4.0, cid              # measured 0.15
        # eyes stay open everywhere outside the two 7-frame blink windows
        for i in list(range(0, 44)) + list(range(53, 96)):
            assert mad(eye(frames[i]), eye(frames[0])) < 1.5, (cid, "eyes open", i)              # measured 0.00~0.07
        # two crisp natural blinks: t = 2.0 s (f48) and t = 6.0 s (f144), 7 frames = 0.29 s each
        for center in (48, 144):
            opened = eye(frames[center - 4])                   # f44 / f140, fully open
            vals = [mad(opened, eye(frames[q])) for q in range(center - 3, center + 4)]
            assert vals[0] > 0.8 and vals[6] > 0.8, (cid, center, "partial", vals)      # 40% half (measured 1.5~2.6)
            assert vals[1] > 2.5 and vals[5] > 2.5, (cid, center, "half", vals)         # images --edit half-closed (3.9~4.6)
            assert vals[2] > 4.5 and vals[3] > 4.5 and vals[4] > 4.5, (cid, center, "closed", vals)   # closed (6.1~7.4)
            assert vals[1] > vals[0] and vals[3] > vals[1], (cid, center, "closing", vals)
            assert mad(opened, eye(frames[center + 4])) < 1.0, (cid, center, "open again")
        # the eyelid edits stay inside the eye mask: mouth / cheeks do not change at any blink frame
        for q in sorted(set(list(range(45, 52)) + list(range(141, 148)))):
            assert mad(mouth(frames[q]), mouth(frames[44])) < 2.0, (cid, "mouth/cheeks", q)
        # clasped hands, skirt/pants, legs, shoes + floor reflection stay still for the whole loop, and the background stays still
        assert max(mad(hands(frames[i]), hands(frames[0])) for i in range(192)) < 3.0, cid       # measured 0.32~0.43
        assert max(mad(hands(frames[i]), hands(frames[i - 1])) for i in range(1, 192)) < 1.0, cid
        assert max(mad(legs(frames[i]), legs(frames[0])) for i in range(192)) < 1.5, cid         # measured 0.16~0.17
        assert max(mad(feet(frames[i]), feet(frames[0])) for i in range(192)) < 1.5, cid         # measured <= 0.25
        assert max(mad(bg(frames[i]), bg(frames[0])) for i in range(192)) < 1.5, cid             # measured 0.14


def test_seoa_3d_loop_keeps_calm_hands_and_blinks_twice():
    """The 6 s Seoa 3D loop keeps PR #331's calm base - frames 119..143 of the original 144-frame clip (the settled
    both-hands-on-desk segment after the right-hand gesture ended) played forward then backward as a 48-frame (2 s)
    ping-pong cycle repeated 3x to 144 frames at 24 fps, 1280x720 - so the band around both hands on the desk (right
    hand on the tablet) barely changes over the whole loop (the old loop's right-hand lift ~1.25-4.0 s is gone).
    On top of that base two natural blinks are restored inside the eye sockets only: frames 40..45 (~1.7 s) and
    112..117 (~4.7 s) go narrow -> half -> closed x3 -> half -> open (three eyelid-state edits of the calm frame pasted
    through a feathered eye-socket mask), while the mouth and the rest of the face keep the base loop's own pixels."""
    import shutil
    import subprocess
    ff, fp = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if ff is None or fp is None:
        pytest.skip("ffmpeg/ffprobe is not installed on this machine")
    card = next(x for x in _manifest() if x["id"] == "seoa_3d")
    p = SITE / card["loop"]
    assert p.name == "seoa_3d_base_loop_6s.mp4" and p.is_file()
    assert p.read_bytes()[4:8] == b"ftyp"
    probe = json.loads(subprocess.run(
        [fp, "-v", "error", "-show_entries", "stream=width,height,r_frame_rate,nb_frames,pix_fmt", "-of", "json", str(p)],
        capture_output=True, text=True, timeout=60).stdout)
    st = probe["streams"][0]
    assert (st["width"], st["height"], st["pix_fmt"]) == (1280, 720, "yuv420p")
    assert st["r_frame_rate"] == "24/1" and int(st["nb_frames"]) == 144
    W, H = 160, 90
    raw = subprocess.run([ff, "-v", "error", "-i", str(p), "-vf", "scale=%d:%d" % (W, H), "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                         capture_output=True, timeout=120).stdout
    frames = [raw[i * W * H:(i + 1) * W * H] for i in range(len(raw) // (W * H))]
    assert len(frames) == 144
    mad = lambda a, b: sum(abs(x - z) for x, z in zip(a, b)) / float(len(a))
    assert mad(frames[0], frames[24]) > 0.3                                               # still moves (subtle nod), not a frozen frame
    assert max(mad(frames[i], frames[i - 1]) for i in range(1, 144)) < 4.0                # small steps only, no jump cut
    assert mad(frames[143], frames[0]) < 1.5                                              # seamless 6 s loop seam
    # both hands stay on the desk: x 520..960, y 560..664 at 1280x720 = cols 65..119, rows 70..82 here
    hands = lambda f: b"".join(f[row * W + 65:row * W + 120] for row in range(70, 83))
    assert max(mad(hands(frames[i]), hands(frames[0])) for i in range(144)) < 3.0          # the old loop's right-hand lift reached ~22.8
    assert max(mad(hands(frames[i]), hands(frames[i - 1])) for i in range(1, 144)) < 1.0  # hands stay still from frame to frame
    # two blinks inside the eye sockets only: x 566..716, y 197..240 at 1280x720 = cols 71..89, rows 25..29 here
    eye = lambda f: b"".join(f[row * W + 71:row * W + 90] for row in range(25, 30))
    ed = [mad(eye(frames[i]), eye(frames[0])) for i in range(144)]
    assert [i for i in range(144) if ed[i] > 20.0] == [42, 43, 44, 114, 115, 116]         # 2 blinks x 3 fully closed frames, 72 f (3.0 s) apart
    for a in (40, 112):                                                                   # narrow: lids just starting down
        assert 5.0 < ed[a] < 11.0, (a, ed[a])
    for a in (41, 45, 113, 117):                                                          # half: lids over the middle of the iris
        assert 11.0 < ed[a] < 18.0, (a, ed[a])
    for a in (39, 46, 111, 118):                                                          # open right before / after each blink
        assert ed[a] < 4.0, (a, ed[a])
    assert max(ed[i] for i in range(144) if not any(abs(i - c) <= 3 for c in (43, 115))) < 4.0   # eyes stay open elsewhere
    assert mad(eye(frames[41]), eye(frames[42])) > 10.0 and mad(eye(frames[44]), eye(frames[45])) > 10.0   # crisp close / reopen
    assert mad(eye(frames[42]), eye(frames[43])) < 1.0 and mad(eye(frames[43]), eye(frames[44])) < 1.0     # still while closed
    # the blink is confined to the eye sockets: the mouth band barely moves while the eyes close (base nod noise only)
    mouth = lambda f: b"".join(f[row * W + 75:row * W + 85] for row in range(32, 37))
    assert max(mad(mouth(frames[i]), mouth(frames[39])) for i in (40, 41, 42, 43, 44, 45)) < 2.0
    assert max(mad(mouth(frames[i]), mouth(frames[111])) for i in (112, 113, 114, 115, 116, 117)) < 2.0


# --- video studio cleanup (2026-12-27): the legacy full-body try-on picker folded under the announcer cards ----------------------

FOLD_OPEN = '<details class="mtl-lib-fold">'


@pytest.mark.parametrize("path,lang", [(KO, "ko"), (EN, "en")], ids=["ko", "en"])
def test_pages_fold_the_legacy_library_picker_closed_under_the_announcer_cards(path, lang):
    s = path.read_text(encoding="utf-8")
    section = s[s.index('<section id="lipsync"'):s.index("</section>", s.index('<section id="lipsync"'))]
    css = s[s.index('<style id="mtl-css">'):s.index("</style>", s.index('<style id="mtl-css">'))]
    # the announcer preset cards stay up top; the legacy "pick from my library" catalog sits below them in one <details>
    assert section.count('id="mtl-ann"') == 1 and section.count(FOLD_OPEN) == 1
    assert section.index('id="mtl-ann"') < section.index('id="mtl-annnote"') < section.index(FOLD_OPEN)
    fold = section[section.index(FOLD_OPEN):section.index("</details>", section.index(FOLD_OPEN))]
    # closed by default: the opening tag carries no `open` attribute
    assert not re.search(r"<details[^>]*\bopen\b", fold)
    # subtle summary label
    summary = re.search(r"<summary>([^<]+)</summary>", fold).group(1)
    assert summary == ("다른 모델·작업 결과에서 고르기" if lang == "ko" else "Pick from other models & results")
    # the legacy heading, filter chips, grid and empty note are all inside the fold, in that order
    for marker in ('<h4 class="mtl-subh">', 'id="mtl-chips"', 'id="mtl-lib"', 'id="mtl-libempty"'):
        assert marker in fold, marker
    assert fold.index('class="mtl-subh"') < fold.index('id="mtl-chips"') < fold.index('id="mtl-lib"') < fold.index('id="mtl-libempty"')
    # nothing from the upload tab or the picked panel was swept into the fold
    assert 'id="mtl-uppane"' not in fold and 'id="mtl-picked"' not in fold
    # tiles crop from the top so portrait / full-body photos keep their heads when the fold is opened
    assert "#lipsync .mtl-tile img{width:100%;aspect-ratio:1/1;object-fit:cover;object-position:center top;" in css
    # minimal styling matching Studio tokens: tame the site-wide <details>/<summary> box inside the lip-sync card, rotate chevron on open
    assert "#lipsync .mtl-lib-fold{margin:12px 0 0;padding:0 12px;border-radius:12px}" in css
    assert "#lipsync .mtl-lib-fold>summary{" in css and "#lipsync .mtl-lib-fold[open]>summary::after{" in css


def test_library_fold_markup_and_css_match_in_both_languages():
    def fold(path):
        s = path.read_text(encoding="utf-8")
        i = s.index(FOLD_OPEN)
        return s[i:s.index("</details>", i)]

    a, b = fold(KO), fold(EN)
    tags = lambda t: re.findall(r"</?[a-z0-9]+", t)
    assert tags(a) == tags(b)                             # same element skeleton in both languages
    ids = lambda t: re.findall(r'\sid="([^"]+)"', t)
    assert ids(a) == ids(b) == ["mtl-chips", "mtl-lib", "mtl-libempty"]
    assert a.count("<summary>") == b.count("<summary>") == 1
    assert not re.search(r"<details[^>]*\bopen\b", a) and not re.search(r"<details[^>]*\bopen\b", b)   # closed by default

    def css(path):
        s = path.read_text(encoding="utf-8")
        return s[s.index('<style id="mtl-css">'):s.index("</style>", s.index('<style id="mtl-css">'))]
    assert css(KO) == css(EN)


def test_dain_cosyvoice_clone_is_503_when_unconfigured_and_never_falls_back(service, tmp_path, monkeypatch):
    monkeypatch.delenv("DAIN_CLONE_BACKEND", raising=False)
    monkeypatch.setattr(service, "cosy_available", lambda *a, **k: False)
    monkeypatch.setattr(service, "qwen_tts_available", lambda: True)
    worker = _tts_worker(service, tmp_path, None)
    with _Server(service, worker) as srv:
        status, _headers, raw = _post_tts(srv.base, {
            "script": "\uC548\uB155\uD558\uC138\uC694. \uB2E4\uC778\uC785\uB2C8\uB2E4.", "preset": "dain"
        })
    assert status == 503
    assert "CosyVoice 3 clone engine" in raw.decode("utf-8", "replace")


# --- library: finished videos kept for 30 days, listed newest first, loadable by id --------------------------------------------
def test_finished_videos_are_kept_in_the_library_with_their_labels(service, tmp_path):
    calls = []
    worker = _worker(service, tmp_path, _fake_runner(calls))
    with _Server(service, worker) as srv:
        status, ans = _post_job(srv.base, [("image", "a.webp", "image/webp", _image()), ("audio", "v.wav", "audio/wav", b"RIFF" + b"\x00" * 512)],
                                {"script": "hello there", "anchor_label": "Dain front", "voice_label": "Dain"})
        assert status == 200
        assert _wait(srv.base, ans["id"])["status"] == "succeeded"
        _lib_items(srv)  # the job is marked finished a moment before its library copy exists
        status, listing = _json_request(srv.base + "/library")
        assert status == 200 and listing["days"] == 30
        item = listing["items"][0]
        assert item["id"] == ans["id"] and item["anchor"] == "Dain front" and item["voice"] == "Dain" and item["script"] == "hello there"
        status, headers, data = _request(srv.base + "/library/" + ans["id"])
        assert status == 200 and headers.get("Content-Type") == "video/mp4" and data == FAKE_MP4
        assert _request(srv.base + "/library/" + "0" * 32)[0] == 404
        assert _request(srv.base + "/library/../jobs")[0] == 404


def test_library_drops_videos_older_than_the_keep_period(service, tmp_path, monkeypatch):
    worker = _worker(service, tmp_path, _fake_runner([]))
    with _Server(service, worker) as srv:
        status, ans = _post_job(srv.base, [("image", "a.webp", "image/webp", _image()), ("audio", "v.wav", "audio/wav", b"RIFF" + b"\x00" * 512)])
        assert _wait(srv.base, ans["id"])["status"] == "succeeded"
        assert len(_lib_items(srv)) == 1
        meta = tmp_path / "jobs" / "library" / (ans["id"] + ".json")
        info = json.loads(meta.read_text(encoding="utf-8"))
        info["finished"] = time.time() - 31 * 86400
        meta.write_text(json.dumps(info), encoding="utf-8")
        assert _json_request(srv.base + "/library")[1]["items"] == []
        assert not (tmp_path / "jobs" / "library" / (ans["id"] + ".mp4")).exists()


def test_library_needs_the_token_when_one_is_set(service, tmp_path):
    worker = _worker(service, tmp_path, _fake_runner([]), token="lib-token")
    with _Server(service, worker) as srv:
        assert _request(srv.base + "/library")[0] == 401
        assert _request(srv.base + "/library", headers={"X-Local-Token": "lib-token"})[0] == 200


def test_run_demo_relays_the_library_but_not_its_output_suffix(service, tmp_path):
    ns = _load_run_demo(tmp_path)
    worker = _worker(service, tmp_path, _fake_runner([]), token="relay-token")
    worker_srv = service.make_server(worker, "127.0.0.1", 0)
    threading.Thread(target=worker_srv.serve_forever, daemon=True).start()
    ns["MUSETALK_URL"] = "http://127.0.0.1:%d" % worker_srv.server_address[1]
    ns["MUSETALK_TOKEN"] = "relay-token"
    site_server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(ns["H"], directory=str(SITE)))
    threading.Thread(target=site_server.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d" % site_server.server_address[1]
    try:
        status, _hdrs, raw = _request(base + "/__musetalk/library")
        assert status == 200 and json.loads(raw)["items"] == []
        assert _request(base + "/__musetalk/library/" + "0" * 32)[0] == 404
        assert _request(base + "/__musetalk/library/" + "0" * 32 + "/output")[0] == 404
    finally:
        site_server.shutdown()
        site_server.server_close()
        worker_srv.shutdown()
        worker_srv.server_close()


@pytest.mark.parametrize("path", [KO, EN], ids=["ko", "en"])
def test_video_page_lists_the_kept_videos_by_date(path):
    html = path.read_text(encoding="utf-8")
    for marker in ("/__musetalk/library", "mtl-histlist", "function histLoad(){", "fd.append('anchor_label'", "fd.append('voice_label'", "histDay("):
        assert marker in html, marker


def test_other_clone_voices_use_their_own_reference_and_cache(service, tmp_path, monkeypatch):
    monkeypatch.delenv("DAIN_CLONE_BACKEND", raising=False)
    monkeypatch.setenv("COSYVOICE_VOICES_DIR", str(tmp_path / "voices"))
    for vid in ("dain", "dana"):
        d = tmp_path / "voices" / vid
        d.mkdir(parents=True)
        (d / "reference_cosy.wav").write_bytes(b"RIFF" + vid.encode() * 8)
        (d / "reference_cosy.txt").write_text("ref", encoding="utf-8")
    w = _tts_worker(service, tmp_path, None)
    keys = {v: w._clone_cache_key("cosyvoice3", "same text", v) for v in ("dain", "dana")}
    assert keys["dain"] != keys["dana"]
    assert service._cosy_reference("dana").parent.name == "dana"
    monkeypatch.setattr(service, "cosy_available", lambda voice="dain": voice == "dain")
    with _Server(service, w) as srv:
        status, _h, raw = _post_tts(srv.base, {"script": "hello there", "preset": "dana"})
    assert status == 503 and "dana" in raw.decode("utf-8", "replace")


def test_seorin_uses_its_own_private_reference_and_never_falls_back_to_seoa(service, tmp_path, monkeypatch):
    """Seorin has its own private reference folder (voices/seorin/reference_cosy.wav + .txt), never Seoa's."""
    monkeypatch.delenv("DAIN_CLONE_BACKEND", raising=False)
    monkeypatch.setenv("COSYVOICE_VOICES_DIR", str(tmp_path / "voices"))
    monkeypatch.setattr(service, "_cosy_python", lambda: tmp_path / "python.exe")
    monkeypatch.setattr(service, "COSY_WORKER_SCRIPT", tmp_path / "worker.py")
    monkeypatch.setattr(service, "_cosy_model", lambda: tmp_path / "model")
    (tmp_path / "python.exe").write_bytes(b"x")
    (tmp_path / "worker.py").write_bytes(b"x")
    (tmp_path / "model").mkdir()
    d = tmp_path / "voices" / "seorin"
    d.mkdir(parents=True)
    (d / "reference_cosy.wav").write_bytes(b"RIFF" + b"seorin" * 8)
    assert service._cosy_reference("seorin").parent.name == "seorin"
    # the transcript (.txt) beside the wav is required: without it the voice is not ready
    assert service.cosy_available("seorin") is False
    w = _tts_worker(service, tmp_path, None)
    with _Server(service, w) as srv:
        status, _h, raw = _post_tts(srv.base, {"script": "안녕하세요. 서린입니다.", "preset": "seorin"})
    assert status == 503 and "seorin" in raw.decode("utf-8", "replace")
    (d / "reference_cosy.txt").write_text("안녕하세요. 서린입니다.", encoding="utf-8")
    assert service.cosy_available("seorin") is True
    assert service.cosy_available("seoa") is False          # seorin never borrows another voice's reference
    seoa = tmp_path / "voices" / "seoa"
    seoa.mkdir()
    (seoa / "reference_cosy.wav").write_bytes(b"RIFF" + b"seoa" * 8)
    (seoa / "reference_cosy.txt").write_text("seoa ref", encoding="utf-8")
    assert w._clone_cache_key("cosyvoice3", "same text", "seorin") != w._clone_cache_key("cosyvoice3", "same text", "seoa")
    # the three Seorin cards (OTS / standing / full-body weather) point at the seorin preset only
    cards = {x["id"]: x for x in _manifest()}
    assert [cards[i]["voice"] for i in ("seorin_ots", "seorin_stand", "seorin_full")] == ["seorin", "seorin", "seorin"]
    assert all(x["voice"] != "seorin" for x in cards.values() if x["id"] not in ("seorin_ots", "seorin_stand", "seorin_full"))


def test_voice_preview_is_made_once_per_voice_and_kept_apart_from_the_pruned_cache(service, tmp_path, monkeypatch):
    monkeypatch.delenv("DAIN_CLONE_BACKEND", raising=False)
    monkeypatch.setenv("COSYVOICE_VOICES_DIR", str(tmp_path / "voices"))
    d = tmp_path / "voices" / "dana"
    d.mkdir(parents=True)
    (d / "reference_cosy.wav").write_bytes(b"RIFF" + b"dana" * 8)
    (d / "reference_cosy.txt").write_text("ref", encoding="utf-8")
    monkeypatch.setattr(service, "cosy_available", lambda *a, **k: True)
    w = _tts_worker(service, tmp_path, None)
    calls = []
    fake = b"\xff\xfb" + b"p" * 4096
    monkeypatch.setattr(w, "_tts_cosy_clone", lambda script, voice="dain": calls.append((script, voice)) or fake)
    with _Server(service, w) as srv:
        for _ in range(2):
            status, _h, raw = _post_tts(srv.base, {"script": service.PREVIEW_SCRIPT, "preset": "dana"})
            assert status == 200 and raw == fake
        assert calls == [(service.PREVIEW_SCRIPT, "dana")]          # the second click is answered from the saved preview
        saved = list(w.jobs_dir.glob("voice_previews/dana_*.mp3"))
        assert len(saved) == 1
        for f in (w.jobs_dir / "tts_cache").glob("*.mp3"):          # the 40-file cache pruning never reaches the preview
            f.unlink()
        status, _h, raw = _post_tts(srv.base, {"script": service.PREVIEW_SCRIPT, "preset": "dana"})
        assert status == 200 and raw == fake and len(calls) == 1
        status, _h, raw = _post_tts(srv.base, {"script": "another sentence", "preset": "dana"})
        assert status == 200 and len(calls) == 2                    # other sentences still go to the engine
    for path in (KO, EN):
        html = path.read_text(encoding="utf-8")
        assert "fd.append('script','\\uC548\\uB155\\uD558\\uC138\\uC694. \\uC624\\uB298\\uB3C4 \\uC88B\\uC740 \\uD558\\uB8E8 \\uBCF4\\uB0B4\\uC138\\uC694.')" in html
        assert service.PREVIEW_SCRIPT == "안녕하세요. 오늘도 좋은 하루 보내세요."


def test_seorin_clone_synthesis_uses_the_seorin_voice_id_and_caches_its_preview(service, tmp_path, monkeypatch):
    """preset=seorin goes to the CosyVoice worker as voice 'seorin' (not 'seoa'/'dain') and its preview is cached."""
    monkeypatch.delenv("DAIN_CLONE_BACKEND", raising=False)
    monkeypatch.setenv("COSYVOICE_VOICES_DIR", str(tmp_path / "voices"))
    d = tmp_path / "voices" / "seorin"
    d.mkdir(parents=True)
    (d / "reference_cosy.wav").write_bytes(b"RIFF" + b"seorin" * 8)
    (d / "reference_cosy.txt").write_text("ref", encoding="utf-8")
    monkeypatch.setattr(service, "cosy_available", lambda voice="dain": True)
    w = _tts_worker(service, tmp_path, None)
    calls = []
    fake = b"\xff\xfb" + b"s" * 4096
    monkeypatch.setattr(w, "_tts_cosy_clone", lambda script, voice="dain": calls.append((script, voice)) or fake)
    with _Server(service, w) as srv:
        for _ in range(2):
            status, _h, raw = _post_tts(srv.base, {"script": service.PREVIEW_SCRIPT, "preset": "seorin"})
            assert status == 200 and raw == fake
        assert calls == [(service.PREVIEW_SCRIPT, "seorin")]
        assert len(list(w.jobs_dir.glob("voice_previews/seorin_*.mp3"))) == 1
        status, _h, raw = _post_tts(srv.base, {"script": "서린입니다. 오늘 날씨입니다.", "preset": "seorin"})
        assert status == 200 and len(calls) == 2 and calls[-1][1] == "seorin"


def test_result_shows_the_subtitles_as_a_list_that_follows_the_video(service):
    for path in (KO, EN):
        html = path.read_text(encoding="utf-8")
        assert 'id="mtl-cues" hidden' in html and 'id="mtl-cuelist"' in html
        assert "function cuesRender(srt)" in html and "addEventListener('timeupdate'" in html
        assert "outSrt=c.srt||''; $('mtl-srtdl').hidden=!outSrt; cuesRender(outSrt);" in html     # kept list and 'recent' list
        assert "outSrt=pair[1]; $('mtl-srtdl').hidden=!outSrt; cuesRender(outSrt);" in html        # a video just finished
        assert "cuesRender('');" in html                                                            # cleared when a new job starts
        assert 'id="mtl-cuebtn"' in html and 'id="mtl-cap" hidden' in html                          # a button shows the caption bar under the video and the list
        assert "function cuesApply()" in html and "cap.textContent=tx" in html
        assert 'id="mtl-histbtn"' in html and "hb.onclick=function(){" in html                      # the Load button sits in the result header
        assert html.index('id="mtl-histbtn"') < html.index('id="mtl-out"') < html.index('id="mtl-cap"')


def test_subtitle_checkbox_is_on_by_default_and_announcers_point_to_their_own_voices(service):
    for path in (KO, EN):
        assert '<input type="checkbox" id="mtl-srt" checked>' in path.read_text(encoding="utf-8")
    root = KO.parent.parent / "assets" / "announcers"
    ann = json.loads((root / "announcers.json").read_text(encoding="utf-8"))["items"]
    voices = {p["id"] for p in json.loads((root / "voices.json").read_text(encoding="utf-8"))["presets"]}
    by_id = {a["id"]: a for a in ann}
    for aid, vid in (("cg12", "hayeon"), ("cg12_front", "hayeon"), ("cg14", "yurim"), ("cg14_front", "yurim"),
                     ("cg13_front", "dana"), ("cg17_front", "dain"), ("cg10_front", "yujin"), ("seoa_3d", "seoa"), ("doyun", "doyun"),
                     ("seorin_ots", "seorin"), ("seorin_stand", "seorin"), ("seorin_full", "seorin")):
        assert by_id[aid]["voice"] == vid
    assert all(a["voice"] in voices for a in ann if a.get("voice"))


def test_video_page_starts_clean_after_a_reload_but_keeps_what_another_menu_visit_keeps(service):
    for path in (KO, EN):
        html = path.read_text(encoding="utf-8")
        reset = html.index('id="mtl-reload-reset"')
        assert reset < html.index('id="mtl-draft-js"')                      # runs before anything restores the draft
        block = html[reset:html.index("</script>", reset)]
        assert "n.type==='reload'" in block                                  # only a reload, never a visit from another menu
        for key in ("ais_lipsync_draft", "ais_vid_sel_v1", "ais_vid_script_v1"):
            assert "removeItem('%s')" % key in block
        assert "live('ais_vid_job_v1',3600000)||live('ais_vid_run_v1',600000)" in block   # a video still being made is kept
        assert "clipAll().then(function(l){if(l.length&&!busy&&!vjGet())clipPick(l)})" not in html   # an earlier result is never put back by itself
        assert "lb.textContent=T('불러오기','Load')" in html                  # each kept video has a visible Load label


def test_video_page_keeps_the_chosen_announcer_and_voice_after_another_menu(service):
    for path in (KO, EN):
        html = path.read_text(encoding="utf-8")
        assert "SELK='ais_vid_sel_v1'" in html
        assert "pickAnn(_it,true)" in html                       # restored even while a video is being made
        assert "function pickAnn(it,restore){\n  mmsg('');" in html
        assert "if(!restore && it.voice" in html                # the restored card must not overwrite the saved voice
        assert "function setVoice(id){ voiceId=id; selSave({voice:id}); voicePane(); busyNote(); }" in html
        assert "q.vopen=!!o" in html and "_v.vopen" in html      # the open voice list (with its preview buttons) comes back too


def test_video_page_choices_stay_open_while_a_video_is_being_made(service):
    for path in (KO, EN):
        html = path.read_text(encoding="utf-8")
        for locked in ("if(!busy)tab(", "if(!busy)aTab(", "if(busy&&!restore) return;", "if(busy)return; setVoice(", "if(!busy) setVoice(",
                       "if(busy)return; vFilter=", "if(busy)return; curFilter=", "if(busy)return; sel=null;", "if(busy)return; $('mtl-audio')"):
            assert locked not in html, locked
        assert "function pickLib(x){\n  if(busy) return;" not in html
        assert "function busyNote()" in html and "busyNote();" in html
        assert "$('mtl-go').disabled=true; setState(" in html     # the make button itself stays locked while a job runs


# --- subtitles: a video and its SRT are made, kept, listed and dropped as one pair ------------------------------------------
def _srt_cues(text):
    cues = []
    for block in text.strip().split("\n\n"):
        lines = block.split("\n")
        a, b = lines[1].split(" --> ")
        def sec(t):
            h, m, rest = t.split(":")
            sec_, ms = rest.split(",")
            return int(h) * 3600 + int(m) * 60 + int(sec_) + int(ms) / 1000.0
        cues.append((int(lines[0]), sec(a), sec(b), "\n".join(lines[2:])))
    return cues


def test_build_srt_times_the_sentences_without_gaps_or_overlap(service):
    script = "안녕하세요. 오늘은 새로운 소식을 차분하게 전해 드리겠습니다, 끝까지 함께해 주세요, 그리고 이어서 둘째 소식도 살펴보겠습니다. 감사합니다."
    cues = _srt_cues(service.build_srt(script, 12.5))
    assert len(cues) >= 4 and [c[0] for c in cues] == list(range(1, len(cues) + 1))
    assert cues[0][1] == 0.0 and abs(cues[-1][2] - 12.5) < 0.002
    for prev, nxt in zip(cues, cues[1:]):
        assert abs(prev[2] - nxt[1]) < 0.002 and prev[1] < prev[2]
    assert all(len(c[3].replace("\n", " ")) <= service.SRT_MAX_CUE_CHARS for c in cues)
    assert "안녕하세요." in cues[0][3]
    assert service.build_srt("", 5) == "" and service.build_srt("안녕하세요.", 0) == ""


def _lib_items(srv):
    """The library list once the finished job has been copied into it (the job is marked finished a moment before)."""
    deadline = time.time() + 5
    items = []
    while time.time() < deadline:
        items = _json_request(srv.base + "/library")[1].get("items", [])
        if items:
            break
        time.sleep(0.02)
    return items


def _srt_job(srv, fields):
    return _post_job(srv.base, [("image", "a.webp", "image/webp", _image()), ("audio", "v.wav", "audio/wav", b"RIFF" + b"\x00" * 512)], fields)


def test_job_with_srt_keeps_video_and_subtitles_as_a_pair(service, tmp_path):
    worker = _worker(service, tmp_path, _fake_runner([]))
    worker._media_seconds = lambda path: 7.0
    with _Server(service, worker) as srv:
        status, ans = _srt_job(srv, {"script": "안녕하세요. 오늘의 소식입니다.", "srt": "1"})
        assert status == 200
        job = _wait(srv.base, ans["id"])
        assert job["status"] == "succeeded" and job["srt"] is True
        status, headers, raw = _request(srv.base + "/jobs/" + ans["id"] + "/subtitles")
        assert status == 200 and headers.get("Content-Type", "").startswith("text/plain")
        cues = _srt_cues(raw.decode("utf-8"))
        assert abs(cues[-1][2] - 7.0) < 0.002
        item = _lib_items(srv)[0]
        assert item["id"] == ans["id"] and item["srt"] is True
        status, _h, kept = _request(srv.base + "/library/" + ans["id"] + "/subtitles")
        assert status == 200 and kept == raw
        lib = tmp_path / "jobs" / "library"
        assert (lib / (ans["id"] + ".mp4")).is_file() and (lib / (ans["id"] + ".srt")).is_file() and (lib / (ans["id"] + ".json")).is_file()
        # one half of the pair gone -> the item is not listed (never a video that claims a subtitle file it does not have)
        (lib / (ans["id"] + ".srt")).unlink()
        assert _json_request(srv.base + "/library")[1]["items"] == []
        assert _request(srv.base + "/library/" + ans["id"] + "/subtitles")[0] == 404


def test_pair_leaves_the_library_together_and_orphans_are_cleaned(service, tmp_path):
    worker = _worker(service, tmp_path, _fake_runner([]))
    worker._media_seconds = lambda path: 7.0
    with _Server(service, worker) as srv:
        status, ans = _srt_job(srv, {"script": "안녕하세요. 오늘의 소식입니다.", "srt": "1"})
        assert _wait(srv.base, ans["id"])["status"] == "succeeded"
        _lib_items(srv)
        lib = tmp_path / "jobs" / "library"
        stray = lib / ("f" * 32 + ".mp4.part")
        stray.write_bytes(b"x")
        old = time.time() - 7200
        os.utime(stray, (old, old))
        meta = lib / (ans["id"] + ".json")
        info = json.loads(meta.read_text(encoding="utf-8"))
        info["finished"] = time.time() - 31 * 86400
        meta.write_text(json.dumps(info), encoding="utf-8")
        assert _json_request(srv.base + "/library")[1]["items"] == []
        assert list(lib.iterdir()) == []      # video, subtitles, record and the stray half-written file are all gone


def test_srt_that_cannot_be_timed_fails_the_job_instead_of_leaving_half_a_pair(service, tmp_path):
    worker = _worker(service, tmp_path, _fake_runner([]))
    worker._media_seconds = lambda path: 0.0
    with _Server(service, worker) as srv:
        status, ans = _srt_job(srv, {"script": "안녕하세요.", "srt": "1"})
        job = _wait(srv.base, ans["id"])
        assert job["status"] == "failed"
        assert _json_request(srv.base + "/library")[1]["items"] == []


def test_job_without_srt_has_no_subtitles(service, tmp_path):
    worker = _worker(service, tmp_path, _fake_runner([]))
    with _Server(service, worker) as srv:
        status, ans = _srt_job(srv, {"script": "안녕하세요."})
        job = _wait(srv.base, ans["id"])
        assert job["status"] == "succeeded" and job["srt"] is False
        assert _request(srv.base + "/jobs/" + ans["id"] + "/subtitles")[0] == 404
        assert _lib_items(srv)[0]["srt"] is False
        # an SRT needs a script: audio-only requests silently make no subtitles
        status, ans2 = _srt_job(srv, {"srt": "1"})
        assert _wait(srv.base, ans2["id"])["srt"] is False


@pytest.mark.parametrize("path", [KO, EN], ids=["ko", "en"])
def test_video_page_offers_the_subtitle_pair(path):
    html = path.read_text(encoding="utf-8")
    for marker in ('id="mtl-srt"', 'id="mtl-srtdl"', "fd.append('srt','1')", "/subtitles'", "withSrt", "clipPut(id,bl,outSrt)", "srt:pair[1]", "_s.disabled=!tts"):
        assert marker in html, marker

# --- video studio UX polish (2026-12-29): clean portraits, grouped 2-column cards, instant thumbnails, 16:9 selected preview, fox hidden ---

@pytest.mark.parametrize("path,lang", [(KO, "ko"), (EN, "en")], ids=["ko", "en"])
def test_pages_group_announcer_cards_in_two_large_columns_with_clean_portraits_and_a_crisp_selected_card(path, lang):
    s = path.read_text(encoding="utf-8")
    css = s[s.index('<style id="mtl-css">'):s.index("</style>", s.index('<style id="mtl-css">'))]
    css3 = s[s.index('<style id="mtl-3col">'):s.index("</style>", s.index('<style id="mtl-3col">'))]
    script = s[s.index('<script id="mtl-js">'):s.index("</script>", s.index('<script id="mtl-js">'))]
    # larger two-column preset grid (was auto-fill 104-150px narrow columns)
    assert "#lipsync .mtl-ann{display:grid;grid-template-columns:repeat(2,minmax(0,1fr))" in css
    assert "#lipsync #mtl-c1 .mtl-ann{grid-template-columns:repeat(2,minmax(0,1fr))" in css3
    # the green "루프 영상" pill no longer covers every portrait head: loop cards carry a tiny inline play dot beside the name
    assert ".mtl-badge.loop" not in s
    assert "mtl-loopdot" in css and "dot.className='mtl-loopdot'" in script and "dot.textContent='▶'" in script
    assert "bd.className='mtl-badge'" not in script and "bd.textContent=loop?" not in script
    # the verified gesture badge logic and the still-photo tag stay
    assert "gb.className='mtl-badge'" in script and "gb.textContent=T('제스처 5','Gesture 5')" in script
    assert "st.className='mtl-stilltag'" in script
    # three labelled groups: 정면(데스크) / OTS · 스탠딩 / 전신 날씨 (full-body only when the manifest has *_full cards, so it works before and after the full-body PR)
    assert "function annGroup(id){" in script
    assert "if(/_full$/.test(id||'')) return 'full';" in script
    assert "if(/_(ots|stand)$/.test(id||'')) return 'side';" in script
    assert "T('전신 날씨','Full-body weather')" in script and "T('OTS · 스탠딩','OTS · Standing')" in script and "T('정면(데스크)','Front desk')" in script
    assert "['front','side','full'].forEach(function(g){" in script and "var list=groups[g]; if(!list.length) return;" in script
    assert "h.className='mtl-aghead'" in script
    # inside 정면(데스크) the card name drops the redundant "정면" suffix; other groups keep their full manifest name
    assert r"if(annGroup(it.id)==='front') n=n.replace(/\s+(정면|Front)$/,'');" in script
    # unmistakable selected card: purple border, 3px violet ring + glow and a check badge
    assert '#lipsync .mtl-annc[aria-pressed="true"]{border-color:var(--violet);' in css
    assert "box-shadow:0 0 0 3px color-mix(in srgb,var(--violet) 38%,transparent)" in css
    assert r'#lipsync .mtl-annc[aria-pressed="true"]::after{content:"\2713"' in css
    # selecting no longer rebuilds/refetches the grid: it only flips aria-pressed on the cards
    assert "function annSel(){" in script and "libPane(); annSel(); busyNote();" in script


@pytest.mark.parametrize("path,lang", [(KO, "ko"), (EN, "en")], ids=["ko", "en"])
def test_pages_fetch_all_announcer_thumbs_in_parallel_once_and_show_a_skeleton(path, lang):
    s = path.read_text(encoding="utf-8")
    css = s[s.index('<style id="mtl-css">'):s.index("</style>", s.index('<style id="mtl-css">'))]
    script = s[s.index('<script id="mtl-js">'):s.index("</script>", s.index('<script id="mtl-js">'))]
    # one shared cache per thumbnail URL: fetched in parallel as soon as announcers.json arrives, decoded once, reused on every later render
    assert "var THUMBS={};" in script and "function thumbUrl(it){" in script
    assert "if(THUMBS[tp]) return THUMBS[tp];" in script and "URL.createObjectURL(bl);" in script
    assert "ANNS.forEach(function(it){thumbUrl(it)}); annPane();" in script
    # every card image loads eagerly (no loading="lazy" delay) and fades in over a lightweight skeleton shimmer
    assert "var im=document.createElement('img'); im.alt=''; im.decoding='async'; im.loading='eager';" in script
    assert "#lipsync .mtl-annimg:not(.is-ready){" in css and "@keyframes mtlShim{" in css
    assert "im.onload=function(){ box.classList.add('is-ready'); };" in script


@pytest.mark.parametrize("path,lang", [(KO, "ko"), (EN, "en")], ids=["ko", "en"])
def test_pages_show_a_16_by_9_selected_announcer_preview_until_a_generated_video_replaces_it(path, lang):
    s = path.read_text(encoding="utf-8")
    section = s[s.index('<section id="lipsync"'):s.index("</section>", s.index('<section id="lipsync"'))]
    css = s[s.index('<style id="mtl-3col">'):s.index("</style>", s.index('<style id="mtl-3col">'))]
    script = s[s.index('<script id="mtl-js">'):s.index("</script>", s.index('<script id="mtl-js">'))]
    # the result panel carries a 16:9 preview block between #mtl-cap and the empty placeholder, hidden until an announcer is picked
    for marker in ('id="mtl-anpv"', 'id="mtl-anpv-v"', 'id="mtl-anpv-i"', 'id="mtl-anpv-name"', 'id="mtl-anpv-kind"', 'id="mtl-anpv-cap"', 'class="mtl-anpv-box"'):
        assert marker in section, marker
    assert section.index('id="mtl-out"') < section.index('id="mtl-cap"') < section.index('id="mtl-anpv"') < section.index('class="mtl-empty"')
    cap = "선택된 아나운서 미리보기 · 영상 생성 시 여기에 표시됩니다" if lang == "ko" else "Selected announcer preview · the generated video will appear here"
    assert cap in section
    assert "#lipsync .mtl-anpv-box{position:relative;width:100%;aspect-ratio:16/9;" in css
    # a shown generated video no longer hides the preview by itself: the result card's data-view attribute decides
    assert "#lipsync #mtl-out:not([hidden])~#mtl-anpv" not in css
    assert '#lipsync #mtl-c3[data-view="model"] #mtl-out,' in css and '#lipsync #mtl-c3[data-view="video"] #mtl-anpv{display:none!important}' in css
    assert '#lipsync #mtl-c3[data-view="model"] #mtl-anpv:not([hidden])~.mtl-empty{display:none}' in css
    assert '#lipsync #mtl-c3[data-view="video"] #mtl-out:not([hidden])~.mtl-empty{display:none}' in css
    # setSel feeds the preview the same blob URL (loop video or still), names it and shows the block; clear hides it again
    assert "$('mtl-anpv-name').textContent=label||name;" in script
    assert "av.src=u; try{av.currentTime=0;" in script and "ai.src=u;" in script and "ap.hidden=false;" in script
    assert "if(ap){ ap.hidden=true;" in script


@pytest.mark.parametrize("path,lang", [(KO, "ko"), (EN, "en")], ids=["ko", "en"])
def test_pages_switch_between_model_preview_and_generated_video_with_two_pills_keeping_the_video(path, lang):
    s = path.read_text(encoding="utf-8")
    section = s[s.index('<section id="lipsync"'):s.index("</section>", s.index('<section id="lipsync"'))]
    css = s[s.index('<style id="mtl-3col">'):s.index("</style>", s.index('<style id="mtl-3col">'))]
    script = s[s.index('<script id="mtl-js">'):s.index("</script>", s.index('<script id="mtl-js">'))]
    # the 2-pill toggle sits at the top of the right-side result area, right after its heading and above the list/video
    assert 'id="mtl-c3" data-view="model"' in section
    assert section.index('id="mtl-histbtn"') < section.index('id="mtl-view"') < section.index('id="mtl-hist"') < section.index('id="mtl-out"')
    assert 'id="mtl-view" class="mtl-view" role="group"' in section
    assert 'id="mtl-view-model"' in section and 'aria-pressed="true"' in section and 'aria-controls="mtl-anpv"' in section
    assert 'id="mtl-view-video"' in section and 'aria-controls="mtl-out" disabled' in section
    model_lab = "모델 미리보기" if lang == "ko" else "Model preview"
    video_lab = "완성 영상" if lang == "ko" else "Generated video"
    assert '>%s</button>' % model_lab in section and '>%s<span class="mtl-view-badge"' % video_lab in section
    # the generated-video pill starts disabled with a hidden badge; JS enables and badges it once a video is loaded
    assert 'id="mtl-view-badge"' in section and 'hidden>1</span>' in section
    assert '#lipsync .mtl-view-pill[aria-pressed="true"]{background:var(--violet);' in css
    assert '#lipsync .mtl-view-pill:disabled{opacity:.45;cursor:not-allowed}' in css
    assert '#lipsync .mtl-view-badge[hidden]{display:none}' in css
    assert '#lipsync #mtl-c3[data-view="model"] #mtl-actions,' in css and '#lipsync #mtl-c3[data-view="model"] #mtl-cues{display:none!important}' in css
    # a generated video is loaded (finished job or history/library): switch to 완성 영상
    assert "function hasOut(){ return !!(outUrl&&outBlob); }" in script
    assert "function showView(v){ resView=(v==='video'&&hasOut())?'video':'model'; syncView(); }" in script
    assert "$('mtl-actions').hidden=false; setState(T('완료','Done'));\n  showView('video');" in script          # clipShow
    assert "$('mtl-actions').hidden=false; busy=false; $('mtl-go').disabled=false;\n    showView('video');" in script   # finish
    # clicking any announcer card switches to 모델 미리보기 at once and pauses the video without clearing it
    assert "showView('model');\n  var useLoop=!!it.loop;" in script                                            # pickAnn
    assert "ap.hidden=false; }\n  showView('model');" in script                                             # setSel (also covers library / upload)
    assert "if(bm) bm.onclick=function(){ showView('model'); };" in script
    assert "if(bv) bv.onclick=function(){ if(!bv.disabled) showView('video'); };" in script
    # the toggle only pauses/hides: it never clears v.src, v.hidden or outUrl, so one click brings the video back intact
    assert "if(resView==='video'){ if(av){ try{av.pause()}catch(_e){} } }" in script
    assert "else { if(ov){ try{ov.pause()}catch(_e){} }" in script
    assert "if(bv){ bv.disabled=!has; bv.setAttribute('aria-pressed',resView==='video'?'true':'false'); }" in script
    assert "if(bd) bd.hidden=!has;" in script
    sync_body = script[script.index("function syncView(){"):script.index("function fmtSize")]
    for untouched in ("outUrl=", "outBlob=", ".hidden=true", ".hidden=false", "removeAttribute('src')", ".load()"):
        assert untouched not in sync_body, untouched
    # while a new job is being made the earlier result stays loaded (only the view moves to the preview)
    assert "function startJob(){\n  busy=true; mmsg(''); $('mtl-go').disabled=true; showView('model'); cuesRender('');" in script
    assert "busy=true; mmsg(''); $('mtl-go').disabled=true; showView('model');\n    setState(T('음성 만드는 중…','Making voice…'));" in script
    # clearing the picked announcer shows the loaded video if there is one, otherwise the empty placeholder
    assert "showView(hasOut()?'video':'model');" in script
    # the initial sync runs with the page wiring, so the video pill/badge state is right before the first click
    assert "syncView();\nhistLoad();" in script
