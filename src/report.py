"""JSONL 결과 -> 사람이 읽는 비교표 (local_ai_config.md Phase 7).

핵심 요구사항: (이미지, 프롬프트) 조합별로 모델들을 **나란히** 놓는다.
모델별로 섹션을 나누면 비교가 불가능하므로 반드시 조합 기준으로 묶는다.

- 응답이 200자를 넘으면 표에는 요약을 넣고 전문은 <details>로 아래에 붙인다.
- structured 프롬프트는 응답이 유효한 JSON으로 파싱되는지 PASS/FAIL 자동 판정한다.
  (지시 준수도의 객관 지표)
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys
from collections import OrderedDict

ROOT = pathlib.Path(__file__).resolve().parent.parent
SUMMARY_LIMIT = 200

# ```json ... ``` 로 감싸 오는 경우가 흔하므로 펜스를 벗겨내고 판정한다.
FENCE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.DOTALL)


def json_verdict(text: str) -> str:
    """structured 프롬프트 지시 준수도 판정.

    PASS      : 응답 전체가 그대로 유효한 JSON
    PASS(fenced): 코드펜스만 벗기면 유효한 JSON (지시는 '다른 말 붙이지 마'였으므로 구분)
    FAIL      : 그 외
    """
    if not text or not text.strip():
        return "FAIL"
    try:
        json.loads(text)
        return "PASS"
    except Exception:
        pass
    m = FENCE.match(text)
    if m:
        try:
            json.loads(m.group(1))
            return "PASS(fenced)"
        except Exception:
            pass
    return "FAIL"


def cell(text: str) -> str:
    """표 셀용 1줄 문자열. 파이프와 개행이 표를 깨뜨리므로 치환한다."""
    s = " ".join((text or "").split()).replace("|", "\\|")
    if len(s) > SUMMARY_LIMIT:
        s = s[:SUMMARY_LIMIT] + " …"
    return s or "*(빈 응답)*"


def load_records(paths: list[pathlib.Path]) -> list[dict]:
    recs: list[dict] = []
    for p in paths:
        with p.open(encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    recs.append(json.loads(line))
    return recs


def main() -> int:
    ap = argparse.ArgumentParser(description="VLM 비교 리포트 생성")
    ap.add_argument("--raw", type=pathlib.Path, default=ROOT / "results" / "raw",
                    help="JSONL 파일 또는 디렉터리. 디렉터리면 가장 최근 파일 1개를 쓴다.")
    ap.add_argument("--all", action="store_true",
                    help="--raw가 디렉터리일 때 모든 JSONL을 합쳐서 리포트")
    ap.add_argument("--out", type=pathlib.Path, default=ROOT / "results" / "report.md")
    args = ap.parse_args()

    if args.raw.is_dir():
        files = sorted(args.raw.glob("*.jsonl"))
        if not files:
            print(f"[error] JSONL이 없다: {args.raw}", file=sys.stderr)
            return 2
        paths = files if args.all else [files[-1]]
    else:
        paths = [args.raw]

    recs = load_records(paths)
    if not recs:
        print("[error] 레코드가 비어 있다", file=sys.stderr)
        return 2

    # 등장 순서를 보존하며 모델 목록 확보 (config 순서 = 표 컬럼 순서)
    models = list(OrderedDict.fromkeys(r["model_alias"] for r in recs))

    # (image, prompt_id) -> alias -> [records]
    groups: "OrderedDict[tuple[str, str], dict[str, list[dict]]]" = OrderedDict()
    prompt_text: dict[str, str] = {}
    for r in recs:
        key = (r["image"], r["prompt_id"])
        groups.setdefault(key, {}).setdefault(r["model_alias"], []).append(r)
        prompt_text.setdefault(r["prompt_id"], r["prompt_text"])

    L: list[str] = []
    L.append("# VLM 비교 리포트")
    L.append("")
    L.append(f"- 원본: {', '.join(p.name for p in paths)}")
    L.append(f"- 레코드 수: {len(recs)}")
    L.append(f"- 모델: {', '.join(models)}")
    L.append(f"- run_id: {', '.join(sorted({r['run_id'] for r in recs}))}")
    opts = {r["model_alias"]: r["options"] for r in recs}
    L.append("")
    L.append("| 모델 | options |")
    L.append("|---|---|")
    for m in models:
        L.append(f"| {m} | `{json.dumps(opts.get(m, {}), ensure_ascii=False)}` |")
    L.append("")

    # ---- 요약: 지시 준수도 (structured) ----
    struct = [r for r in recs if r["prompt_id"] == "structured"]
    if struct:
        L.append("## 요약 — `structured` 지시 준수도 (유효 JSON 출력 여부)")
        L.append("")
        L.append("| 모델 | PASS | PASS(fenced) | FAIL | 총 |")
        L.append("|---|---|---|---|---|")
        for m in models:
            rows = [r for r in struct if r["model_alias"] == m]
            v = [json_verdict(r["response"]) for r in rows]
            L.append(f"| {m} | {v.count('PASS')} | {v.count('PASS(fenced)')} | {v.count('FAIL')} | {len(v)} |")
        L.append("")

    # ---- 본문: (이미지, 프롬프트) 조합별 나란히 비교 ----
    current_image = None
    details: list[str] = []

    for (image, pid), by_model in groups.items():
        if image != current_image:
            current_image = image
            L.append("")
            L.append(f"## {image}")
        L.append("")
        L.append(f"### prompt: `{pid}`")
        L.append(f"> {prompt_text[pid]}")
        L.append("")

        header = "| | " + " | ".join(models) + " |"
        sep = "|---|" + "---|" * len(models)
        L.append(header)
        L.append(sep)

        def row(label: str, fn) -> None:
            vals = []
            for m in models:
                rows = by_model.get(m, [])
                vals.append(fn(rows) if rows else "—")
            L.append(f"| {label} | " + " | ".join(vals) + " |")

        def resp_cell(rows: list[dict]) -> str:
            r = rows[0]
            if r.get("error"):
                return f"**ERROR** `{cell(r['error'])}`"
            full = r["response"] or ""
            s = cell(full)
            if len(" ".join(full.split())) > SUMMARY_LIMIT:
                anchor = f"{r['model_alias']}-{pid}-{pathlib.Path(image).stem}"
                details.append(
                    f"<details>\n<summary>전문 — {r['model_alias']} / {pid} / "
                    f"{pathlib.Path(image).name}</summary>\n\n```\n{full}\n```\n\n</details>\n"
                )
                s += f" <br>*(전문은 아래 접기 `{anchor}`)*"
            return s

        row("응답", resp_cell)
        row("prompt_eval_count", lambda rows: str(rows[0]["metrics"]["prompt_eval_count"]))
        row("eval_count", lambda rows: str(rows[0]["metrics"]["eval_count"]))
        row("total_duration", lambda rows: f"{rows[0]['metrics']['total_duration_ms']/1000:.1f}s")

        if pid == "structured":
            row("유효 JSON", lambda rows: json_verdict(rows[0]["response"]))

        if any(len(v) > 1 for v in by_model.values()):
            row("repeat 수", lambda rows: str(len(rows)))

    if details:
        L.append("")
        L.append("---")
        L.append("")
        L.append("## 응답 전문")
        L.append("")
        L.extend(details)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"리포트 생성: {args.out}")
    print(f"  조합 {len(groups)}개 / 레코드 {len(recs)}개 / 모델 {models}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
