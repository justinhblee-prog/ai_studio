"""Muse Video 시작 프레임 뽑기: 현재 루프의 첫 프레임(원본 스틸)을 PNG로 저장.

  python tools/announcer_motion/extract_stills.py --out ../muse_stills          # muse_batch.json 전체
  python tools/announcer_motion/extract_stills.py --out DIR --batch 0                     # 시범 1개만

워프 루프는 0프레임이 원본 스틸 그대로라 시작 프레임으로 쓸 수 있다.
생성 전에 확대해서 얼굴 점·잡티가 없는지 직접 확인할 것(CURRENT_HANDOFF.md 제작 절차 1).
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
ANN = os.path.join(REPO, "site", "assets", "announcers")


def cards(batch: int | None) -> list[str]:
    with open(os.path.join(HERE, "muse_batch.json"), encoding="utf-8") as f:
        kit = json.load(f)
    return [c for b in kit["batches"] if batch is None or b["batch"] == batch for c in b["cards"]]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--batch", type=int)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    for c in cards(a.batch):
        src = os.path.join(ANN, f"{c}_loop_8s.mp4.b64")
        fd, tmp = tempfile.mkstemp(suffix=".mp4")
        with open(src, "rb") as f, os.fdopen(fd, "wb") as o:
            o.write(base64.b64decode(f.read()))
        dst = os.path.join(a.out, f"{c}.png")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", tmp, "-frames:v", "1", dst], check=True)
        os.remove(tmp)
        print(dst)
    return 0


if __name__ == "__main__":
    sys.exit(main())
