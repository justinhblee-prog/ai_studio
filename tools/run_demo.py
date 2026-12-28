"""One-command local demo: engine container (mock provider, Blender render) + the 3D studio page on http://127.0.0.1:4782, already connected.

    python tools/run_demo.py [site_folder]        (default folder: site/)

What it does (local only, nothing public, no paid provider):
  1. makes a random one-time access token IN MEMORY (never written to a file, never printed) and starts the container ``ais-engine-demo`` with it
     on 127.0.0.1:8800 (data in the docker volume ``ais_demo_data``; the older ``ais-engine`` container is stopped, not deleted),
  2. creates the workspace ``ws-demo``,
  3. serves ``site_folder`` on 127.0.0.1:4782 and puts that address, the workspace and the token into every html page as ``window.AIS_LIVE_CONFIG``
     (so the page needs no typing); ``/_blob/<id>`` is answered with assets/ais_api_live.js (the published page loads it that way).
Stop with Ctrl+C (the container keeps running; ``docker rm -f ais-engine-demo`` removes it, the volume stays).

Video Studio lip-sync: ``/__musetalk/*`` is relayed to the MuseTalk worker (tools/local_musetalk/musetalk_service.py on
127.0.0.1:8902, AIS_MUSETALK_URL / AIS_MUSETALK_TOKEN to change) and ``/__engine/musetalk`` starts/stops it like the other PC
engines (AIS_ENGINE_SWITCH=1), so a phone or a tunnel reaches it through this same page.
"""
import functools
import http.server
import json
import os
import re
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

API, PAGE_PORT, WS = "http://127.0.0.1:8800", 4782, "ws-demo"
PROVIDER = os.environ.get("AIS_DEMO_PROVIDER", "mock").strip().lower()   # mock (default) | local_vton = the PC engine, see tools/local_vton_service.py
EXTRA = []
if PROVIDER == "local_vton":
    EXTRA = ["--add-host", "host.docker.internal:host-gateway",
             "-e", "LOCAL_VTON_BASE_URL=" + os.environ.get("AIS_LOCAL_VTON_URL", "http://host.docker.internal:8900")]
    # The engine started below listens with --token (AIS_LOCAL_TOKEN, default demo-local-qwen); the engine container must send the same one.
    _vt = os.environ.get("AIS_LOCAL_VTON_TOKEN") or os.environ.get("AIS_LOCAL_TOKEN", "demo-local-qwen")
    EXTRA += ["-e", "LOCAL_VTON_TOKEN=" + _vt]
    if os.environ.get("AIS_LOCAL_I23D_URL"):   # picture -> 3D (tools/local_i23d_service.py); without it lane 5 stays on the mock
        EXTRA += ["-e", "LOCAL_I23D_BASE_URL=" + os.environ["AIS_LOCAL_I23D_URL"]]
        if os.environ.get("AIS_LOCAL_I23D_TOKEN"):
            EXTRA += ["-e", "LOCAL_I23D_TOKEN=" + os.environ["AIS_LOCAL_I23D_TOKEN"]]
elif PROVIDER != "mock":
    sys.exit("AIS_DEMO_PROVIDER must be mock or local_vton")
folder = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "site").resolve()
token = secrets.token_urlsafe(24)
# MuseTalk lip-sync worker for Video Studio (tools/local_musetalk/musetalk_service.py). The page only talks to /__musetalk/* on this
# server; the relay adds the local token, so the browser (or a tunnel on a phone) never needs the PC's loopback address.
MUSETALK_URL = os.environ.get("AIS_MUSETALK_URL", "http://127.0.0.1:8902").rstrip("/")
MUSETALK_TOKEN = os.environ.get("AIS_MUSETALK_TOKEN") or os.environ.get("AIS_LOCAL_TOKEN", "demo-local-qwen")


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
SRC2FULL: dict = {}
try:
    _lj = (folder / "assets" / "lib.js").read_text(encoding="utf-8", errors="replace")
    for _m in __import__("re").finditer(r"kind:'model'[^\n]*?src:'/_blob/([0-9a-f]{32})'[^\n]*?full:'/_blob/([0-9a-f]{32})'", _lj):
        SRC2FULL[_m.group(1)] = _m.group(2)
except Exception:
    pass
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
    "vton": {"port": 8900, "match": "local_qwen_service|local_vton_service", "dir": os.environ.get("AIS_VTON_DIR", str(Path(__file__).resolve().parent / "local_qwen")),
             "py": os.environ.get("AIS_VTON_PY", r"C:\dev\eval\vton_20261122\venv\Scripts\python.exe"), "script": "local_qwen_service.py",
             "args": ["--host", "0.0.0.0", "--token", os.environ.get("AIS_LOCAL_TOKEN", "demo-local-qwen")]},
    "i23d": {"port": 8901, "match": "local_i23d_service", "dir": os.environ.get("AIS_I23D_DIR", r"C:\dev\ais_local\trellis2"),
             "py": None, "script": "local_i23d_service.py"},
    # Video Studio lip-sync: MuseTalk 1.5 in the seoa_musetalk venv (stdlib worker, port 8902; see tools/local_musetalk/musetalk_service.py)
    "musetalk": {"port": 8902, "match": "musetalk_service", "dir": os.environ.get("AIS_MUSETALK_DIR", str(Path(__file__).resolve().parent / "local_musetalk")),
                 "py": os.environ.get("AIS_MUSETALK_PY", r"C:\dev\seoa_musetalk\venv\Scripts\python.exe"), "script": "musetalk_service.py",
                 "args": ["--host", "127.0.0.1", "--port", "8902", "--token", MUSETALK_TOKEN]},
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
        e = _ENG[which]
        others = [v for k, v in _ENG.items() if k != which]   # the GPU holds one engine at a time: stop every other PC engine
        _stop_lhm()
        if _healthy(e["port"]) and not any(_healthy(o["port"]) for o in others):
            return True, "already running"
        subprocess.run(["powershell", "-NoProfile", "-Command",
                        "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | Where-Object {$_.CommandLine -match '" + "|".join(o["match"] for o in others) + "'} | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"],
                       capture_output=True, timeout=30, creationflags=0x08000000)
        if which in ("i23d", "musetalk"):   # these run beside the Docker (ComfyUI / Qwen) engine: release its models as well
            try:
                import urllib.request
                urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:8188/free", data=b'{"unload_models":true,"free_memory":true}',
                                       headers={"Content-Type": "application/json"}), timeout=10)
            except Exception:
                pass
        time.sleep(3)
        if not _healthy(e["port"]):
            d = Path(e["dir"])
            py = Path(e["py"]) if e.get("py") else d / ".venv" / "Scripts" / "python.exe"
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
            subprocess.Popen([str(py), e["script"]] + list(e.get("args", [])), cwd=str(d), stdout=out, stderr=err, stdin=subprocess.DEVNULL,
                             creationflags=0x08000000 | 0x00000200)
        for _ in range(180):
            if _healthy(e["port"]):
                return True, "started"
            time.sleep(2)
        return False, "engine did not become ready"


# ---- LHM++ realistic human (NON-COMMERCIAL demo only: LHMPP weights CC BY-NC 4.0, EG3D research-only, SMPL-X non-commercial). Not for a commercial service. ----
_LHM_DIR = Path(os.environ.get("AIS_LHM_DIR", r"C:\dev\ais_local\lhmpp"))
_LHM_RUN = os.environ.get("AIS_LHM_RUN", str(Path(__file__).resolve().parent / "lhm_run.py"))
_LHM_FIX = Path(__file__).resolve().parent / "lhm_ply_fix.py"
_LHM_JOBS = {}
_lhm_lock = __import__("threading").Lock()


def _docker(*a, timeout=120):
    return subprocess.run(["docker", *a], capture_output=True, text=True, timeout=timeout, creationflags=0x08000000)


def _lhm_running():
    try:
        return "lhmpp" in _docker("ps", "--filter", "name=^lhmpp$", "--format", "{{.Names}}", timeout=20).stdout
    except Exception:
        return False


def _stop_lhm():
    if _lhm_running():
        try:
            _docker("stop", "-t", "5", "lhmpp", timeout=60)
        except Exception:
            pass


def _lhm_ready():
    try:
        return urllib.request.urlopen("http://127.0.0.1:7860/", timeout=3).status == 200
    except Exception:
        return False


def _lhm_job(jid, raw):
    import shutil
    J = _LHM_JOBS[jid]
    try:
        with _lhm_lock:
            J.update(state="swap")
            subprocess.run(["powershell", "-NoProfile", "-Command",
                            "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | Where-Object {$_.CommandLine -match 'local_qwen_service|local_vton_service|local_i23d_service|musetalk_service'} | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"],
                           capture_output=True, timeout=30, creationflags=0x08000000)
            try:
                urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:8188/free", data=b'{"unload_models":true,"free_memory":true}',
                                       headers={"Content-Type": "application/json"}), timeout=10)
            except Exception:
                pass
            time.sleep(3)
            if not _lhm_running():
                r = _docker("start", "lhmpp", timeout=90)
                if r.returncode:
                    raise RuntimeError("docker start failed: " + (r.stderr or "")[-120:])
            J.update(state="loading")
            for _ in range(300):
                if _lhm_ready():
                    break
                time.sleep(2)
            else:
                raise RuntimeError("engine did not become ready")
            J.update(state="running")
            work = _LHM_DIR / "jobs" / jid
            work.mkdir(parents=True, exist_ok=True)
            src = work / "in.png"
            try:
                from PIL import Image
                import io as _io
                Image.open(_io.BytesIO(raw)).convert("RGB").save(src)
            except Exception:
                src.write_bytes(raw)
            out_ply = _LHM_DIR / "out" / "model.ply"
            t0 = time.time()
            py = shutil.which("python") or sys.executable
            r = subprocess.run([py, _LHM_RUN, str(src), str(_LHM_DIR / "TaiChi.mp4"), str(work / "out.mp4")],
                               capture_output=True, text=True, timeout=900, creationflags=0x08000000)
            if not out_ply.is_file() or out_ply.stat().st_mtime < t0 - 2:
                raise RuntimeError("no ply produced: " + ((r.stderr or "") + (r.stdout or ""))[-200:])
            shutil.copy(out_ply, work / "model_raw.ply")
            # the model emits compressed, green-cast colours: restore contrast / neutral balance (see tools/lhm_ply_fix.py)
            rf = subprocess.run([py, str(_LHM_FIX), str(work / "model_raw.ply"), str(work / "model.ply"), "2", "98", "1.0", "0"],
                                capture_output=True, text=True, timeout=120, creationflags=0x08000000)
            if rf.returncode or not (work / "model.ply").is_file():
                shutil.copy(out_ply, work / "model.ply")
            J.update(state="done", ply=str(work / "model.ply"), secs=round(time.time() - t0))
    except Exception as e:
        J.update(state="error", msg=(type(e).__name__ + ": " + str(e))[:240])



class H(http.server.SimpleHTTPRequestHandler):
    def translate_path(self, path):
        p = path.split("?")[0]
        if p.startswith("/_blob/"):
            _id = p[len("/_blob/"):]
            _orig = _id
            _id = SRC2FULL.get(_id, _id)   # thumbnail and full picture must show the same person
            _real = folder / "_blob_local" / (_id + ".webp")   # real library pictures fetched from the published site
            if _orig == _id and re.fullmatch(r"[0-9a-f]{32}", _id):   # the full-size picture itself (not a thumbnail): use the 2x super-resolved copy if tools/upscale_models.py made one
                _hi = folder / "_blob_hires" / (_id + ".webp")
                if _hi.is_file():
                    _real = _hi
            if re.fullmatch(r"[0-9a-f]{32}", _id) and not _real.is_file():   # style-catalog pictures (face shape, eyes, nose, lips, brows, body, age): cut from the originals in the project folder by tools/build_catalog_blobs.py
                _cc = folder / "_blob_cat" / (_id + ".webp")
                if _cc.is_file():
                    _real = _cc
            if re.fullmatch(r"[0-9a-f]{32}", _id) and _real.is_file():
                return str(_real)
            return str(BLOB_MAP.get(_id, LIVE))
        return super().translate_path(path)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def _angle_proxy(self, method):
        """Local demo only: forwards the 5-angle request from the page to the PC engine service (token stays on this machine)."""
        base, tok = "http://127.0.0.1:8900", {"X-Local-Token": os.environ.get("AIS_LOCAL_TOKEN", "demo-local-qwen")}
        try:
            if method == "POST":
                n = int(self.headers.get("Content-Length") or 0)
                if n <= 0 or n > 20 * 1024 * 1024:
                    return self._json(413, {"error": "bad size"})
                body = self.rfile.read(n)
                key = self.path.split("?angle=")[1].split("&")[0] if "?angle=" in self.path else ""
                bd = "----ais" + secrets.token_hex(8)
                parts = (f"--{bd}\r\nContent-Disposition: form-data; name=\"angle\"\r\n\r\n{key}\r\n"
                         f"--{bd}\r\nContent-Disposition: form-data; name=\"image\"; filename=\"a.png\"\r\nContent-Type: image/png\r\n\r\n").encode() + body + f"\r\n--{bd}--\r\n".encode()
                rq = urllib.request.Request(base + "/angle", data=parts, headers={**tok, "Content-Type": "multipart/form-data; boundary=" + bd})
                with urllib.request.urlopen(rq, timeout=60) as r:
                    return self._json(200, json.loads(r.read()))
            tail = self.path[len("/__angle/"):]
            if tail.startswith("result/"):
                with urllib.request.urlopen(base + "/result/" + tail[len("result/"):], timeout=60) as r:
                    data = r.read()
                self.send_response(200); self.send_header("Content-Type", "image/png"); self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)
                return
            rq = urllib.request.Request(base + "/jobs/" + tail.replace("status/", ""), headers=tok)
            with urllib.request.urlopen(rq, timeout=30) as r:
                return self._json(200, json.loads(r.read()))
        except Exception as e:
            return self._json(503, {"error": type(e).__name__})

    def _musetalk_proxy(self, method):
        """Local demo only: relays /__musetalk/<path> to the MuseTalk worker (tools/local_musetalk/musetalk_service.py, port 8902).

        Paths: /health, /jobs (POST), /jobs/<32 hex>[/output] (GET) and /tts (POST: script -> edge-tts mp3). The page's
        X-Ais-Demo: 1 header is required on every POST, and the worker's local token never leaves this relay.
        """
        tail = self.path.split("?")[0][len("/__musetalk"):]
        if not (tail == "/health" or tail == "/jobs" or tail == "/tts" or tail == "/library"
                or re.fullmatch(r"/(jobs|library)/[0-9a-f]{32}(/output|/subtitles)?", tail) and not (tail.startswith("/library/") and tail.endswith("/output"))):
            return self._json(404, {"detail": "not found"})
        if method == "GET" and tail == "/tts":
            return self._json(404, {"detail": "not found"})
        hdr = {"X-Local-Token": MUSETALK_TOKEN}
        if method == "POST":
            if self.headers.get("X-Ais-Demo") != "1":
                return self._json(403, {"detail": "forbidden"})
            if tail not in ("/jobs", "/tts"):
                return self._json(404, {"detail": "not found"})
            n = int(self.headers.get("Content-Length") or 0)
            limit = 140 * 1024 * 1024 if tail == "/jobs" else 64 * 1024   # /tts carries only a script and a few short fields
            if n <= 0 or n > limit:
                self.close_connection = True
                # Drain small rejected multipart bodies so Windows can return the 413 cleanly.
                if 0 < n <= 1024 * 1024:
                    self.rfile.read(n)
                return self._json(413, {"detail": "bad size"})
            body = self.rfile.read(n)
            hdr["Content-Type"] = self.headers.get("Content-Type", "")
            rq = urllib.request.Request(MUSETALK_URL + tail, data=body, headers=hdr, method="POST")
        else:
            rq = urllib.request.Request(MUSETALK_URL + tail, headers=hdr)
        try:
            with urllib.request.urlopen(rq, timeout=120 if method == "POST" else 30) as r:
                data, ctype = r.read(), r.headers.get("Content-Type", "application/json")
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            if r.headers.get("Content-Disposition"):
                self.send_header("Content-Disposition", r.headers["Content-Disposition"])
            self.end_headers()
            self.wfile.write(data)
        except urllib.error.HTTPError as e:
            raw = e.read()
            self.send_response(e.code)
            self.send_header("Content-Type", e.headers.get("Content-Type", "application/json"))
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        except Exception as e:   # worker not started / not reachable
            return self._json(503, {"detail": "MuseTalk worker offline (port 8902)", "error": type(e).__name__})

    def _json(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

    def do_POST(self):
        if self.path.startswith("/__musetalk/"):
            return self._musetalk_proxy("POST")
        if self.path.startswith("/__angle") and self.headers.get("X-Ais-Demo") == "1":
            return self._angle_proxy("POST")
        if self.path.startswith("/__lhm/new") and self.headers.get("X-Ais-Demo") == "1":
            if not ENGINE_SWITCH:
                return self._json(403, {"error": "switch disabled"})
            n = int(self.headers.get("Content-Length") or 0)
            if n <= 0 or n > 20 * 1024 * 1024:
                return self._json(413, {"error": "bad size"})
            raw = self.rfile.read(n)
            if any(j.get("state") in ("queued", "swap", "loading", "running") for j in _LHM_JOBS.values()):
                return self._json(409, {"error": "busy"})
            jid = secrets.token_hex(6)
            _LHM_JOBS[jid] = {"state": "queued", "t": time.time()}
            __import__("threading").Thread(target=_lhm_job, args=(jid, raw), daemon=True).start()
            return self._json(200, {"id": jid})
        if self.path.startswith("/__tryon/new") and self.headers.get("X-Ais-Demo") == "1":
            try:   # local demo only: multipart (person, garment, category, color...) goes straight to the PC engine; poll/result reuse /__angle/status|result
                n = int(self.headers.get("Content-Length") or 0)
                if n <= 0 or n > 40 * 1024 * 1024:
                    return self._json(413, {"error": "bad size"})
                body = self.rfile.read(n)
                rq = urllib.request.Request("http://127.0.0.1:8900/jobs", data=body, headers={"X-Local-Token": os.environ.get("AIS_LOCAL_TOKEN", "demo-local-qwen"), "Content-Type": self.headers.get("Content-Type", "")})
                with urllib.request.urlopen(rq, timeout=60) as r:
                    return self._json(200, json.loads(r.read()))
            except Exception as e:
                return self._json(503, {"error": type(e).__name__})
        self.send_error(405)

    def do_GET(self):
        if self.path.startswith("/__musetalk/"):
            return self._musetalk_proxy("GET")
        if self.path.startswith("/__angle/"):
            return self._angle_proxy("GET")
        if self.path.startswith("/__lhm/"):
            parts = self.path.split("?")[0].split("/")
            J = _LHM_JOBS.get(parts[3]) if len(parts) > 3 else None
            if not J or not re.fullmatch(r"[0-9a-f]{12}", parts[3]):
                return self._json(404, {"error": "no such job"})
            if parts[2] == "status":
                return self._json(200, {"state": J.get("state"), "msg": J.get("msg", ""), "secs": J.get("secs", 0), "elapsed": round(time.time() - J.get("t", time.time()))})
            if parts[2] == "ply" and J.get("state") == "done":
                data = Path(J["ply"]).read_bytes()
                self.send_response(200); self.send_header("Content-Type", "application/octet-stream"); self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)
                return
            return self._json(404, {"error": "not ready"})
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
