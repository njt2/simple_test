"""VLM 비교 실험 러너 (local_ai_config.md Phase 5).

설계 제약 (스펙 §7 요구사항):
  1. 루프 순서는 모델 -> 이미지 -> 프롬프트. 모델이 최외곽이라 모델당 1회만 로드된다.
  2. 한 모델의 마지막 호출은 keep_alive=0 으로 보내 명시적으로 언로드한다.
     (안전망으로 `ollama stop`도 호출한다. 8GB에서 이게 없으면 두 번째 모델 로드 시 OOM.)
  3. Ollama native API /api/chat 사용. OpenAI 호환 엔드포인트는 keep_alive 제어가 안 된다.
  4. 이미지는 messages[].images 에 순수 base64. `data:image/png;base64,` 접두사 금지.
  5. stream: false.
  6. 한 호출 = 한 줄 JSONL 즉시 append (중간에 죽어도 결과 보존).
  7. Ollama 응답의 duration/eval 메트릭을 함께 저장.
  8. --dry-run 으로 조합 목록만 출력.
  9. 연결 오류 시 1회 재시도. 그래도 실패하면 error 필드로 기록하고 계속 진행.
 10. 4MB 초과 이미지는 장변 1536px로 리사이즈해 별도 저장하고 image_sent에 실제 전송 파일을 남긴다.

모델 태그는 전부 config에서 읽는다. 이 파일에 하드코딩된 태그는 없다.
"""

from __future__ import annotations

import argparse
import base64
import datetime
import json
import pathlib
import subprocess
import sys
import time
from typing import Any

import requests

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}
MAX_IMAGE_BYTES = 4 * 1024 * 1024
RESIZE_LONG_EDGE = 1536
ROOT = pathlib.Path(__file__).resolve().parent.parent


# --------------------------------------------------------------------------
# 입력 수집
# --------------------------------------------------------------------------

def load_json(path: pathlib.Path) -> Any:
    with path.open(encoding="utf-8") as f:
        return json.load(f)


def collect_images(target: pathlib.Path) -> list[pathlib.Path]:
    """파일이면 그 파일 하나, 디렉터리면 그 안의 이미지 전부(정렬)."""
    if target.is_file():
        return [target]
    if not target.is_dir():
        raise FileNotFoundError(f"이미지 경로를 찾을 수 없다: {target}")
    return sorted(p for p in target.iterdir() if p.suffix.lower() in IMAGE_EXTS)


def prepare_image(path: pathlib.Path) -> pathlib.Path:
    """4MB 초과면 장변 RESIZE_LONG_EDGE 로 줄여 별도 파일로 저장하고 그 경로를 돌려준다."""
    if path.stat().st_size <= MAX_IMAGE_BYTES:
        return path

    from PIL import Image  # 리사이즈가 필요할 때만 import

    out = path.with_name(f"{path.stem}__resized{RESIZE_LONG_EDGE}.png")
    if not out.exists():
        with Image.open(path) as img:
            img = img.convert("RGB")
            img.thumbnail((RESIZE_LONG_EDGE, RESIZE_LONG_EDGE), Image.LANCZOS)
            img.save(out)
        print(f"  [resize] {path.name} ({path.stat().st_size/1e6:.1f}MB) -> {out.name}")
    return out


def encode_image(path: pathlib.Path) -> str:
    """순수 base64. data: 접두사를 붙이지 않는다 (native API 요구사항)."""
    return base64.b64encode(path.read_bytes()).decode("ascii")


# --------------------------------------------------------------------------
# Ollama 호출
# --------------------------------------------------------------------------

def call_ollama(
    host: str,
    tag: str,
    prompt: str,
    img_b64: str | None,
    options: dict,
    keep_alive: Any,
    timeout: int,
    system: str | None = None,
    image_before_text: bool = True,
) -> dict:
    """/api/chat 1회 호출. 예외는 호출측에서 처리한다."""
    # 스펙 §6-1: 이미지를 텍스트보다 앞에 두라는 권고. native API에서는 images 배열과
    # content가 한 메시지에 함께 실려 순서 제어가 제한적이므로, 텍스트 앞에 개행을 두는
    # 정도로만 처리한다 (SETUP_LOG.md에 이 제약을 명시).
    content = ("\n" + prompt) if (image_before_text and img_b64) else prompt

    user_msg: dict[str, Any] = {"role": "user", "content": content}
    if img_b64:
        user_msg["images"] = [img_b64]

    messages: list[dict[str, Any]] = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append(user_msg)

    payload = {
        "model": tag,
        "messages": messages,
        "stream": False,
        "keep_alive": keep_alive,
        "options": options,
    }
    r = requests.post(f"{host}/api/chat", json=payload, timeout=timeout)
    r.raise_for_status()
    return r.json()


def call_with_retry(**kwargs) -> tuple[dict | None, str | None]:
    """스펙 §7-9: 1회 재시도. 최종 실패해도 예외를 올리지 않고 (None, error) 를 돌려준다."""
    last_err: str | None = None
    for attempt in range(2):
        try:
            return call_ollama(**kwargs), None
        except Exception as e:  # 연결 오류 / 타임아웃 / HTTP 에러 전부
            last_err = f"{type(e).__name__}: {e}"
            if attempt == 0:
                print(f"  [retry] {last_err}")
                time.sleep(3)
    return None, last_err


def ollama_stop(tag: str) -> None:
    """keep_alive=0 이 먹지 않은 경우를 대비한 안전망."""
    try:
        subprocess.run(["ollama", "stop", tag], capture_output=True, timeout=60)
    except Exception as e:
        print(f"  [warn] ollama stop {tag} 실패: {e}")


def ns_to_ms(v: Any) -> int:
    """Ollama의 duration은 나노초 단위."""
    return int(v / 1e6) if isinstance(v, (int, float)) else 0


# --------------------------------------------------------------------------
# 메인
# --------------------------------------------------------------------------

def main() -> int:
    ap = argparse.ArgumentParser(description="Ollama VLM 비교 실행기")
    ap.add_argument("--config", type=pathlib.Path, default=ROOT / "config" / "models.json")
    ap.add_argument("--prompts", type=pathlib.Path, default=ROOT / "prompts" / "prompts.json")
    ap.add_argument("--images", type=pathlib.Path, default=ROOT / "data" / "images")
    ap.add_argument("--out", type=pathlib.Path, default=ROOT / "results" / "raw")
    ap.add_argument("--models", type=str, default=None,
                    help="쉼표로 구분한 alias 목록. 생략하면 config의 전체 모델.")
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--dry-run", action="store_true",
                    help="실제 호출 없이 실행될 조합만 출력")
    args = ap.parse_args()

    cfg = load_json(args.config)
    prompts = load_json(args.prompts)
    host = cfg["ollama_host"]
    shared = cfg["shared"]

    models = cfg["models"]
    if args.models:
        wanted = [m.strip() for m in args.models.split(",") if m.strip()]
        by_alias = {m["alias"]: m for m in models}
        missing = [w for w in wanted if w not in by_alias]
        if missing:
            print(f"[error] config에 없는 alias: {missing}", file=sys.stderr)
            print(f"        사용 가능: {list(by_alias)}", file=sys.stderr)
            return 2
        models = [by_alias[w] for w in wanted]

    images = collect_images(args.images)
    if not images:
        print(f"[error] 이미지가 없다: {args.images}", file=sys.stderr)
        return 2

    total = len(models) * len(images) * len(prompts) * args.repeat

    print(f"models  : {[m['alias'] for m in models]}")
    print(f"images  : {[p.name for p in images]}")
    print(f"prompts : {[p['id'] for p in prompts]}")
    print(f"repeat  : {args.repeat}")
    print(f"num_ctx : {shared['num_ctx']}")
    print(f"total combinations = {len(models)} x {len(images)} x {len(prompts)} x {args.repeat} = {total}")

    if args.dry_run:
        print("\n--- dry run: 아래 조합이 실행된다 (실제 호출 없음) ---")
        n = 0
        for m in models:
            for img in images:
                for pr in prompts:
                    for rep in range(args.repeat):
                        n += 1
                        print(f"{n:4d}. {m['alias']:<10} | {img.name:<28} | {pr['id']:<11} | rep={rep}")
        print(f"--- {n} combinations ---")
        return 0

    run_id = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    args.out.mkdir(parents=True, exist_ok=True)
    out_path = args.out / f"{run_id}.jsonl"
    print(f"run_id  : {run_id}")
    print(f"output  : {out_path}\n")

    # 이미지 인코딩은 모델 루프 밖에서 한 번만 (모델마다 다시 읽을 이유가 없다)
    encoded: dict[str, tuple[pathlib.Path, str]] = {}
    for img in images:
        sent = prepare_image(img)
        encoded[str(img)] = (sent, encode_image(sent))

    done = 0
    n_err = 0

    # 루프 순서: 모델(최외곽) -> 이미지 -> 프롬프트  ... 모델당 1회 로드
    for m in models:
        alias, tag = m["alias"], m["tag"]
        options = {"num_ctx": shared["num_ctx"], **m.get("options", {})}
        print(f"=== [{alias}] {tag} ===")

        # 이 모델의 마지막 호출이 어느 것인지 미리 계산 -> 그 호출에 keep_alive=0
        jobs = [(img, pr, rep) for img in images for pr in prompts for rep in range(args.repeat)]

        for idx, (img, pr, rep) in enumerate(jobs):
            is_last = idx == len(jobs) - 1
            keep_alive = (shared["keep_alive_after_model_done"] if is_last
                          else shared["keep_alive_between_calls"])
            sent_path, img_b64 = encoded[str(img)]

            done += 1
            print(f"[{done}/{total}] {alias} | {img.name} | {pr['id']} | rep={rep}"
                  + (" | keep_alive=0 (unload)" if is_last else ""))

            t0 = time.time()
            resp, err = call_with_retry(
                host=host, tag=tag, prompt=pr["text"], img_b64=img_b64,
                options=options, keep_alive=keep_alive,
                timeout=shared["timeout_sec"], system=m.get("system"),
                image_before_text=m.get("image_before_text", True),
            )
            wall = time.time() - t0

            if err:
                n_err += 1
                text = ""
                metrics = {"total_duration_ms": 0, "load_duration_ms": 0,
                           "prompt_eval_count": 0, "eval_count": 0, "eval_duration_ms": 0}
                print(f"      ERROR: {err}")
            else:
                text = resp.get("message", {}).get("content", "")
                metrics = {
                    "total_duration_ms": ns_to_ms(resp.get("total_duration")),
                    "load_duration_ms": ns_to_ms(resp.get("load_duration")),
                    "prompt_eval_count": resp.get("prompt_eval_count", 0),
                    "eval_count": resp.get("eval_count", 0),
                    "eval_duration_ms": ns_to_ms(resp.get("eval_duration")),
                }
                print(f"      {wall:.1f}s | prompt_eval={metrics['prompt_eval_count']} "
                      f"eval={metrics['eval_count']} | {text[:70].replace(chr(10), ' ')}...")

            record = {
                "run_id": run_id,
                "model_alias": alias,
                "model_tag": tag,
                "image": str(img).replace("\\", "/"),
                "image_sent": str(sent_path).replace("\\", "/"),
                "prompt_id": pr["id"],
                "prompt_text": pr["text"],
                "repeat_index": rep,
                "options": options,
                "response": text,
                "metrics": metrics,
                "error": err,
                "wall_sec": round(wall, 2),
                "timestamp": datetime.datetime.now().astimezone().isoformat(),
            }
            # 스펙 §7-6: 호출 직후 즉시 append + flush
            with out_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
                f.flush()

        # 안전망: keep_alive=0 이 반영되지 않았을 경우를 대비
        ollama_stop(tag)
        print(f"=== [{alias}] unloaded ===\n")

    print(f"완료: {done}/{total} (에러 {n_err}건)")
    print(f"결과: {out_path}")
    print(f"리포트: python src/report.py --raw {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
