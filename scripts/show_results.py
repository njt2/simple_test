"""최근 JSONL 결과의 응답 전문을 콘솔로 덤프한다 (로그 기록/검토용)."""

from __future__ import annotations

import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    raw_dir = ROOT / "results" / "raw"
    files = sorted(raw_dir.glob("*.jsonl"))
    if not files:
        print("no jsonl", file=sys.stderr)
        return 2
    target = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else files[-1]
    limit = int(sys.argv[2]) if len(sys.argv) > 2 else 900

    print(f"FILE: {target.name}")
    for line in target.open(encoding="utf-8"):
        r = json.loads(line)
        m = r["metrics"]
        print("=" * 72)
        print(f"{r['model_alias']} / {r['prompt_id']} | "
              f"pec={m['prompt_eval_count']} eval={m['eval_count']} "
              f"total={m['total_duration_ms']/1000:.1f}s err={r['error']}")
        print("-" * 72)
        print(r["response"][:limit])
    return 0


if __name__ == "__main__":
    sys.exit(main())
