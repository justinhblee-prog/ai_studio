# Local Dain Qwen3-TTS voice clone

This runner is used only by the local MuseTalk worker when the Video Studio preset is dain.

## Runtime
- Model: Qwen/Qwen3-TTS-12Hz-0.6B-Base
- Mode: reference-audio voice cloning, x-vector-only
- Language: Korean
- GPU: CUDA (BF16)
- No hosted voice API or paid service is called.
- The model is loaded in a short-lived subprocess so it releases GPU memory before MuseTalk lip-sync inference.

## Default local paths
- Python: C:\dev\qwen_tts\venv\Scripts\python.exe
- Model: %USERPROFILE%\.cache\huggingface\hub\models--Qwen--Qwen3-TTS-12Hz-0.6B-Base\snapshots\5d83992436eae1d760afd27aff78a71d676296fc
- Reference: ai_creator_studio_backend_starter\private_assets\voices\dain\reference_clone_20s.wav

Override with QWEN_TTS_PY, QWEN_TTS_MODEL, QWEN_TTS_REFERENCE, QWEN_TTS_SCRIPT, and MUSETALK_QWEN_TTS_TIMEOUT.
The local worker POST /tts endpoint accepts preset=dain. The hosted TTS endpoint is intentionally unchanged.
Private voice references and generated outputs are Git-ignored; do not publish or redistribute them.
