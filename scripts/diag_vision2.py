"""gemma4:e2b 이미지 인식 실패 — 2차 격리 테스트.

1차(diag_vision.py)에서 확인된 것:
  - 이미지 없이 물으면 "이미지를 달라"고 한다  -> 클라이언트가 images를 안 보낸 게 아님
  - 이미지를 보내면 prompt_eval_count가 오른다   -> 이미지 토큰은 실제로 들어감
  - 그런데 순백색 이미지에 대해 "격자/표"를 상세히 묘사한다 -> 시각 정보가 무의미

여기서는 남은 변수들을 하나씩 제거한다:
  1. 이미지 포맷 (PNG vs JPEG)  — 특정 PNG 인코딩 문제인지
  2. 엔드포인트 (/api/chat vs /api/generate) — chat 템플릿에서 이미지 플레이스홀더가
     제대로 안 박히는 문제인지
  3. 가장 단순한 자극 (단색 전면) — "무슨 색이냐"는 vision의 최소 과제
  4. 동일 조건에서 qwen3-vl:4b는 통과하는가 — 클라이언트/이미지 자체의 결함 배제
"""

from __future__ import annotations

import base64
import io
import sys

import requests
from PIL import Image

HOST = "http://localhost:11434"


def b64(img: Image.Image, fmt: str = "PNG") -> str:
    buf = io.BytesIO()
    img.save(buf, format=fmt)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def chat(tag: str, prompt: str, img: str) -> dict:
    r = requests.post(f"{HOST}/api/chat", json={
        "model": tag,
        "messages": [{"role": "user", "content": prompt, "images": [img]}],
        "stream": False, "keep_alive": "5m", "options": {"num_ctx": 8192},
    }, timeout=900)
    r.raise_for_status()
    return r.json()


def generate(tag: str, prompt: str, img: str) -> dict:
    r = requests.post(f"{HOST}/api/generate", json={
        "model": tag, "prompt": prompt, "images": [img],
        "stream": False, "keep_alive": "5m", "options": {"num_ctx": 8192},
    }, timeout=900)
    r.raise_for_status()
    return r.json()


def show(label: str, j: dict) -> None:
    txt = (j.get("message", {}).get("content") or j.get("response") or "").strip()
    print(f"\n[{label}]  pec={j.get('prompt_eval_count')}")
    print(f"  {txt[:220]}")


Q_COLOR = "What is the single dominant color of this image? Answer with only the color name."

# 단색 전면 이미지 — vision이 최소한으로 통과해야 하는 자극
SOLID = {
    "RED":   Image.new("RGB", (896, 896), (220, 20, 20)),
    "GREEN": Image.new("RGB", (896, 896), (20, 180, 60)),
}


def main() -> int:
    tags = sys.argv[1:] or ["gemma4:e2b", "qwen3-vl:4b"]

    for tag in tags:
        print(f"\n{'='*70}\n### {tag}\n{'='*70}")

        # 3. 단색 자극 — 가장 단순한 vision 과제
        for name, img in SOLID.items():
            show(f"solid {name} / PNG / chat", chat(tag, Q_COLOR, b64(img, "PNG")))

        # 1. 포맷 변경 (JPEG)
        show("solid RED / JPEG / chat", chat(tag, Q_COLOR, b64(SOLID["RED"], "JPEG")))

        # 2. 엔드포인트 변경 (/api/generate)
        show("solid RED / PNG / generate", generate(tag, Q_COLOR, b64(SOLID["RED"], "PNG")))

    print("\n--- 판정 ---")
    print("단색 RED/GREEN을 못 맞히면 vision 파이프라인이 근본적으로 깨진 것이다.")
    print("JPEG 또는 /api/generate에서만 맞으면 해당 경로의 버그다.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
