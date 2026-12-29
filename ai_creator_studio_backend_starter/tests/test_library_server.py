"""Read-only library server (tools/local_musetalk/library_server.py): list + download only, token required."""
from __future__ import annotations

import importlib.util
import json
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "tools" / "local_musetalk" / "library_server.py"
TOKEN = "t" * 32
A = "a" * 32
B = "b" * 32
C = "c" * 32
MP4 = b"\x00\x00\x00\x18ftypmp42" + b"\x01" * 4000


def _load():
    spec = importlib.util.spec_from_file_location("library_server_under_test", SRC)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture()
def srv(tmp_path):
    mod = _load()
    lib = tmp_path / "musetalk_service" / "jobs" / "library"
    lib.mkdir(parents=True)
    now = time.time()

    def add(jid, srt=True, finished=None, with_srt_file=True, with_mp4=True):
        if with_mp4:
            (lib / (jid + ".mp4")).write_bytes(MP4)
        if srt and with_srt_file:
            (lib / (jid + ".srt")).write_text("1\n00:00:00,000 --> 00:00:01,000\n안녕\n", encoding="utf-8")
        (lib / (jid + ".json")).write_text(json.dumps({
            "id": jid, "finished": finished if finished is not None else now, "bytes": len(MP4),
            "script": "hi", "anchor": "cg12", "voice": "hayeon", "kind": "lipsync", "srt": srt}), encoding="utf-8")

    add(A)
    add(B, srt=False, finished=now - 10)
    add(C, srt=True, with_srt_file=False)            # incomplete pair: never listed or served
    (tmp_path / "secret.txt").write_text("nope")
    (lib.parent / "other.mp4").write_bytes(MP4)         # outside the library folder
    server = mod.make_server(root=tmp_path, token=TOKEN, host="127.0.0.1", port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield mod, f"http://127.0.0.1:{server.server_address[1]}", lib
    server.shutdown()
    server.server_close()


def _req(url, method="GET", token=TOKEN, data=None, header="auth"):
    headers = {}
    if token is not None:
        headers["Authorization" if header == "auth" else "X-Library-Token"] = ("Bearer " + token) if header == "auth" else token
    r = urllib.request.Request(url, method=method, headers=headers, data=data)
    try:
        with urllib.request.urlopen(r, timeout=5) as resp:
            return resp.status, resp.read(), dict(resp.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read(), dict(e.headers)


def test_requires_a_token_to_start():
    mod = _load()
    with pytest.raises(SystemExit):
        mod.make_server(root=".", token="", port=0)
    with pytest.raises(SystemExit):
        mod.make_server(root=".", token="short", port=0)


def test_every_route_needs_the_token(srv):
    _m, base, _lib = srv
    for path in ("/health", "/library", f"/library/{A}", f"/library/{A}/subtitles", f"/library/{A}/meta"):
        assert _req(base + path, token=None)[0] == 401
        assert _req(base + path, token="x" * 32)[0] == 401
    assert _req(base + "/library", header="x")[0] == 200   # X-Library-Token works too


def test_list_has_only_complete_pairs_newest_first(srv):
    _m, base, _lib = srv
    code, body, _h = _req(base + "/library")
    assert code == 200
    items = json.loads(body)["items"]
    assert [i["id"] for i in items] == [A, B]
    assert items[0]["files"] == ["video", "subtitles"] and items[1]["files"] == ["video"]
    assert "path" not in json.dumps(items)


def test_download_video_subtitles_and_meta(srv):
    _m, base, _lib = srv
    code, body, headers = _req(base + f"/library/{A}")
    assert (code, body, headers["Content-Type"]) == (200, MP4, "video/mp4")
    assert _req(base + f"/library/{A}", method="HEAD")[0] == 200
    code, body, headers = _req(base + f"/library/{A}/subtitles")
    assert code == 200 and "안녕".encode() in body and "subrip" in headers["Content-Type"]
    assert _req(base + f"/library/{B}/subtitles")[0] == 404   # B has no srt
    assert json.loads(_req(base + f"/library/{A}/meta")[1])["id"] == A
    assert _req(base + f"/library/{C}")[0] == 404             # incomplete pair
    assert _req(base + f"/library/{'d' * 32}")[0] == 404


def test_expired_items_are_not_served(srv):
    mod, base, lib = srv
    old = "e" * 32
    (lib / (old + ".mp4")).write_bytes(MP4)
    (lib / (old + ".json")).write_text(json.dumps({"id": old, "finished": time.time() - 40 * 86400, "srt": False}), encoding="utf-8")
    assert _req(base + f"/library/{old}")[0] == 404


def test_no_path_escape_and_no_other_folders(srv):
    _m, base, _lib = srv
    for path in ("/library/../other.mp4", "/library/..%2Fother.mp4", "/library/%2e%2e/secret.txt", "/secret.txt",
                 "/library/" + "a" * 31, "/library/" + A + "/../" + B, "/jobs", "/tts", "/__musetalk/tts", "/voices"):
        assert _req(base + path)[0] == 404, path


def test_every_write_method_is_refused(srv):
    _m, base, lib = srv
    before = sorted(p.name for p in lib.iterdir())
    for method in ("POST", "PUT", "DELETE", "PATCH", "OPTIONS"):
        assert _req(base + "/library", method=method, data=b"{}" if method != "OPTIONS" else None)[0] == 405, method
        assert _req(base + f"/library/{A}", method=method, data=b"{}" if method != "OPTIONS" else None)[0] == 405, method
    assert sorted(p.name for p in lib.iterdir()) == before   # nothing was written or removed


def test_source_has_no_write_or_generation_code():
    src = SRC.read_text(encoding="utf-8")
    for forbidden in ("write_bytes", "write_text", "unlink(", "os.remove", "shutil", "subprocess", "rmtree",
                      "multipart", "musetalk_service import", "voice_previews", "refs/", "ref_audio"):
        assert forbidden not in src, forbidden
    assert "open(" not in src.replace("path.open(\"rb\")", "")
