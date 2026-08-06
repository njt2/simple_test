# local_ai_config.md — 로컬 VLM 비교 실험 환경 구성 스펙

> 이 문서는 **Claude Code가 읽고 스스로 환경을 구성하기 위한 작업 지시서**다.
> 사람이 읽는 설명서가 아니라 실행 스펙이므로, 각 Phase의 **게이트(Gate)를 통과하지 못하면 다음 Phase로 넘어가지 말 것.**

---

## 0. 목표와 범위

### 목표
로컬 PC에서 오픈소스 VLM 2종을 **번갈아 로드**하여, 동일한 (이미지 + 텍스트) 입력에 대한 응답 품질을 비교할 수 있는 재현 가능한 실험 환경을 구축한다.

### 대상 모델 (1차)
| 별칭 | Ollama 태그 | 비고 |
|---|---|---|
| `qwen3vl` | `qwen3-vl:4b` | 8GB VRAM 제약으로 8b 대신 4b 선택 |
| `gemma4e2b` | `gemma4:e2b` | Per-Layer Embeddings 구조라 파일 크기가 파라미터 수 대비 큼 |

`gemma4:e4b`는 **이번 범위에서 제외**한다 (8GB VRAM에 전량 적재 불가). 단, 설정 파일 구조는 모델을 나중에 추가할 수 있도록 확장 가능하게 만들 것.

### 하드웨어 전제
- GPU: NVIDIA RTX 4060 **8GB VRAM**
- 이 8GB 제약이 이 문서 전반의 모든 설계 결정의 근거다. 임의로 컨텍스트 길이나 모델 크기를 키우지 말 것.

### 이 실험이 측정하는 것 / 측정하지 않는 것
- **측정한다**: 동일 입력에 대한 응답 내용의 정확성·구체성·지시 준수도
- **측정하지 않는다**: 처리량(throughput), 절대 지연시간 최적화
- 따라서 **CPU 오프로딩이 발생해도 실험은 유효하다.** 속도가 느린 것은 실패가 아니다. 속도를 이유로 양자화 급을 낮추거나 모델을 바꾸지 말 것.

---

## 1. Claude Code 행동 규칙 (필수 준수)

1. **실측하지 않은 수치를 문서나 로그에 쓰지 말 것.** VRAM 사용량, 응답 속도 등은 반드시 명령 출력으로 확인한 값만 기록한다. 추정값을 쓸 경우 `(추정)`을 명시한다.
2. **모든 셸 명령과 그 출력을 `SETUP_LOG.md`에 append 한다.** 실패한 명령도 반드시 기록한다. 실패를 숨기고 우회하지 말 것.
3. **네트워크 다운로드를 수반하는 작업(Ollama 설치, `ollama pull`)은 실행 전에 사용자에게 예상 용량을 알리고 승인을 받는다.** 총 다운로드는 약 11GB 예상.
4. **게이트 실패 시 다음 Phase로 진행하지 말고 사용자에게 보고한다.** 스스로 판단해 스펙을 변경하지 말 것.
5. 기존 파일을 덮어쓰기 전에 존재 여부를 확인한다.
6. `sudo`가 필요한 작업은 실행하지 말고 사용자에게 명령어를 제시한다.

---

## 2. Phase 0 — 환경 확인

### 작업
아래를 순서대로 실행하고 결과를 `SETUP_LOG.md`에 기록한다.

```bash
# OS 판별
uname -a 2>/dev/null || ver

# GPU 및 드라이버
nvidia-smi

# VRAM만 명시적으로
nvidia-smi --query-gpu=name,memory.total,memory.used,driver_version --format=csv

# 디스크 여유 공간
df -h .

# 시스템 RAM
free -h 2>/dev/null || wmic OS get FreePhysicalMemory
```

### OS 분기 처리
`uname` 결과에 따라 이후 Phase의 설치 방식이 달라진다. **어느 경로인지 판별하고 `SETUP_LOG.md`에 명시한 뒤 진행할 것.**

- **Linux (native)**: 표준 경로
- **WSL2 on Windows**: `nvidia-smi`가 WSL 안에서 동작하는지 반드시 확인. 동작하지 않으면 Windows 호스트에 Ollama를 설치하고 WSL에서 `http://<host-ip>:11434`로 접속하는 구성이 필요 → 이 경우 사용자에게 보고 후 결정
- **Windows (native)**: Ollama Windows 설치본 사용, Python은 `py -3` 사용

### Gate 0
- [ ] `nvidia-smi`가 정상 출력되고 GPU가 RTX 4060으로 확인됨
- [ ] VRAM total이 8GB 내외로 확인됨
- [ ] 디스크 여유 공간 20GB 이상
- [ ] OS 경로가 위 3가지 중 하나로 확정됨

**하나라도 실패 시 중단하고 보고.**

---

## 3. Phase 1 — Ollama 설치 및 검증

### 이미 설치되어 있는지 먼저 확인
```bash
ollama --version
curl -s http://localhost:11434/api/version
```

버전이 나오고 API가 응답하면 **설치를 건너뛴다.**

### 미설치 시 (Linux/WSL2)
사용자 승인 후:
```bash
curl -fsSL https://ollama.com/install.sh | sh
```

Windows native면 사용자에게 https://ollama.com/download 에서 설치본을 받아 설치하도록 안내하고 대기한다.

### 서버 기동 확인
```bash
# 서비스가 안 떠 있으면
ollama serve &   # 또는 systemctl --user start ollama

sleep 3
curl -s http://localhost:11434/api/version
```

### Gate 1
- [ ] `ollama --version` 출력 확보
- [ ] `curl http://localhost:11434/api/version`이 JSON 응답
- [ ] 응답한 Ollama 버전을 `SETUP_LOG.md`에 기록

---

## 4. Phase 2 — 모델 다운로드 및 VRAM 실측 (핵심 게이트)

이 Phase가 이 문서에서 가장 중요하다. **8GB에 실제로 올라가는지가 여기서 결정된다.**

### 4.1 다운로드
사용자 승인 후 순서대로:
```bash
ollama pull qwen3-vl:4b     # 약 3.3GB
ollama pull gemma4:e2b      # 약 7.2GB
ollama list
```

### 4.2 모델이 실제로 어떤 파라미터를 갖고 있는지 확인
**내가(문서 작성자가) 준 샘플링 값을 그대로 신뢰하지 말고, 모델에 내장된 기본값을 직접 조회하라.**

```bash
ollama show qwen3-vl:4b
ollama show qwen3-vl:4b --parameters
ollama show qwen3-vl:4b --template

ollama show gemma4:e2b
ollama show gemma4:e2b --parameters
ollama show gemma4:e2b --template
```

출력에서 아래를 확인해 `SETUP_LOG.md`에 표로 정리한다:
- quantization (둘 다 Q4_K_M인지 — **양자화 급이 다르면 비교 결과가 오염된다**)
- 내장 기본 temperature / top_p / top_k
- vision 지원 여부 (capabilities에 `vision` 포함 확인)
- context length

### 4.3 VRAM 실측 (모델별로 각각)

각 모델에 대해 **텍스트 전용 호출 1회, 이미지 포함 호출 1회**를 하고 각각 `ollama ps`를 확인한다. 이미지가 들어가면 vision 인코더와 이미지 토큰만큼 사용량이 늘어나므로, **텍스트만으로 측정한 값을 근거로 판단하면 안 된다.**

```bash
# 1) 텍스트 전용
curl -s http://localhost:11434/api/chat -d '{
  "model": "gemma4:e2b",
  "messages": [{"role":"user","content":"Say hello in one word."}],
  "stream": false,
  "keep_alive": "5m",
  "options": {"num_ctx": 8192}
}' | head -c 500

ollama ps
nvidia-smi --query-gpu=memory.used --format=csv

# 2) 이미지 포함 (Phase 3에서 만든 테스트 이미지 사용, 아래 4.4 참조)
```

`ollama ps`의 `PROCESSOR` 컬럼을 반드시 기록한다:
- `100% GPU` → 전량 GPU 적재 성공
- `NN%/MM% CPU/GPU` → 부분 오프로딩. **이것은 실패가 아니다.** 특히 gemma4 E2B는 Per-Layer Embeddings 테이블이 크지만 룩업 전용이라 CPU에 남아도 연산 손실이 작다. 그대로 진행한다.

### 4.4 컨텍스트 길이 정책
- 기본값: `num_ctx: 8192`
- OOM 또는 오프로딩 비율이 과도하면 `4096`으로 낮춘다.
- **절대 128K(모델 최대치)로 두지 말 것.** KV 캐시만으로 8GB가 소진된다.
- **두 모델에 동일한 `num_ctx`를 적용한다.** 다르게 주면 비교가 무효다.

VRAM이 부족하면 아래 레버를 순서대로 시도하고, 각각 적용 전후 `ollama ps`를 기록한다:
1. `num_ctx`를 8192 → 4096
2. 환경변수 `OLLAMA_FLASH_ATTENTION=1`
3. 환경변수 `OLLAMA_KV_CACHE_TYPE=q8_0`

> 주의: 2, 3번 환경변수는 Ollama 버전에 따라 지원 여부가 다르다. 적용 후 실제로 효과가 있었는지 `ollama ps` 출력 차이로 검증하고, 효과가 없으면 "미적용/무효과"로 기록할 것. 효과를 가정하지 말 것.

### 4.5 모델 언로드 확인
```bash
ollama stop gemma4:e2b
ollama ps          # 목록이 비어야 함
nvidia-smi --query-gpu=memory.used --format=csv
```

**순차 로드 실험의 전제가 "확실한 언로드"다.** 언로드가 안 되면 두 모델이 동시에 VRAM을 점유해 OOM이 난다. 여기서 반드시 검증한다.

### Gate 2
- [ ] 두 모델 모두 `ollama list`에 존재
- [ ] 두 모델의 quantization이 동일 (다르면 사용자에게 보고)
- [ ] 두 모델 모두 capabilities에 `vision` 포함
- [ ] 두 모델 각각 텍스트 호출 성공 + `ollama ps` 출력 기록
- [ ] `ollama stop` 후 VRAM이 실제로 회수됨을 `nvidia-smi`로 확인

---

## 5. Phase 3 — 프로젝트 스캐폴드

### 디렉터리 구조
```
vlm-compare/
├── local_ai_config.md          # 이 문서
├── SETUP_LOG.md                # 모든 명령/출력 기록
├── config/
│   └── models.json             # 모델별 설정
├── data/
│   └── images/                 # 입력 이미지 (사용자가 채움)
├── prompts/
│   └── prompts.json            # 프롬프트 세트
├── src/
│   ├── run_vlm.py              # 실행 러너
│   └── report.py               # 비교 리포트 생성
└── results/
    ├── raw/                    # JSONL 원본 결과
    └── report.md               # 사람이 읽는 비교표
```

### Python 환경
```bash
python3 --version    # 3.10+ 필요
python3 -m venv .venv
source .venv/bin/activate       # Windows: .venv\Scripts\activate
pip install requests pillow
```

`requests`와 `pillow`만 쓴다. **transformers, torch, vllm 등 무거운 의존성을 설치하지 말 것.** Ollama가 추론을 담당하므로 클라이언트는 HTTP 호출만 하면 된다.

`pillow`는 이미지 리사이즈와 메타데이터 확인 용도로만 쓴다.

### 테스트 이미지 생성
사용자 이미지가 아직 없어도 스모크 테스트가 가능하도록, 텍스트가 들어간 간단한 PNG를 생성한다:
```python
# scripts/make_test_image.py
from PIL import Image, ImageDraw
img = Image.new("RGB", (640, 480), "white")
d = ImageDraw.Draw(img)
d.rectangle([50, 50, 300, 200], outline="red", width=5)
d.ellipse([350, 250, 550, 420], fill="blue")
d.text((60, 220), "VLM SMOKE TEST 12345", fill="black")
img.save("data/images/_smoke.png")
```
→ 이 이미지는 "빨간 사각형 / 파란 원 / 특정 숫자열"이라는 **정답이 명확한** 입력이므로, 모델이 이미지를 실제로 보고 있는지 검증하는 데 쓴다.

### Gate 3
- [ ] 디렉터리 구조 생성 완료
- [ ] venv 활성화 및 `requests`, `pillow` 설치 확인 (`pip list`)
- [ ] `data/images/_smoke.png` 생성 확인

---

## 6. Phase 4 — 설정 파일

### `config/models.json`
```json
{
  "ollama_host": "http://localhost:11434",
  "shared": {
    "num_ctx": 8192,
    "timeout_sec": 300,
    "keep_alive_between_calls": "10m",
    "keep_alive_after_model_done": 0
  },
  "models": [
    {
      "alias": "qwen3vl",
      "tag": "qwen3-vl:4b",
      "image_before_text": true,
      "options": {
        "temperature": 0.7,
        "top_p": 0.8,
        "top_k": 20
      },
      "system": null,
      "notes": "샘플링 값은 Phase 4.2의 'ollama show --parameters' 실측 결과로 교체할 것"
    },
    {
      "alias": "gemma4e2b",
      "tag": "gemma4:e2b",
      "image_before_text": true,
      "options": {
        "temperature": 1.0,
        "top_p": 0.95,
        "top_k": 64
      },
      "system": null,
      "notes": "Gemma 4 공식 권장 샘플링. system에 '<|think|>' 토큰을 넣으면 thinking 모드가 켜짐 — 비교 공정성을 위해 기본은 null(비활성) 유지"
    }
  ]
}
```

### 중요한 두 가지 모델별 특성

**1) 이미지-텍스트 순서**
Gemma 4 공식 문서는 멀티모달 입력에서 **이미지/오디오를 텍스트보다 앞에 배치**하라고 권고한다. Qwen3-VL도 동일 순서로 두어 조건을 통일한다. `image_before_text: true`가 이 의미이며, Ollama `/api/chat`에서는 메시지 객체의 `images` 배열과 `content`가 함께 전달되므로 실제로는 순서 제어가 제한적이다. **구현 시 프롬프트 텍스트 앞에 개행을 두는 정도로 처리하고, 이 제약을 `SETUP_LOG.md`에 명시할 것.** 가능하다면 `ollama show --template`로 실제 템플릿에서 이미지 플레이스홀더 위치를 확인해 기록한다.

**2) thinking 모드**
Gemma 4는 시스템 프롬프트 시작에 `<|think|>` 토큰을 넣어 thinking을 활성화한다. Qwen3-VL도 thinking 태그를 지원한다.
→ **1차 실험에서는 두 모델 모두 thinking을 끈다.** 한쪽만 켜면 비교가 무의미하다. thinking 비교는 별도 실험 축으로 분리한다.

### `prompts/prompts.json`
```json
[
  {
    "id": "describe",
    "text": "이 이미지에 보이는 것을 객체, 색, 위치를 포함해 구체적으로 설명해줘."
  },
  {
    "id": "ocr",
    "text": "이 이미지에 있는 모든 텍스트와 숫자를 그대로 옮겨 적어줘. 없으면 '없음'이라고만 답해."
  },
  {
    "id": "structured",
    "text": "이 이미지의 내용을 JSON으로만 출력해. 다른 말은 붙이지 마. 스키마: {\"objects\":[{\"name\":\"\",\"color\":\"\",\"position\":\"\"}],\"text_found\":[]}"
  }
]
```

`structured` 프롬프트는 **지시 준수도(instruction following)** 를 보는 축이다. 소형 모델 비교에서 응답 품질 차이가 가장 뚜렷하게 드러나는 지점이므로 반드시 포함한다.

### Gate 4
- [ ] `config/models.json`, `prompts/prompts.json` 생성
- [ ] Phase 2.2에서 조회한 실제 내장 파라미터와 config의 값이 다르면 그 차이를 `SETUP_LOG.md`에 기록 (config 값은 명시적 통제를 위해 유지)

---

## 7. Phase 5 — 러너 구현 (`src/run_vlm.py`)

### 설계 요구사항 (반드시 지킬 것)

1. **루프 순서는 `모델 → 이미지 → 프롬프트`.** 모델을 최외곽에 둬야 모델당 한 번만 로드된다. 이미지를 최외곽에 두면 모델이 매번 스왑되어 실험 시간이 몇 배로 늘어난다.
2. 한 모델의 모든 호출이 끝나면 **명시적으로 언로드**한다 (`keep_alive: 0`으로 마지막 호출 또는 `ollama stop`). 8GB에서는 이게 없으면 두 번째 모델 로드 시 OOM이다.
3. 호출은 Ollama **native API (`/api/chat`)** 를 쓴다. OpenAI 호환 `/v1/chat/completions`는 `keep_alive` 제어가 안 되므로 부적합하다.
4. 이미지는 base64 문자열을 `messages[].images` 배열에 넣는다. **`data:image/png;base64,` 접두사를 붙이지 않는다** (native API는 순수 base64를 받는다).
5. `stream: false`로 한 번에 받는다.
6. 결과는 **한 호출 = 한 줄 JSONL**로 즉시 append 한다. 중간에 죽어도 결과가 보존되어야 한다.
7. 응답 외에 아래 메타데이터를 함께 저장한다: `total_duration`, `load_duration`, `prompt_eval_count`, `eval_count`, `eval_duration` (Ollama 응답에 포함됨). 품질 비교가 목적이지만 이미지 토큰 수(`prompt_eval_count`)는 두 모델의 이미지 처리 방식 차이를 해석하는 근거가 된다.
8. `--dry-run` 옵션: 실제 호출 없이 어떤 조합이 실행될지 목록만 출력.
9. 연결 오류 시 1회 재시도, 그 후에도 실패하면 해당 조합을 `error` 필드와 함께 기록하고 다음으로 넘어간다. **전체 실행을 중단하지 말 것.**
10. 이미지가 4MB를 넘으면 장변 1536px로 리사이즈해 별도 저장하고, 어느 파일을 실제로 보냈는지 결과에 기록한다.

### CLI 인터페이스
```bash
python src/run_vlm.py \
  --config config/models.json \
  --prompts prompts/prompts.json \
  --images data/images \
  --out results/raw \
  [--models qwen3vl,gemma4e2b] \
  [--repeat 1] \
  [--dry-run]
```

### JSONL 레코드 스키마
```json
{
  "run_id": "20260806-153000",
  "model_alias": "gemma4e2b",
  "model_tag": "gemma4:e2b",
  "image": "data/images/_smoke.png",
  "image_sent": "data/images/_smoke.png",
  "prompt_id": "ocr",
  "prompt_text": "...",
  "repeat_index": 0,
  "options": {"num_ctx": 8192, "temperature": 1.0, "top_p": 0.95, "top_k": 64},
  "response": "...",
  "metrics": {
    "total_duration_ms": 0,
    "load_duration_ms": 0,
    "prompt_eval_count": 0,
    "eval_count": 0,
    "eval_duration_ms": 0
  },
  "error": null,
  "timestamp": "2026-08-06T15:30:00+09:00"
}
```

### 참고 구현 (이 골격을 따를 것, 세부는 개선 가능)
```python
import base64, json, time, argparse, pathlib, datetime
import requests

def encode_image(path: pathlib.Path) -> str:
    return base64.b64encode(path.read_bytes()).decode("ascii")

def call_ollama(host, tag, prompt, img_b64, options, keep_alive, timeout):
    payload = {
        "model": tag,
        "messages": [{
            "role": "user",
            "content": prompt,
            "images": [img_b64],      # 접두사 없는 순수 base64
        }],
        "stream": False,
        "keep_alive": keep_alive,
        "options": options,
    }
    r = requests.post(f"{host}/api/chat", json=payload, timeout=timeout)
    r.raise_for_status()
    return r.json()

# 루프: 모델 최외곽 → 이미지 → 프롬프트
# 모델의 마지막 호출에서 keep_alive=0 으로 언로드
# 각 호출 직후 jsonl에 즉시 append
```

### Gate 5
- [ ] `--dry-run`이 예상 조합 수를 정확히 출력 (모델 2 × 이미지 N × 프롬프트 3)
- [ ] 코드에 하드코딩된 모델 태그가 없음 (전부 config에서 읽음)

---

## 8. Phase 6 — 스모크 테스트 (가장 중요한 검증)

### 실행
```bash
python src/run_vlm.py --images data/images/_smoke.png --repeat 1
```

### 검증 항목
스모크 이미지는 "빨간 사각형, 파란 원, VLM SMOKE TEST 12345"가 정답이다.

- [ ] **두 모델 모두 빨간 사각형과 파란 원을 언급하는가?**
  → 언급하지 않으면 **이미지가 모델에 전달되지 않은 것**이다. base64 인코딩, `images` 필드 위치, 모델의 vision capability를 재확인한다. 이것이 이 실험 전체에서 가장 흔한 실패 모드다.
- [ ] `ocr` 프롬프트에서 숫자 `12345`가 나오는가?
- [ ] `metrics.prompt_eval_count`가 텍스트 전용 호출보다 유의하게 큰가?
  → 이미지 토큰이 실제로 들어갔다는 정량적 증거다. 텍스트만으로 한 번 더 호출해 수치를 비교하고 `SETUP_LOG.md`에 기록한다.
- [ ] 실행 중 `ollama ps`를 별도 터미널에서 확인해, **한 시점에 모델이 하나만 로드되어 있는가?**
- [ ] 두 번째 모델 실행 시 OOM이 발생하지 않는가?

### Gate 6
위 5개 항목 전부 통과. **특히 이미지 전달 검증(1, 2번)을 통과하지 못한 상태로 Phase 7로 넘어가지 말 것.** 이미지가 전달되지 않은 채로 배치 실행하면 "두 모델이 비슷하게 엉뚱한 답을 한다"는 잘못된 결론이 나온다.

---

## 9. Phase 7 — 리포트 생성 (`src/report.py`)

### 요구사항
JSONL을 읽어 `results/report.md`를 생성한다. 구조는 **(이미지, 프롬프트) 조합별로 두 모델의 응답을 나란히** 놓는 형태다. 모델별로 섹션을 나누면 비교가 불가능하므로 반드시 조합 기준으로 묶는다.

```markdown
## data/images/_smoke.png

### prompt: ocr
> 이 이미지에 있는 모든 텍스트와 숫자를 그대로 옮겨 적어줘.

| | qwen3vl | gemma4e2b |
|---|---|---|
| 응답 | ... | ... |
| prompt_eval_count | 1234 | 1580 |
| eval_count | 45 | 62 |
| total_duration | 12.3s | 28.7s |
```

응답이 길면 표가 깨지므로, 200자를 넘으면 표에는 요약을 넣고 전문은 아래에 접기(`<details>`)로 붙인다.

`structured` 프롬프트에 대해서는 **응답이 유효한 JSON으로 파싱되는지 여부를 `PASS/FAIL`로 자동 판정**해 표에 추가한다. 이것이 지시 준수도의 객관 지표다.

### Gate 7
- [ ] `results/report.md`가 생성되고 두 모델 응답이 같은 표에 나란히 표시됨
- [ ] JSON 파싱 판정이 동작함

---

## 10. 최종 인수 체크리스트

Claude Code는 아래를 모두 확인한 뒤 사용자에게 완료 보고한다.

- [ ] `SETUP_LOG.md`에 Phase 0~7의 모든 명령과 출력이 기록됨 (실패 포함)
- [ ] 두 모델의 실제 quantization과 실측 VRAM 사용량이 `SETUP_LOG.md`에 표로 정리됨
- [ ] 스모크 테스트에서 두 모델 모두 이미지를 실제로 인식했음이 확인됨
- [ ] `python src/run_vlm.py --dry-run`부터 `python src/report.py`까지 한 번에 재현 가능
- [ ] `results/report.md` 샘플이 존재
- [ ] `README.md`에 3줄 사용법 기재 (이미지 넣는 위치 / 실행 명령 / 결과 위치)

### 사용자에게 보고할 내용
1. 두 모델의 실측 VRAM 사용량과 GPU/CPU 분할 비율
2. 스모크 테스트 응답 전문 (두 모델)
3. `num_ctx`를 8192로 유지했는지, 낮췄다면 그 이유
4. 미해결 이슈 또는 스펙과 달라진 부분

---

## 11. 트러블슈팅

| 증상 | 원인 후보 | 확인/조치 |
|---|---|---|
| 모델이 이미지를 전혀 언급하지 않음 | base64에 `data:` 접두사가 붙었거나 `images`가 잘못된 위치 | payload를 그대로 덤프해 `images`가 `messages[0]` 안에 있는지, 접두사가 없는지 확인 |
| `ollama ps`에 CPU 비율이 높음 | Per-Layer Embeddings 테이블이 VRAM 밖으로 밀림 | **정상 동작이다.** 그대로 진행하고 비율만 기록 |
| 두 번째 모델 로드 시 OOM | 첫 모델이 언로드되지 않음 | `keep_alive: 0` 적용 여부 확인, `ollama stop <tag>` 명시적 호출 추가 |
| 응답이 중간에 끊김 | `num_predict` 기본 제한 또는 num_ctx 초과 | `options.num_predict`를 명시적으로 1024 이상 지정 |
| 타임아웃 | CPU 오프로딩으로 prefill이 느림 | `timeout_sec`를 600까지 올린다. 속도 문제로 모델을 바꾸지 말 것 |
| `nvidia-smi`가 WSL에서 안 보임 | WSL GPU 패스스루 미설정 | 사용자에게 보고. Windows 호스트 Ollama + WSL 클라이언트 구성으로 전환 검토 |

---

## 12. 향후 확장 (이번 범위 외, 구조만 열어둘 것)

- `gemma4:e4b` 추가: `config/models.json`에 항목만 추가하면 되도록 구현. 8GB에서는 부분 오프로딩 전제.
- Qwen3.5 계열(vision이 코어 모델에 통합된 세대)과의 세대 맞춘 비교.
- thinking 모드 on/off를 실험 축으로 추가.
- 정답 라벨을 갖춘 이미지셋으로 자동 채점.
- DGX Spark 같은 대용량 메모리 환경으로 이전 시 BF16 원본 비교 (양자화 변수 제거).

