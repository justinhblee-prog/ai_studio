"""One-command local demo: engine container (mock provider, Blender render) + the 3D studio page on http://127.0.0.1:4782, already connected.

    python tools/run_demo.py [site_folder]        (default folder: site/)

What it does (local only, nothing public, no paid provider):
  1. makes a random one-time access token IN MEMORY (never written to a file, never printed) and starts the container ``ais-engine-demo`` with it
     on 127.0.0.1:8800 (data in the docker volume ``ais_demo_data``; the older ``ais-engine`` container is stopped, not deleted),
  2. creates the workspace ``ws-demo``,
  3. serves ``site_folder`` on 127.0.0.1:4782 and puts that address, the workspace and the token into every html page as ``window.AIS_LIVE_CONFIG``
     (so the page needs no typing); ``/_blob/<id>`` is answered with assets/ais_api_live.js (the published page loads it that way).
Stop with Ctrl+C (the container keeps running; ``docker rm -f ais-engine-demo`` removes it, the volume stays).
"""
import functools
import http.server
import json
import os
import secrets
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

API, PAGE_PORT, WS = "http://127.0.0.1:8800", 4782, "ws-demo"
PROVIDER = os.environ.get("AIS_DEMO_PROVIDER", "mock").strip().lower()   # mock (default) | local_vton = the PC engine, see tools/local_vton_service.py
EXTRA = []
if PROVIDER == "local_vton":
    EXTRA = ["--add-host", "host.docker.internal:host-gateway",
             "-e", "LOCAL_VTON_BASE_URL=" + os.environ.get("AIS_LOCAL_VTON_URL", "http://host.docker.internal:8900")]
    if os.environ.get("AIS_LOCAL_VTON_TOKEN"):
        EXTRA += ["-e", "LOCAL_VTON_TOKEN=" + os.environ["AIS_LOCAL_VTON_TOKEN"]]
    if os.environ.get("AIS_LOCAL_I23D_URL"):   # picture -> 3D (tools/local_i23d_service.py); without it lane 5 stays on the mock
        EXTRA += ["-e", "LOCAL_I23D_BASE_URL=" + os.environ["AIS_LOCAL_I23D_URL"]]
        if os.environ.get("AIS_LOCAL_I23D_TOKEN"):
            EXTRA += ["-e", "LOCAL_I23D_TOKEN=" + os.environ["AIS_LOCAL_I23D_TOKEN"]]
elif PROVIDER != "mock":
    sys.exit("AIS_DEMO_PROVIDER must be mock or local_vton")
folder = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "site").resolve()
token = secrets.token_urlsafe(24)


def sh(*a, check=True):
    return subprocess.run(list(a), capture_output=True, text=True, check=check)


sh("docker", "stop", "ais-engine", check=False)
sh("docker", "rm", "-f", "ais-engine-demo", check=False)
sh("docker", "run", "-d", "--name", "ais-engine-demo", "-p", "127.0.0.1:8800:8000", "-v", "ais_demo_data:/data",
   "-e", f"PROVIDER_MODE={PROVIDER}", *EXTRA, "-e", f"APP_CORS_ORIGINS=http://localhost:{PAGE_PORT},http://127.0.0.1:{PAGE_PORT}",
   "-e", "RENDER3D_ENABLED=true", "-e", "RENDER3D_DAILY_LIMIT=500", "-e", "RATE_GENERATE_USER_PER_MINUTE=120",
   "-e", f"ASSET_API_TOKENS={token}:demo-user", "-e", f"ASSET_SIGNING_SECRET={secrets.token_urlsafe(32)}",   # signing secret: random, in memory only
   "-e", "PUBLIC_API_BASE_URL=" + API, "ais-engine:main")
for mod in ("app.worker", "app.poll_worker", "app.output_asset_link_worker"):                  # the job workers (try-on dispatch, polling, output links)
    sh("docker", "exec", "-d", "ais-engine-demo", "python", "-m", mod)
for _ in range(60):
    try:
        urllib.request.urlopen(API + "/health", timeout=2).read()
        break
    except Exception:
        time.sleep(1)
else:
    sys.exit("engine did not start: docker logs ais-engine-demo")
req = urllib.request.Request(API + "/v1/workspaces", data=json.dumps({"workspace_id": WS}).encode(), method="POST",
                             headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
try:
    urllib.request.urlopen(req, timeout=10).read()
except Exception as e:                                           # 409 when the workspace already exists in the volume
    if "409" not in str(e):
        raise
DEMO_USER = json.dumps({"user": {"name": "데모", "email": "demo@local"}, "email": "demo@local", "name": "데모", "company": "로컬 시연", "role": "owner", "verified": True})
# the site's own browser-side mock session (localStorage on this localhost origin only) so the workroom opens without a login
CONFIG = ("<script>window.AIS_LIVE_CONFIG=" + json.dumps({"base": API, "workspaceId": WS, "token": token})
          + ";try{if(!localStorage.getItem('ais_session'))localStorage.setItem('ais_session'," + json.dumps(DEMO_USER) + ")}catch(e){}</script>").encode()
LIVE = (Path(__file__).resolve().parent.parent / "site" / "assets" / "ais_api_live.js")

# The site copy names its default library pictures /_blob/<hash>; those files are not in the copy (see site/README.md). AIS_DEMO_IMAGES = the operator's own folder
# ("1. AI Studio": images/library/model-*.png and gen/garments_*/gar_*.png): the default models and garments are then answered with these real pictures (demo only:
# one picture stands in for several default entries of the same kind; a name in the library does not describe the picture).
BLOB_MAP: dict[str, Path] = {}
_IMG_ROOT = os.environ.get("AIS_DEMO_IMAGES", "").strip()
if _IMG_ROOT:
    import re
    _root = Path(_IMG_ROOT)
    _models = sorted(_root.glob("images/library/model-*.png"))
    def _pics(stem):   # one picture per garment (gen/garments_*/single/, cut from the 3 x 3 sheets by tools/split_garment_sheets.py); else the sheets themselves
        return sorted(_root.glob(f"gen/garments_*/single/{stem}.png")) or sorted(_root.glob(f"gen/garments_*/{stem}.png"))
    _kinds = {"tops": _pics("gar_tops_*"), "bottoms": _pics("gar_bottoms_*"), "dress": _pics("gar_dresses_*")}
    _shape = {"tee": "tops", "shirt": "tops", "knit": "tops", "hoodie": "tops", "jacket": "tops", "coat": "tops", "pants": "bottoms", "skirt": "bottoms", "shorts": "bottoms", "dress": "dress"}
    _libjs = (folder / "assets" / "lib.js").read_text(encoding="utf-8", errors="replace") if (folder / "assets" / "lib.js").is_file() else ""
    _n = {"model": 0, "tops": 0, "bottoms": 0, "dress": 0}
    if _models:
        for _m in re.finditer(r"kind:'model'[^\n]*?src:'/_blob/([0-9a-f]{32})'[^\n]*?full:'/_blob/([0-9a-f]{32})'", _libjs):
            _pic = _models[_n["model"] % len(_models)]
            _n["model"] += 1
            BLOB_MAP[_m.group(1)] = BLOB_MAP[_m.group(2)] = _pic
    for _g in re.finditer(r"\['(\w+)','[^']*','[^']*','[^']*','#[0-9a-fA-F]{6}','[^']*','([0-9a-f]{32})'\]", _libjs):
        _k = _shape.get(_g.group(1))
        if _k and _kinds[_k]:
            BLOB_MAP[_g.group(2)] = _kinds[_k][_n[_k] % len(_kinds[_k])]
            _n[_k] += 1
    print(f"library pictures: {len(BLOB_MAP)} default entries answered from {_root} (models {len(_models)}, tops {len(_kinds['tops'])}, bottoms {len(_kinds['bottoms'])}, dresses {len(_kinds['dress'])})", flush=True)


# Local demo only: one GPU (8 GB) cannot hold the try-on engine and the 3D engine at once, so the page asks this server to swap them (AIS_ENGINE_SWITCH=1).
ENGINE_SWITCH = os.environ.get("AIS_ENGINE_SWITCH", "") == "1"
_ENG = {
    "vton": {"port": 8900, "match": "local_vton_service", "dir": os.environ.get("AIS_VTON_DIR", str(Path.home() / "fashn-vton-1.5")),
             "py": None, "script": "local_vton_service.py"},
    "i23d": {"port": 8901, "match": "local_i23d_service", "dir": os.environ.get("AIS_I23D_DIR", r"C:\dev\ais_local\trellis2"),
             "py": None, "script": "local_i23d_service.py"},
}
_eng_lock = __import__("threading").Lock()


def _healthy(port):
    try:
        import urllib.request
        return urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=2).status == 200
    except Exception:
        return False


def switch_engine(which):
    import subprocess, time
    if not ENGINE_SWITCH or which not in _ENG:
        return False, "switch disabled"
    with _eng_lock:
        e, other = _ENG[which], _ENG["i23d" if which == "vton" else "vton"]
        if _healthy(e["port"]) and not _healthy(other["port"]):
            return True, "already running"
        subprocess.run(["powershell", "-NoProfile", "-Command",
                        "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | Where-Object {$_.CommandLine -match '" + other["match"] + "'} | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"],
                       capture_output=True, timeout=30, creationflags=0x08000000)
        time.sleep(3)
        if not _healthy(e["port"]):
            d = Path(e["dir"])
            py = d / ".venv" / "Scripts" / "python.exe"
            if not py.is_file():
                py = d / "venv" / "Scripts" / "python.exe"
            if not py.is_file():
                py = d.parent / "venv" / "Scripts" / "python.exe"
            if not py.is_file():
                return False, "python not found"
            out = open(d / "svc_out.log", "ab")
            err = open(d / "svc_err.log", "ab")
            # CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP. Not DETACHED_PROCESS: a venv python.exe is a launcher that starts the real python,
            # and with no console to inherit that child opens a visible console window.
            subprocess.Popen([str(py), e["script"]], cwd=str(d), stdout=out, stderr=err, stdin=subprocess.DEVNULL,
                             creationflags=0x08000000 | 0x00000200)
        for _ in range(180):
            if _healthy(e["port"]):
                return True, "started"
            time.sleep(2)
        return False, "engine did not become ready"


class H(http.server.SimpleHTTPRequestHandler):
    def translate_path(self, path):
        p = path.split("?")[0]
        if p.startswith("/_blob/"):
            return str(BLOB_MAP.get(p[len("/_blob/"):], LIVE))
        return super().translate_path(path)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def do_GET(self):
        if self.path.startswith("/__engine/"):
            ok, info = (False, "forbidden")
            if self.headers.get("X-Ais-Demo") == "1":
                ok, info = switch_engine(self.path.split("?")[0].split("/")[2])
            body = json.dumps({"ok": ok, "info": info}).encode()
            self.send_response(200 if ok else 503)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        p = self.translate_path(self.path)
        if p.endswith(".html") and Path(p).is_file():
            raw = Path(p).read_bytes()
            i = raw.find(b"<head>")
            raw = raw[:i + 6] + CONFIG + raw[i + 6:] if i >= 0 else CONFIG + raw
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return
        super().do_GET()

    def log_message(self, *a):
        pass


print(f"engine ready: {API}   workspace: {WS}\npage: http://127.0.0.1:{PAGE_PORT}/ko/studio-3d.html   (serving {folder})", flush=True)
http.server.ThreadingHTTPServer(("127.0.0.1", PAGE_PORT), functools.partial(H, directory=str(folder))).serve_forever()
