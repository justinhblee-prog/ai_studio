"""Local-only CosyVoice 3 voice-clone worker for the announcer clone presets (seoa, dain, yujin, dana, yurim, hayeon, seorin, doyun).

Run with the CosyVoice venv. It listens on 127.0.0.1 only, loads Fun-CosyVoice3-0.5B on the first request, keeps it
on the GPU while requests keep coming, frees the GPU after --idle-seconds without a request (or on POST /release) and
exits after --exit-after-seconds of total silence. The reference recording and its transcript are private files.

  GET  /health   -> {"loaded": bool}
  POST /tts      -> body {"text": "...", "voice": "dain"} -> audio/wav (24 kHz, 16-bit PCM); one model, one private
                    reference recording per voice (--voices-dir/<voice>*/reference_cosy.wav + .txt)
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


def _use_cached_wetext():
    """Use the text-normalisation files already on this PC instead of asking modelscope.cn on every start.

    wetext calls snapshot_download("pengzhendong/wetext") each time the model loads, which lists and re-fetches the
    whole repo (some requests are refused and retried, so a start took minutes). When the English and Chinese
    files it really uses are already cached, hand back that folder and make no network call. Otherwise nothing
    changes and the normal download runs once.
    """
    base = Path.home() / ".cache" / "modelscope" / "hub" / "pengzhendong" / "wetext"
    need = [base / lang / "tn" / name for lang in ("en", "zh") for name in ("tagger.fst", "verbalizer.fst")]
    if not all(f.is_file() and f.stat().st_size > 0 for f in need):
        return False
    import modelscope
    import modelscope.hub.snapshot_download as sd
    original = sd.snapshot_download

    def cached(model_id, *args, **kwargs):
        if model_id == "pengzhendong/wetext":
            return str(base)
        return original(model_id, *args, **kwargs)

    sd.snapshot_download = cached
    modelscope.snapshot_download = cached
    return True


class Engine:
    def __init__(self, repo: Path, model_dir: Path, voices_dir: Path, seed: int):
        self.repo, self.model_dir, self.voices_dir = repo, model_dir, voices_dir
        self.seed = seed
        self.model = None
        self.lock = threading.Lock()
        self.last_used = time.time()

    def _load(self):
        sys.path[:0] = [str(self.repo), str(self.repo / "third_party" / "Matcha-TTS")]
        os.chdir(self.repo)
        _use_cached_wetext()
        from cosyvoice.cli.cosyvoice import AutoModel
        self.model = AutoModel(model_dir=str(self.model_dir), fp16=True)

    def reference(self, voice: str):
        """(wav, transcript) of one voice's private reference; the voice id is a plain word, never a path."""
        if not voice or not voice.isalnum() or not voice.islower():
            raise ValueError("voice must be a lowercase word")
        found = sorted(self.voices_dir.glob(voice + "*/reference_cosy.wav"))
        if not found or not found[0].with_suffix(".txt").is_file():
            raise ValueError("no reference for this voice")
        return found[0], found[0].with_suffix(".txt").read_text(encoding="utf-8").strip()

    def synth(self, text: str, voice: str = "dain") -> bytes:
        import soundfile as sf
        import torch
        ref, ref_text = self.reference(voice)
        with self.lock:
            if self.model is None:
                self._load()
            torch.manual_seed(self.seed)
            chunks = [c["tts_speech"] for c in self.model.inference_zero_shot(
                text, PROMPT_PREFIX + ref_text, str(ref), stream=False)]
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
    ap.add_argument("--voices-dir", required=True, type=Path)
    ap.add_argument("--port", type=int, default=8903)
    ap.add_argument("--idle-seconds", type=float, default=300)
    ap.add_argument("--exit-after-seconds", type=float, default=1800)
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()
    for label, p in (("repo", args.repo), ("model", args.model_dir), ("voices folder", args.voices_dir)):
        if not p.exists():
            raise SystemExit(f"{label} path is missing")
    engine = Engine(args.repo, args.model_dir, args.voices_dir, args.seed)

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
                req = json.loads(self.rfile.read(n).decode("utf-8"))
                text = str(req.get("text", "")).strip()
                if not text or len(text) > MAX_TEXT:
                    raise ValueError("text must be 1..%d characters" % MAX_TEXT)
                self._send(200, engine.synth(text, str(req.get("voice") or "dain")), "audio/wav")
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
