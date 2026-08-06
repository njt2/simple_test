"""Phase 4.3 VRAM 실측 (local_ai_config.md).

모델별로 텍스트 전용 1회 / 이미지 포함 1회를 호출하고, 각 호출 뒤 `ollama ps`와
`nvidia-smi`를 찍는다. 이미지가 들어가면 vision 인코더와 이미지 토큰만큼 사용량이
늘어나므로 텍스트만으로 판단하면 안 된다는 스펙 §4.3 요구사항을 그대로 구현한 것.

마지막에 `ollama stop` 후 VRAM이 실제로 회수되는지까지 확인한다 (Gate 2).

사용: python scripts/measure_vram.py <tag> [<tag> ...]
"""

from __future__ import annotations

import base64
import json
import pathlib
import subprocess
import sys
import time

import requests

ROOT = pathlib.Path(__file__).resolve().parent.parent
HOST = "http://localhost:11434"
NUM_CTX = 8192
SMOKE = ROOT / "data" / "images" / "_smoke.png"


def sh(cmd: list[str]) -> str:
    # Windows 콘솔 기본 코드페이지(cp949)로 디코딩하면 ollama의 ANSI/UTF-8 출력에서
    # UnicodeDecodeError가 난다. utf-8 + errors="replace"로 고정한다.
    r = subprocess.run(cmd, capture_output=True, timeout=120)
    out = (r.stdout or b"") + (r.stderr or b"")
    return out.decode("utf-8", errors="replace").strip()


def gpu_used() -> str:
    return sh(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader"])


def snapshot(label: str) -> None:
    print(f"\n--- {label} ---")
    print("$ ollama ps")
    print(sh(["ollama", "ps"]))
    print(f"$ nvidia-smi memory.used -> {gpu_used()}")


def chat(tag: str, prompt: str, img_b64: str | None, keep_alive: str = "5m") -> dict:
    msg: dict = {"role": "user", "content": prompt}
    if img_b64:
        msg["images"] = [img_b64]
    payload = {
        "model": tag,
        "messages": [msg],
        "stream": False,
        "keep_alive": keep_alive,
        "options": {"num_ctx": NUM_CTX},
    }
    t0 = time.time()
    r = requests.post(f"{HOST}/api/chat", json=payload, timeout=900)
    r.raise_for_status()
    j = r.json()
    j["_wall"] = time.time() - t0
    return j


def report(label: str, j: dict) -> None:
    print(f"  [{label}] wall={j['_wall']:.1f}s "
          f"prompt_eval_count={j.get('prompt_eval_count')} "
          f"eval_count={j.get('eval_count')} "
          f"total_duration={j.get('total_duration', 0)/1e9:.1f}s "
          f"load_duration={j.get('load_duration', 0)/1e9:.1f}s")
    print(f"  response: {j.get('message', {}).get('content', '')[:300]!r}")


def main() -> int:
    tags = sys.argv[1:]
    if not tags:
        print("usage: python scripts/measure_vram.py <tag> [<tag> ...]", file=sys.stderr)
        return 2

    img_b64 = base64.b64encode(SMOKE.read_bytes()).decode("ascii")
    print(f"num_ctx = {NUM_CTX}")
    print(f"smoke image = {SMOKE} ({SMOKE.stat().st_size} bytes)")
    snapshot("BASELINE (모델 로드 전)")

    for tag in tags:
        print(f"\n{'='*70}\n### {tag}\n{'='*70}")

        # 1) 텍스트 전용
        j = chat(tag, "Say hello in one word.", None)
        report("text-only", j)
        snapshot(f"{tag} / 텍스트 전용 호출 직후")
        text_pec = j.get("prompt_eval_count", 0)

        # 2) 이미지 포함 (같은 세션, 같은 num_ctx)
        j2 = chat(tag, "\nWhat shapes and text do you see? Answer in one short sentence.", img_b64)
        report("with-image", j2)
        snapshot(f"{tag} / 이미지 포함 호출 직후")
        img_pec = j2.get("prompt_eval_count", 0)

        print(f"\n  >> prompt_eval_count: text={text_pec} -> image={img_pec} "
              f"(차이 {img_pec - text_pec}) — 이미지 토큰이 실제로 들어갔다는 정량 증거")

        # 3) 언로드 검증
        print(f"\n$ ollama stop {tag}")
        print(sh(["ollama", "stop", tag]))
        time.sleep(3)
        snapshot(f"{tag} / ollama stop 직후 (VRAM 회수 확인)")

    return 0


if __name__ == "__main__":
    sys.exit(main())
