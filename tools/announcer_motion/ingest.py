"""Muse Video 결과를 카드 루프로 넣기 전 규격 맞춤 + 검수.

  python tools/announcer_motion/ingest.py --out ../muse_checked ../muse_raw/harin_adj_front.mp4     # 검수만
  python tools/announcer_motion/ingest.py --out ../muse_checked --write ../muse_raw/*.mp4        # 통과한 것만 교체

파일 이름은 <카드 id>.mp4 (예: harin_adj_front.mp4). 하는 일:
  1. 화면 비율이 16:9가 아니면 불합격(늘리거나 누르지 않는다: 특별 구역 카드 사진이 눌려 있던 문제 재발 방지).
  2. 8초보다 짧으면 불합격. 1280x720, 24fps, 8초, 무음 H.264로 맞춤.
  3. motion_qa 기준(정지 프레임 10% 미만, 움직임 0.25 이상, 배경 0.04 이하) 검사.
  4. 0·1·2·3·4·5·6·7.9초 프레임 한 줄 사진을 <out>/<카드>_frames.png로 저장. 손 올리기·고개 흔들림·얼굴 점은 이 사진으로 직접 본다.
  5. --write면 통과한 카드만 site/assets/announcers/<카드>_loop_8s.mp4.b64와 카드 사진(_thumb.webp.b64, 첫 프레임 가운데 4:3)을 교체.
수치 통과는 필요조건일 뿐이다. 프레임 사진 확인 없이 병합하지 않는다.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
ANN = os.path.join(REPO, "site", "assets", "announcers")
sys.path.insert(0, HERE)
import motion_qa  # noqa: E402


def probe(p: str) -> tuple[int, int, float]:
    o = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height:format=duration", "-of", "json", p],
                       capture_output=True, text=True, check=True).stdout
    j = json.loads(o)
    s = j["streams"][0]
    return int(s["width"]), int(s["height"]), float(j["format"]["duration"])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("raw", nargs="+")
    ap.add_argument("--out", required=True, help="규격 맞춘 영상과 프레임 사진을 둘 폴더(저장소 밖 권장)")
    ap.add_argument("--write", action="store_true", help="통과한 카드만 저장소 루프·카드 사진 교체")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    known = {f[:-len("_loop_8s.mp4.b64")] for f in os.listdir(ANN) if f.endswith("_loop_8s.mp4.b64")}
    bad = 0
    for raw in a.raw:
        card = os.path.splitext(os.path.basename(raw))[0]
        why = []
        if card not in known:
            why.append("카드 id를 찾을 수 없음(파일 이름 = 카드 id)")
        w, h, dur = probe(raw)
        if abs(w / h - 16 / 9) > 0.03:
            why.append(f"화면 비율 {w}x{h} (16:9 아님, 늘리지 않음)")
        if dur < 7.9:
            why.append(f"길이 {dur:.1f}초 (8초 미만)")
        norm = os.path.join(a.out, f"{card}_loop_8s.mp4")
        if not why:
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", raw, "-vf", "scale=1280:720:flags=lanczos,fps=24,format=yuv420p",
                            "-t", "8", "-an", "-c:v", "libx264", "-profile:v", "high", "-crf", "24",
                            "-movflags", "+faststart", norm], check=True)
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", norm, "-vf",
                            "select='eq(n\\,0)+eq(n\\,24)+eq(n\\,48)+eq(n\\,72)+eq(n\\,96)+eq(n\\,120)+eq(n\\,144)+eq(n\\,190)',scale=320:-1,tile=8x1",
                            "-frames:v", "1", os.path.join(a.out, f"{card}_frames.png")], check=True)
            m = motion_qa.measure(norm)
            why += motion_qa.verdict(m, 0.25, 10.0, 0.04)
            print(f"{card:22s} mad {m['mad']:.3f} 정지 {m['still']:.1f}% 배경 {m['bg']:.3f} 이음새 {m['seam']:.2f}", end="  ")
        else:
            print(f"{card:22s}", end="  ")
        if why:
            bad += 1
            print("불합격: " + "; ".join(why))
            continue
        print("통과 (프레임 사진 확인 필요)")
        if a.write:
            with open(norm, "rb") as f:
                open(os.path.join(ANN, f"{card}_loop_8s.mp4.b64"), "w").write(base64.b64encode(f.read()).decode())
            thumb = os.path.join(a.out, f"{card}_thumb.webp")
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", norm, "-frames:v", "1", "-vf",
                            "crop=960:720:160:0,scale=720:540:flags=lanczos", "-c:v", "libwebp", "-quality", "85", thumb], check=True)
            with open(thumb, "rb") as f:
                open(os.path.join(ANN, f"{card}_thumb.webp.b64"), "w").write(base64.b64encode(f.read()).decode())
    print(f"\n{len(a.raw) - bad}/{len(a.raw)} 통과")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
