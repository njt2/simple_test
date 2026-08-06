"""gemma4:e2b 이미지 인식 실패 원인 진단.

스펙 §8 / §11이 지목하는 최빈 실패 모드("모델이 이미지를 전혀 언급하지 않음")를
가설별로 분리해 확인한다.

  A. 이미지가 아예 전달되지 않음  -> 이미지 없이 같은 질문을 했을 때와 응답이 같다.
                                     (이미지 없을 때 모델이 "이미지가 없다"고 하면 전달은 되고 있는 것)
  B. 전달은 되나 해상도/토큰 수가 부족해 못 읽음 -> 이미지를 키우면 개선된다.
  C. 프롬프트 언어/형식 문제        -> 영어 직설 질문으로 개선되는지 본다.

prompt_eval_count가 이미지 유무에 따라 달라지는지가 A를 가르는 결정적 증거다.
"""

from __future__ import annotations

import base64
import io
import pathlib
import sys

import requests
from PIL import Image

ROOT = pathlib.Path(__file__).resolve().parent.parent
HOST = "http://localhost:11434"
SMOKE = ROOT / "data" / "images" / "_smoke.png"


def b64_of(img: Image.Image) -> str:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def chat(tag: str, prompt: str, img_b64: str | None, num_ctx: int = 8192) -> dict:
    msg: dict = {"role": "user", "content": prompt}
    if img_b64:
        msg["images"] = [img_b64]
    r = requests.post(
        f"{HOST}/api/chat",
        json={"model": tag, "messages": [msg], "stream": False,
              "keep_alive": "5m", "options": {"num_ctx": num_ctx}},
        timeout=900,
    )
    r.raise_for_status()
    return r.json()


def run(label: str, tag: str, prompt: str, img_b64: str | None) -> None:
    j = chat(tag, prompt, img_b64)
    print(f"\n[{label}]")
    print(f"  prompt_eval_count = {j.get('prompt_eval_count')}   eval_count = {j.get('eval_count')}")
    print(f"  response: {j.get('message', {}).get('content', '').strip()[:400]}")


def main() -> int:
    tag = sys.argv[1] if len(sys.argv) > 1 else "gemma4:e2b"
    q = "What do you see in this image? Describe the shapes, their colors, and any text."

    with Image.open(SMOKE) as im:
        orig = im.convert("RGB")
        big = orig.resize((1280, 960), Image.LANCZOS)
        # 도형만 크게: 텍스트 없이 색/모양만 물어보기 위한 단순 이미지
        simple = Image.new("RGB", (896, 896), "white")

    print(f"### 진단 대상: {tag}")
    print(f"### 원본 이미지: {orig.size}")

    # A. 이미지 없이 같은 질문 -> 전달 여부 판별
    run("A. NO IMAGE (같은 질문, 이미지 미첨부)", tag, q, None)

    # B. 원본 이미지
    run("B. 원본 640x480", tag, q, b64_of(orig))

    # C. 2배 확대
    run("C. 확대 1280x960", tag, q, b64_of(big))

    # D. 아주 단순한 질문
    run("D. 원본 + 단순 질문 (색만)", tag,
        "What color is the large filled circle in this image? Answer with one word.", b64_of(orig))

    # E. 흰 배경만 (대조군) — 이미지를 본다면 '아무것도 없다'고 해야 정상
    run("E. 대조군: 완전 흰 이미지", tag, q, b64_of(simple))

    print("\n--- 판정 기준 ---")
    print("A의 prompt_eval_count << B의 prompt_eval_count  -> 이미지는 전달되고 있음")
    print("A와 B의 응답이 동일/유사                        -> 이미지가 무시되고 있음 (가설 A)")
    print("B는 틀리는데 C가 맞음                           -> 해상도 문제 (가설 B)")
    print("E에서 도형을 봤다고 하면                        -> 환각. 이미지를 실제로 읽지 못하는 것")
    return 0


if __name__ == "__main__":
    sys.exit(main())
