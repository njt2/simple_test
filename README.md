# 로컬 VLM 비교 실험 환경

로컬 PC에서 오픈소스 VLM을 **번갈아 로드**해 동일한 (이미지 + 텍스트) 입력에 대한
응답 품질을 비교하는 실험 환경. RTX 4060 8GB 제약을 전제로 구성했다.

## 3줄 사용법

1. **이미지 넣기** — 비교할 이미지를 `data/images/` 에 넣는다 (png/jpg/jpeg/webp/bmp/gif).
2. **실행** — `.venv\Scripts\python.exe src\run_vlm.py` 실행 후 `.venv\Scripts\python.exe src\report.py`
3. **결과 보기** — 비교표는 `results/report.md`, 원본 JSONL은 `results/raw/<run_id>.jsonl`

```powershell
# 전체 흐름 (프로젝트 루트에서)
.venv\Scripts\python.exe src\run_vlm.py --dry-run     # 실행될 조합 확인
.venv\Scripts\python.exe src\run_vlm.py               # 실제 실행
.venv\Scripts\python.exe src\report.py                # 비교 리포트 생성
```

## 현재 상태 ⚠

| 모델 | 태그 | vision 동작 |
|---|---|---|
| `qwen3vl` | `qwen3-vl:4b` | **정상** |
| `gemma4e2b` | `gemma4:e2b` | **미동작** — 이미지를 받고도 내용을 인식하지 못함 |

`gemma4:e2b`는 순백색 이미지에도 "격자/표"를 묘사하는 등 시각 정보가 디코딩되지 않는다.
동일 코드로 `qwen3-vl:4b`는 단색 색상 인식 4/4, 스모크 테스트 전 항목을 통과한다.
진단 과정과 근거는 [SETUP_LOG.md](SETUP_LOG.md) §2.6 참조. **미해결 상태다.**

→ 지금 당장 유효한 결과를 얻으려면 `--models qwen3vl` 로 한정해 실행할 것.

## 명령 옵션

```powershell
.venv\Scripts\python.exe src\run_vlm.py `
  --config config\models.json `
  --prompts prompts\prompts.json `
  --images data\images `
  --out results\raw `
  [--models qwen3vl,gemma4e2b] `   # 특정 모델만
  [--repeat 1] `                   # 조합당 반복 횟수
  [--dry-run]                      # 호출 없이 조합만 출력
```

```powershell
.venv\Scripts\python.exe src\report.py `
  [--raw results\raw] `   # 파일 또는 디렉터리(기본: 가장 최근 JSONL)
  [--all] `               # 디렉터리 내 모든 JSONL 합쳐서 리포트
  [--out results\report.md]
```

## 구조

```
local_ai/
├── local_ai_config.md      # 작업 지시서 (원본 스펙)
├── SETUP_LOG.md            # 모든 명령/출력/게이트 판정 기록
├── README.md               # 이 문서
├── config/models.json      # 모델별 설정 (모델 추가는 여기 배열에 append)
├── prompts/prompts.json    # 프롬프트 세트 (describe / ocr / structured)
├── data/images/            # 입력 이미지 — 여기에 넣는다
│   └── _smoke.png          # 스모크 테스트용 (빨간 사각형/파란 원/텍스트)
├── src/
│   ├── run_vlm.py          # 실행 러너
│   └── report.py           # 비교 리포트 생성
├── scripts/
│   ├── make_test_image.py  # 스모크 이미지 재생성
│   ├── measure_vram.py     # 모델별 VRAM 실측 (텍스트/이미지 각각)
│   ├── diag_vision.py      # vision 미동작 1차 진단
│   ├── diag_vision2.py     # vision 미동작 2차 격리 (단색/포맷/엔드포인트)
│   └── show_results.py     # 최근 JSONL 응답 전문 덤프
└── results/
    ├── raw/<run_id>.jsonl  # 한 호출 = 한 줄
    └── report.md           # 비교표
```

## 설계상 지켜야 할 것

- **`num_ctx`는 두 모델에 동일하게 8192.** 다르게 주면 비교가 무효다.
  모델 내장 최대치(qwen3-vl 262144 / gemma4 131072)로 두면 KV 캐시만으로 8GB가 소진된다.
- **루프 순서는 모델 → 이미지 → 프롬프트.** 모델이 최외곽이라 모델당 1회만 로드된다.
  각 모델의 마지막 호출은 `keep_alive: 0`, 이후 `ollama stop`으로 확실히 내린다.
- **thinking은 두 모델 모두 비활성**(`system: null`). 한쪽만 켜면 비교가 무의미하다.
- 속도는 이 실험의 측정 대상이 아니다. **느린 것은 실패가 아니므로** 속도를 이유로
  양자화 급을 낮추거나 모델을 바꾸지 않는다.

## 모델 추가

`config/models.json`의 `models` 배열에 항목만 추가하면 된다. 러너에 하드코딩된 태그는 없다.

```json
{
  "alias": "gemma4e4b",
  "tag": "gemma4:e4b",
  "image_before_text": true,
  "options": { "temperature": 1.0, "top_p": 0.95, "top_k": 64 },
  "system": null
}
```

## 환경

| 항목 | 값 |
|---|---|
| OS | Windows 11 Home (native, WSL 아님) |
| GPU | RTX 4060 8188 MiB / Driver 572.70 / CUDA 12.8 |
| Ollama | 0.32.5 |
| Python | 3.14.4 (`.venv`) |
| 의존성 | `requests`, `pillow` 만 (torch/transformers 없음 — 추론은 Ollama가 담당) |
