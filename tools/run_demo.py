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


class H(http.server.SimpleHTTPRequestHandler):
    def translate_path(self, path):
        p = path.split("?")[0]
        if p.startswith("/_blob/"):
            return str(LIVE)
        return super().translate_path(path)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def do_GET(self):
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
