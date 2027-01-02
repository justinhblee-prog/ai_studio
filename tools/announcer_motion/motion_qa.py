"""아나운서 루프 움직임 검수 게이트 (표준 라이브러리 + numpy + ffmpeg).

PR #377의 "수치 검수 완료" 루프 43개 중 다수가 정지 사진에 가까웠는데도 통과됐다.
이 스크립트는 CURRENT_HANDOFF.md '아나운서 루프 만드는 방법' 6단계의 수치 검수를
같은 방식으로 재현하고, 기준에 못 미치면 실패(exit 1)로 돌려준다.

측정(320x180 그레이, 0~255):
  mad    프레임 간 평균 변화량
  still  변화량 0.05 미만인 거의 정지 프레임 비율(%)
  bg     좌우 위 모서리(40x30) 프레임 간 변화량 = 배경 흔들림
  seam   첫 프레임과 마지막 프레임 차이 = 루프 이음새

기준(기본값): still < 10%, bg <= 0.04, mad >= 0.25.
참고값(같은 측정, 2027-01-02): 이미지→영상 생성으로 만든 기존 루프
cg10_yujin_base 1.47 / cg13_dana_base 1.45 / cg17_dain_base 1.69, 정지 0~2%, 배경 0.02~0.04.
워프 합성 루프는 mad 0.02~0.15, 정지 0~98%, 배경 0.000~0.003(사람만 움직임).
수치는 필요조건일 뿐이다. 손 올리기·고개 과다 흔들림·얼굴 점은 프레임을 직접 봐야 한다.

사용:
  python tools/announcer_motion/motion_qa.py site/assets/announcers/harin_front_loop_8s.mp4.b64 ...
  python tools/announcer_motion/motion_qa.py --all          # announcers.json의 loop 전부
  python tools/announcer_motion/motion_qa.py --all --json out.json
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import subprocess
import sys
import tempfile

import numpy as np

W, H = 320, 180
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SITE = os.path.join(REPO, "site")
MANIFEST = os.path.join(SITE, "assets", "announcers", "announcers.json")


def _gray_frames(path: str) -> np.ndarray:
    out = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", path, "-vf", f"scale={W}:{H},format=gray",
         "-f", "rawvideo", "-"],
        capture_output=True, check=True).stdout
    return np.frombuffer(out, np.uint8).reshape(-1, H, W).astype(np.float32)


def measure(path: str) -> dict:
    tmp = None
    if path.endswith(".b64"):
        fd, tmp = tempfile.mkstemp(suffix=".mp4")
        with open(path, "rb") as f, os.fdopen(fd, "wb") as o:
            o.write(base64.b64decode(f.read()))
        src = tmp
    else:
        src = path
    try:
        a = _gray_frames(src)
    finally:
        if tmp:
            os.remove(tmp)
    d = np.abs(np.diff(a, axis=0)).mean(axis=(1, 2))
    corners = np.concatenate([a[:, :30, :40].reshape(len(a), -1),
                              a[:, :30, -40:].reshape(len(a), -1)], axis=1)
    return {
        "frames": int(len(a)),
        "mad": round(float(d.mean()), 3),
        "still": round(float((d < 0.05).mean() * 100), 1),
        "bg": round(float(np.abs(np.diff(corners, axis=0)).mean()), 3),
        "seam": round(float(np.abs(a[0] - a[-1]).mean()), 2),
    }


def verdict(m: dict, min_mad: float, max_still: float, max_bg: float) -> list[str]:
    why = []
    if m["still"] >= max_still:
        why.append(f"정지 프레임 {m['still']}% (기준 {max_still}% 미만)")
    if m["mad"] < min_mad:
        why.append(f"움직임 {m['mad']} (기준 {min_mad} 이상)")
    if m["bg"] > max_bg:
        why.append(f"배경 흔들림 {m['bg']} (기준 {max_bg} 이하)")
    return why


def manifest_loops() -> list[tuple[str, str]]:
    with open(MANIFEST, encoding="utf-8") as f:
        items = json.load(f)["items"]
    out = []
    for it in items:
        loop = it.get("loop")
        if not loop:
            continue
        p = os.path.join(SITE, loop.lstrip("/"))
        if os.path.exists(p):
            out.append((it["id"], p))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="*")
    ap.add_argument("--all", action="store_true", help="announcers.json의 loop 전부 검사")
    ap.add_argument("--min-mad", type=float, default=0.25)
    ap.add_argument("--max-still", type=float, default=10.0)
    ap.add_argument("--max-bg", type=float, default=0.04)
    ap.add_argument("--json", help="결과를 JSON으로 저장")
    args = ap.parse_args()

    targets = manifest_loops() if args.all else [(os.path.basename(p), p) for p in args.paths]
    if not targets:
        ap.error("검사할 파일이 없습니다")
    results, failed = [], 0
    print(f"{'card':24s} {'mad':>6s} {'still%':>7s} {'bg':>6s} {'seam':>6s}  결과")
    for name, p in targets:
        m = measure(p)
        why = verdict(m, args.min_mad, args.max_still, args.max_bg)
        failed += bool(why)
        results.append({"card": name, "path": os.path.relpath(p, REPO), **m, "pass": not why, "why": why})
        print(f"{name:24s} {m['mad']:6.3f} {m['still']:7.1f} {m['bg']:6.3f} {m['seam']:6.2f}  "
              + ("통과" if not why else "불합격: " + "; ".join(why)))
    print(f"\n{len(targets) - failed}/{len(targets)} 통과")
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(results, f, ensure_ascii=False, indent=1)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
