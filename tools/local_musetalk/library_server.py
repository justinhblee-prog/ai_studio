"""Read-only library server for the finished lip-sync videos (list + download ONLY).

Why: the publishing assistant (a cloud AI) cannot reach this PC. When the user wants to hand it finished videos
without NEXUS, they start THIS server (and, if they choose, a temporary tunnel in front of it). It is deliberately
tiny and separate from the studio servers (4782 / 8902):

  * serves ONLY <root>/musetalk_service/jobs/library: *.mp4, *.srt, *.json of finished jobs (the 30-day pair)
  * GET / HEAD only - no upload, no delete, no make-video, no job, no voice, no reference audio, no other folder
  * every request needs the token (Authorization: Bearer <token> or X-Library-Token); no token = it will not start
  * ids are 32 hex characters; nothing else is ever turned into a path
  * binds to 127.0.0.1 by default; the tunnel (if any) is started by the user, never by this program

Usage (PowerShell; the token is typed by the user and is never printed):
    $env:LIBRARY_SERVER_TOKEN = '<at least 24 random characters>'
    C:\\dev\\seoa_musetalk\\venv\\Scripts\\python.exe tools\\local_musetalk\\library_server.py   # port 8904
Standard library only.
"""
from __future__ import annotations

import argparse
import hmac
import http.server
import json
import os
import re
import sys
import time
from pathlib import Path

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = int(os.environ.get("LIBRARY_SERVER_PORT", "8904"))
DEFAULT_ROOT = os.environ.get("MUSETALK_ROOT", r"C:\dev\seoa_musetalk")
LIBRARY_DAYS = float(os.environ.get("MUSETALK_LIBRARY_DAYS", "30"))
MIN_TOKEN_LEN = 24
ID_RE = re.compile(r"[0-9a-f]{32}")
CHUNK = 1024 * 256
_LIST_FIELDS = ("id", "finished", "bytes", "script", "anchor", "voice", "kind", "srt")


def library_dir(root) -> Path:
    return Path(root) / "musetalk_service" / "jobs" / "library"


def list_items(lib: Path, now=None) -> list[dict]:
    """Only complete, unexpired pairs (mp4 present, and srt present when the record says there is one)."""
    now = time.time() if now is None else now
    items = []
    for meta_file in lib.glob("*.json") if lib.is_dir() else []:
        try:
            info = json.loads(meta_file.read_text(encoding="utf-8"))
        except Exception:
            continue
        jid = str(info.get("id", ""))
        if not ID_RE.fullmatch(jid) or not (lib / (jid + ".mp4")).is_file():
            continue
        if info.get("srt") and not (lib / (jid + ".srt")).is_file():
            continue
        if (info.get("finished") or 0) < now - LIBRARY_DAYS * 86400:
            continue
        item = {k: info.get(k) for k in _LIST_FIELDS}
        item["srt"] = bool(info.get("srt"))
        item["files"] = ["video"] + (["subtitles"] if item["srt"] else [])
        items.append(item)
    return sorted(items, key=lambda i: i.get("finished") or 0, reverse=True)


class Handler(http.server.BaseHTTPRequestHandler):
    server_version = "LibraryReadOnly/1"
    protocol_version = "HTTP/1.1"
    token = ""
    lib: Path = Path(".")

    def log_message(self, fmt, *args):  # never log paths with ids or any header
        sys.stderr.write("%s library %s\n" % (self.log_date_time_string(), fmt % args if args else fmt))

    # ---- responses
    def _send(self, code, body=b"", ctype="application/json", extra=None, head=False):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if not head:
            self.wfile.write(body)

    def _json(self, code, obj, head=False):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), head=head)

    def _authorized(self) -> bool:
        supplied = self.headers.get("X-Library-Token", "")
        auth = self.headers.get("Authorization", "")
        if auth.lower().startswith("bearer "):
            supplied = auth[7:].strip()
        return bool(supplied) and hmac.compare_digest(supplied.encode("utf-8"), self.token.encode("utf-8"))

    def _file(self, path: Path, ctype, head, name):
        if not path.is_file():
            return self._json(404, {"error": "not found"}, head)
        size = path.stat().st_size
        extra = {"Content-Disposition": 'attachment; filename="%s"' % name}
        if head:
            return self._head_only(size, ctype, extra)
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(size))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in extra.items():
            self.send_header(k, v)
        self.end_headers()
        with path.open("rb") as fh:
            while True:
                chunk = fh.read(CHUNK)
                if not chunk:
                    break
                self.wfile.write(chunk)

    def _head_only(self, size, ctype, extra):
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(size))
        for k, v in extra.items():
            self.send_header(k, v)
        self.end_headers()

    # ---- routing: GET / HEAD only
    def _route(self, head):
        if not self._authorized():
            return self._json(401, {"error": "token required"}, head)
        path = self.path.split("?", 1)[0].rstrip("/") or "/"
        if path in ("/", "/health"):
            return self._json(200, {"ok": True, "readonly": True}, head)
        if path == "/library":
            return self._json(200, {"days": LIBRARY_DAYS, "items": list_items(self.lib)}, head)
        m = re.fullmatch(r"/library/([0-9a-f]{32})(?:/(video|subtitles|meta))?", path)
        if not m:
            return self._json(404, {"error": "not found"}, head)
        jid, what = m.group(1), m.group(2) or "video"
        if not any(i["id"] == jid for i in list_items(self.lib)):  # same rule as the list: complete + unexpired
            return self._json(404, {"error": "not found"}, head)
        if what == "video":
            return self._file(self.lib / (jid + ".mp4"), "video/mp4", head, jid + ".mp4")
        if what == "subtitles":
            return self._file(self.lib / (jid + ".srt"), "application/x-subrip; charset=utf-8", head, jid + ".srt")
        item = next(i for i in list_items(self.lib) if i["id"] == jid)
        return self._json(200, item, head)

    def do_GET(self):
        self._route(False)

    def do_HEAD(self):
        self._route(True)

    def _deny(self):
        # The request body is never read, so the connection must not be reused for another request.
        self.close_connection = True
        body = json.dumps({"error": "read-only server"}).encode("utf-8")
        self.send_response(405)
        self.send_header("Allow", "GET, HEAD")
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)

    do_POST = do_PUT = do_DELETE = do_PATCH = do_OPTIONS = _deny


def make_server(root=DEFAULT_ROOT, token="", host=DEFAULT_HOST, port=DEFAULT_PORT):
    token = (token or "").strip()
    if len(token) < MIN_TOKEN_LEN:
        raise SystemExit("A token of at least %d characters is required (LIBRARY_SERVER_TOKEN or --token)." % MIN_TOKEN_LEN)
    handler = type("BoundHandler", (Handler,), {"token": token, "lib": library_dir(root)})
    return http.server.ThreadingHTTPServer((host, port), handler)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--host", default=DEFAULT_HOST)
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    ap.add_argument("--root", default=DEFAULT_ROOT)
    ap.add_argument("--token", default=os.environ.get("LIBRARY_SERVER_TOKEN", ""))
    a = ap.parse_args()
    srv = make_server(a.root, a.token, a.host, a.port)
    print("read-only library server on http://%s:%d (list + download only; token required; folder: %s)"
          % (a.host, a.port, library_dir(a.root)), flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
