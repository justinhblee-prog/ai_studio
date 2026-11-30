"""Serve a folder of site files on http://127.0.0.1:4782 so the 3D studio page can talk to the local engine server
(its CORS allows localhost:4782 / 127.0.0.1:4782 only). Local use, binds to the loopback address only.

    python tools/serve_site.py [folder] [port]      (default folder: site/, port 4782)
Put a saved copy of the published page (+ its assets/ais_api_live.js) in the folder and open http://127.0.0.1:4782/<file>.html
"""
import functools
import http.server
import sys
from pathlib import Path

folder = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "site").resolve()
port = int(sys.argv[2]) if len(sys.argv) > 2 else 4782
handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(folder))
print(f"serving {folder} on http://127.0.0.1:{port}  (Ctrl+C to stop)")
http.server.ThreadingHTTPServer(("127.0.0.1", port), handler).serve_forever()
