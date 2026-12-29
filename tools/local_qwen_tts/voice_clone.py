"""Local-only Qwen3-TTS voice cloning runner for the Dain announcer preset."""
from __future__ import annotations

import argparse
from pathlib import Path

import soundfile as sf
import torch
from qwen_tts import Qwen3TTSModel


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", required=True, type=Path)
    parser.add_argument("--reference", required=True, type=Path)
    parser.add_argument("--text-file", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()

    for label, path in (("model", args.model), ("reference audio", args.reference),
                        ("script", args.text_file)):
        if not path.exists():
            raise SystemExit(f"{label} path is missing")
    if not torch.cuda.is_available():
        raise SystemExit("CUDA is required for the local Dain voice clone engine")
    text = args.text_file.read_text(encoding="utf-8").strip()
    if not text or len(text) > 2000:
        raise SystemExit("script must contain 1..2000 characters")

    torch.set_num_threads(min(8, torch.get_num_threads()))
    model = Qwen3TTSModel.from_pretrained(
        str(args.model), device_map="cuda:0", dtype=torch.bfloat16
    )
    waveforms, sample_rate = model.generate_voice_clone(
        text=text,
        language="Korean",
        ref_audio=str(args.reference),
        x_vector_only_mode=True,
        non_streaming_mode=True,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(args.output), waveforms[0], sample_rate, subtype="PCM_16")
    if not args.output.is_file() or args.output.stat().st_size < 4096:
        raise SystemExit("Qwen3-TTS did not produce a valid audio file")
    print(f"generated={args.output} sample_rate={sample_rate} seconds={len(waveforms[0])/sample_rate:.3f}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
