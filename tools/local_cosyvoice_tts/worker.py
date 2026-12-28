"""Local-only CosyVoice 3 voice-clone worker for the Dain announcer preset.

Run with the CosyVoice venv. It listens on 127.0.0.1 only, loads Fun-CosyVoice3-0.5B on the first request, keeps it
on the GPU while requests keep coming, frees the GPU after --idle-seconds without a request (or on POST /release) and
exits after --exit-after-seconds of total silence. The reference recording and its transcript are private files.

  GET  /health   -> {"loaded": bool}
  POST /tts      -> body {"text": "..."} -> audio/wav (24 kHz, 16-bit PCM)
  POST /release  -> unloads the model and returns the GPU memory
"""
from __future__ import annotations

import argparse
import gc
import io
import json
import os
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PROMPT_PREFIX = "You are a helpful assistant.<|endofprompt|>"
MAX_BODY = 64 * 1024
MAX_TEXT = 2000


class Engine:
    def __init__(self, repo: Path, model_dir: Path, reference: Path, reference_text: str, seed: int):
        self.repo, self.model_dir, self.reference = repo, model_dir, reference
        self.reference_text, self.seed = reference_text, seed
        self.model = None
        self.lock = threading.Lock()
        self.last_used = time.time()

    def _load(self):
        sys.path[:0] = [str(self.repo), str(self.repo / "third_party" / "Matcha-TTS")]
        os.chdir(self.repo)
        from cosyvoice.cli.cosyvoice import AutoModel
        self.model = AutoModel(model_dir=str(self.model_dir), fp16=True)

    def synth(self, text: str) -> bytes:
        import soundfile as sf
        import torch
        with self.lock:
            if self.model is None:
                self._load()
            torch.manual_seed(self.seed)
            chunks = [c["tts_speech"] for c in self.model.inference_zero_shot(
                text, PROMPT_PREFIX + self.reference_text, str(self.reference), stream=False)]
            if not chunks:
                raise RuntimeError("no audio produced")
            audio = torch.cat(chunks, dim=1).squeeze().cpu().numpy()
            self.last_used = time.time()
            buf = io.BytesIO()
            sf.write(buf, audio, self.model.sample_rate, format="WAV", subtype="PCM_16")
            return buf.getvalue()

    def release(self) -> bool:
        with self.lock:
            if self.model is None:
                return False
            self.model = None
            gc.collect()
            try:
                import torch
                torch.cuda.empty_cache()
            except Exception:
                pass
            return True


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True, type=Path)
    ap.add_argument("--model-dir", required=True, type=Path)
    ap.add_argument("--reference", required=True, type=Path)
    ap.add_argument("--reference-text-file", required=True, type=Path)
    ap.add_argument("--port", type=int, default=8903)
    ap.add_argument("--idle-seconds", type=float, default=300)
    ap.add_argument("--exit-after-seconds", type=float, default=1800)
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()
    for label, p in (("repo", args.repo), ("model", args.model_dir), ("reference audio", args.reference),
                     ("reference transcript", args.reference_text_file)):
        if not p.exists():
            raise SystemExit(f"{label} path is missing")
    engine = Engine(args.repo, args.model_dir, args.reference,
                    args.reference_text_file.read_text(encoding="utf-8").strip(), args.seed)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, body: bytes, ctype="application/json"):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/health":
                self._send(200, json.dumps({"loaded": engine.model is not None}).encode())
            else:
                self._send(404, b"{}")

        def do_POST(self):
            if self.path == "/release":
                self._send(200, json.dumps({"released": engine.release()}).encode())
                return
            if self.path != "/tts":
                self._send(404, b"{}")
                return
            try:
                n = int(self.headers.get("Content-Length") or 0)
                if n <= 0 or n > MAX_BODY:
                    raise ValueError("bad body size")
                text = str(json.loads(self.rfile.read(n).decode("utf-8")).get("text", "")).strip()
                if not text or len(text) > MAX_TEXT:
                    raise ValueError("text must be 1..%d characters" % MAX_TEXT)
                self._send(200, engine.synth(text), "audio/wav")
            except ValueError as exc:
                self._send(422, json.dumps({"detail": str(exc)}).encode())
            except Exception:
                traceback.print_exc()
                self._send(500, json.dumps({"detail": "synthesis failed"}).encode())

    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    started = [time.time()]

    def watchdog():
        while True:
            time.sleep(5)
            idle = time.time() - engine.last_used
            if engine.model is not None and idle > args.idle_seconds and not engine.lock.locked():
                engine.release()
            if engine.model is None and time.time() - max(engine.last_used, started[0]) > args.exit_after_seconds:
                os._exit(0)

    threading.Thread(target=watchdog, daemon=True).start()
    print(f"cosyvoice worker listening on 127.0.0.1:{args.port}", flush=True)
    server.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
