# Local CosyVoice 3 voice clone (local only)

`worker.py` is a small resident server (127.0.0.1 only) that speaks every clone voice (`seoa`, `dain`, `yujin`,
`dana`, `yurim`, `hayeon`, `seorin`, `doyun`) with Fun-CosyVoice3-0.5B (Apache-2.0) from that voice's private
reference recording. `tools/local_musetalk/musetalk_service.py` starts it on the first clone request, reuses it
afterwards, and frees the GPU before a lip-sync job starts.

- Engine switch: `DAIN_CLONE_BACKEND=cosyvoice3` (default) or `qwen3_tts` (the previous engine, Dain only). No silent
  fallback: a missing engine or a missing voice reference answers 503.
- Reference (git-ignored, one private folder per voice):
  `ai_creator_studio_backend_starter/private_assets/voices/<voice>/reference_cosy.wav` plus
  `reference_cosy.txt` (the exact transcript of that wav). The folder name starts with the preset id
  (e.g. `seorin/reference_cosy.wav`); `COSYVOICE_VOICES_DIR` overrides the `voices` folder.
  The wav must be PCM (mono, 16 kHz or higher; 24 kHz recommended) — convert an MP3 with
  `ffmpeg -i input.mp3 -ar 24000 -ac 1 -c:a pcm_s16le reference_cosy.wav`.
- Install (outside the repo, default `C:\dev\ais_local\cosy`): CosyVoice repo clone, venv with torch 2.6.0+cu124 and the
  CosyVoice requirements (`pyworld` unpinned on Windows), model `FunAudioLLM/Fun-CosyVoice3-0.5B-2512` in
  `repo/pretrained_models/Fun-CosyVoice3-0.5B`. Overrides: `COSYVOICE_PY`, `COSYVOICE_REPO`, `COSYVOICE_MODEL`.
- `COSYVOICE_PORT` (8903), `COSYVOICE_IDLE_SECONDS` (300: model unloaded after this idle time; the process exits after
  30 minutes of silence).
- Identical scripts are served from a small disk cache (newest 40) under the service's jobs folder.
