# SETUP_LOG.md — 로컬 VLM 비교 실험 환경 구축 로그

> `local_ai_config.md` 스펙에 따른 실행 기록. 모든 명령과 출력(실패 포함)을 시간순으로 append 한다.
> 수치는 전부 명령 출력에서 그대로 옮긴 실측값이며, 추정값에는 `(추정)`을 명시한다.

프로젝트 루트: `c:\Users\jongt\Desktop\claudeproj\local_ai`
(스펙의 `vlm-compare/`에 해당. `local_ai_config.md`가 이미 이 디렉터리에 있으므로 여기를 루트로 잡음.)

---

## Phase 0 — 환경 확인

### 0.1 OS 판별

명령:
```powershell
[System.Environment]::OSVersion.VersionString
(Get-CimInstance Win32_OperatingSystem).Caption
```
출력:
```
Microsoft Windows NT 10.0.26200.0
Microsoft Windows 11 Home
```

**OS 경로 확정: `Windows (native)`**
- WSL2가 아니라 Windows 네이티브에서 직접 구성한다.
- Ollama는 Windows 설치본을 사용한다(이미 설치되어 있음 — Phase 1 참조).
- Python은 `py -3`을 사용한다.

### 0.2 GPU 및 드라이버

명령:
```powershell
nvidia-smi
```
출력(발췌):
```
Thu Aug  6 23:08:39 2026
NVIDIA-SMI 572.70   Driver Version: 572.70   CUDA Version: 12.8
GPU 0: NVIDIA GeForce RTX 4060      WDDM   00000000:01:00.0  On
0%   51C   P5   N/A / 115W |   6285MiB /  8188MiB |  16%  Default
```

명령:
```powershell
nvidia-smi --query-gpu=name,memory.total,memory.used,driver_version --format=csv
```
출력:
```
name, memory.total [MiB], memory.used [MiB], driver_version
NVIDIA GeForce RTX 4060, 8188 MiB, 6430 MiB, 572.70
```

| 항목 | 실측값 |
|---|---|
| GPU | NVIDIA GeForce RTX 4060 |
| VRAM total | 8188 MiB (약 8.0 GB) |
| VRAM used (측정 시점, 유휴 아님) | 6430 MiB |
| Driver | 572.70 |
| CUDA | 12.8 |
| Driver-Model | WDDM |

#### ⚠ 관측된 이슈 — 측정 시점의 VRAM 오염
`nvidia-smi`의 프로세스 목록에서 아래가 GPU를 점유하고 있었다. **Phase 2의 VRAM 실측 전에 반드시 정리해야 한다.**

- `PID 24368  C  ...ollama\lib\ollama\llama-server.exe` — Ollama가 이미 다른 모델(`qwen2.5-coder:7b`, 5.0 GB)을 로드 중
- `PID 21420  C+G  ...\LM Studio\LM Studio.exe` — LM Studio 실행 중 (VRAM 점유 가능)
- 그 외 Edge/WebView2/Steam/Claude/VS Code 등 다수의 `C+G` (그래픽) 프로세스

WDDM 모드에서는 데스크톱 앱들이 상시로 수백 MB~1GB대를 점유한다. 따라서 **모델 전용 VRAM은 `nvidia-smi`의 절대값이 아니라 `ollama ps`의 SIZE/PROCESSOR와 로드 전후 차분으로 판단한다.**

### 0.3 디스크 여유 공간

명령:
```powershell
Get-PSDrive C | Select-Object Name,Used,Free
```
출력:
```
Name Used_GB Free_GB
---- ------- -------
C      473.6   479.4
```
→ 479.4 GB 여유. 요구치 20GB 대비 충분.

### 0.4 시스템 RAM

명령:
```powershell
$os = Get-CimInstance Win32_OperatingSystem
$os.TotalVisibleMemorySize / $os.FreePhysicalMemory
```
출력:
```
Total RAM  : 31.6 GB
Free RAM   : 16.7 GB
```
→ CPU 오프로딩이 발생해도 수용 가능한 용량. (gemma4 E2B의 Per-Layer Embeddings가 CPU로 밀릴 경우 대비)

### Gate 0 판정

- [x] `nvidia-smi` 정상 출력, GPU가 **RTX 4060**으로 확인됨
- [x] VRAM total **8188 MiB ≈ 8GB** 확인됨
- [x] 디스크 여유 **479.4 GB** (≥ 20GB)
- [x] OS 경로 **Windows (native)** 로 확정

**Gate 0 → PASS**

---

## Phase 1 — Ollama 설치 및 검증

### 1.1 기존 설치 확인

명령:
```powershell
ollama --version
```
출력:
```
ollama version is 0.32.5
```

명령:
```powershell
Invoke-WebRequest -Uri http://localhost:11434/api/version -UseBasicParsing
```
출력:
```
{"version":"0.32.5"}
```

→ **이미 설치되어 있고 서버도 기동 중이므로 설치 단계를 건너뛴다.** (스펙 §3 "버전이 나오고 API가 응답하면 설치를 건너뛴다")
→ 네트워크 다운로드 없음. 사용자 승인 불필요.

### 1.2 현재 로드 상태 및 보유 모델

명령:
```powershell
ollama ps
```
출력:
```
NAME                ID              SIZE      PROCESSOR    CONTEXT    UNTIL
qwen2.5-coder:7b    dae161e27b0e    5.0 GB    100% GPU     8192       25 minutes from now
```

명령:
```powershell
ollama list
```
출력:
```
NAME                 ID              SIZE      MODIFIED
qwen2.5-coder:14b    9ec8897f747e    9.0 GB    3 months ago
qwen2.5-coder:7b     dae161e27b0e    4.7 GB    3 months ago
```

관찰:
- 기존 용도(코딩 어시스턴트)로 쓰던 Ollama 환경이 이미 있다. VLM은 없다.
- `qwen2.5-coder:7b`가 100% GPU로 5.0GB를 점유 중 → **Phase 2 실측 전 `ollama stop` 필요.**
- 참고: 이 환경의 기본 컨텍스트가 이미 8192로 잡혀 있다(`CONTEXT` 컬럼). 스펙의 `num_ctx: 8192` 정책과 일치한다.

### Gate 1 판정

- [x] `ollama --version` 출력 확보 → `0.32.5`
- [x] `/api/version`이 JSON 응답 → `{"version":"0.32.5"}`
- [x] Ollama 버전 기록 완료 → **0.32.5**

**Gate 1 → PASS**

---

## Phase 2 — 모델 다운로드 및 VRAM 실측

### 2.0 다운로드 전 사전 확인 — 모델 태그 실존 여부

스펙에 적힌 태그가 실제로 Ollama 레지스트리에 존재하는지, 그리고 실제 다운로드 용량이 얼마인지를
**`ollama pull`을 실행하기 전에** 레지스트리 매니페스트 조회로 확인했다(수 KB 수준의 조회, 모델 다운로드 아님).

명령:
```powershell
Invoke-WebRequest -Uri "https://registry.ollama.ai/v2/library/<repo>/manifests/<tag>" `
  -Headers @{Accept='application/vnd.docker.distribution.manifest.v2+json'}
# 응답 JSON의 layers[].size 합계를 계산
```

출력:
```
library/qwen3-vl:4b          EXISTS   ~3.07 GB
library/gemma4:e2b           EXISTS   ~6.67 GB
library/gemma3:4b            EXISTS   ~3.11 GB    (참고용 조회)
library/qwen3-vl:8b          EXISTS   ~5.72 GB    (참고용 조회)
library/gemma3n:e2b          EXISTS   ~5.24 GB    (참고용 조회)
library/gemma3n:e4b          EXISTS   ~7.03 GB    (참고용 조회)
```

| 모델 | 태그 | 레지스트리 존재 | 매니페스트 기준 실제 용량 | 스펙 기재 용량 |
|---|---|---|---|---|
| qwen3vl | `qwen3-vl:4b` | 있음 | **3.07 GB** | 약 3.3GB |
| gemma4e2b | `gemma4:e2b` | 있음 | **6.67 GB** | 약 7.2GB |
| **합계** | | | **9.74 GB** | 약 11GB (스펙 §1-3) |

→ 스펙의 두 태그 모두 유효하다. 실제 다운로드 총량은 **약 9.74 GB**로, 스펙이 예고한 11GB보다 적다.
→ 디스크 여유 479GB 대비 문제 없음.

**사용자 승인 대기 지점 (스펙 §1-3): 총 약 9.74 GB 다운로드**
→ **사용자 승인 받음 ("둘 다 받기").** 아울러 VRAM 정리는 "`qwen2.5-coder:7b` 언로드"만 승인받았고,
   LM Studio 및 브라우저 등은 **사용자 지시에 따라 종료하지 않고 그대로 둔 상태에서 실측**했다.

### 2.1 실측 전 VRAM 정리

명령:
```powershell
nvidia-smi --query-gpu=memory.used --format=csv,noheader   # BEFORE
ollama stop qwen2.5-coder:7b
nvidia-smi --query-gpu=memory.used --format=csv,noheader   # AFTER
```
출력:
```
=== BEFORE stop ===
6443 MiB
NAME                ID              SIZE      PROCESSOR    CONTEXT    UNTIL
qwen2.5-coder:7b    dae161e27b0e    5.0 GB    100% GPU     8192       22 minutes from now

=== AFTER stop ===
NAME    ID    SIZE    PROCESSOR    CONTEXT    UNTIL
1577 MiB
```

**측정 기준선 확립: 6443 → 1577 MiB.**
- 모델 전용으로 회수된 양: 4866 MiB
- **비-Ollama 기준선(데스크톱 앱 + LM Studio 등) = 약 1552~1577 MiB**
- 따라서 모델 가용 VRAM ≈ 8188 − 1570 ≈ **6.6 GB**
- 이후 모든 VRAM 수치는 이 기준선을 빼고 해석한다.

### 2.2 다운로드 실행

명령:
```powershell
ollama pull qwen3-vl:4b
ollama pull gemma4:e2b
ollama list
```
출력:
```
NAME                 ID              SIZE      MODIFIED
gemma4:e2b           7fbdbf8f5e45    7.2 GB    28 seconds ago
qwen3-vl:4b          1343d82ebee3    3.3 GB    2 minutes ago
qwen2.5-coder:14b    9ec8897f747e    9.0 GB    3 months ago
qwen2.5-coder:7b     dae161e27b0e    4.7 GB    3 months ago
```
→ 두 모델 모두 정상 다운로드 (exit code 0). 실패한 명령 없음.

### 2.3 모델 내장 파라미터 실측 (`ollama show`)

명령: `ollama show <tag>` / `--parameters` / `--template`

**qwen3-vl:4b 출력:**
```
  Model
    architecture        qwen3vl
    parameters          4.4B
    context length      262144
    embedding length    2560
    quantization        Q4_K_M
  Capabilities
    completion / vision / tools / thinking
  Parameters
    temperature 1 / top_k 20 / top_p 0.95
```
템플릿: `{{ .Prompt }}`

**gemma4:e2b 출력:**
```
  Model
    architecture        gemma4
    parameters          5.1B
    context length      131072
    embedding length    1536
    quantization        Q4_K_M
    requires            0.20.0
  Capabilities
    completion / vision / audio / tools / thinking
  Parameters
    temperature 1 / top_k 64 / top_p 0.95
```
템플릿: `{{ .Prompt }}`

#### 실측 비교표

| 항목 | qwen3-vl:4b | gemma4:e2b | 판정 |
|---|---|---|---|
| architecture | qwen3vl | gemma4 | — |
| parameters | 4.4B | 5.1B | — |
| **quantization** | **Q4_K_M** | **Q4_K_M** | **동일 ✅ (비교 유효)** |
| 내장 context length | 262144 | 131072 | 둘 다 `num_ctx`로 8192 강제 |
| embedding length | 2560 | 1536 | — |
| vision capability | 있음 ✅ | 있음 ✅ | 둘 다 충족 |
| 그 외 capability | tools, thinking | tools, thinking, **audio** | — |
| 내장 temperature | 1 | 1 | — |
| 내장 top_k | 20 | 64 | — |
| 내장 top_p | 0.95 | 0.95 | — |
| requires | (없음) | Ollama ≥ 0.20.0 | 설치본 0.32.5로 충족 |

#### 스펙 config 초안과 실측 내장값의 차이 (Gate 4 기록 항목)

| 모델 | 항목 | 스펙 §6 초안 | 실측 내장값 | 조치 |
|---|---|---|---|---|
| qwen3vl | temperature | 0.7 | **1** | **실측값으로 교체** |
| qwen3vl | top_p | 0.8 | **0.95** | **실측값으로 교체** |
| qwen3vl | top_k | 20 | 20 | 동일, 유지 |
| gemma4e2b | temperature | 1.0 | 1 | 일치, 유지 |
| gemma4e2b | top_p | 0.95 | 0.95 | 일치, 유지 |
| gemma4e2b | top_k | 64 | 64 | 일치, 유지 |

**교체 근거:** 스펙 §6의 qwen3vl 항목 `notes`에 "샘플링 값은 Phase 4.2의 `ollama show --parameters`
실측 결과로 교체할 것"이라고 명시되어 있다. gemma4 쪽 notes는 "Gemma 4 공식 권장 샘플링"이라 유지가
전제이며, 실측값과도 일치했다. 결과적으로 **두 모델 모두 각자의 공식/내장 권장 샘플링을 쓰는** 일관된
설계가 된다.

#### 템플릿에서 이미지 플레이스홀더 위치 확인 (스펙 §6-1 요구사항)

`ollama show --template`은 **두 모델 모두 `{{ .Prompt }}`만 반환**했다. 이미지 플레이스홀더가 보이지 않는다.
`server.log`를 보면 이유가 나온다:

```
msg="template selection" model=.../qwen3-vl:4b selected=renderer_parser renderer=qwen3-vl-thinking
    parser=qwen3-vl-thinking go_template=null chat_template="[tools thinking completion vision]"
msg="template selection" model=.../gemma4:e2b  selected=renderer_parser renderer=gemma4
    parser=gemma4 go_template=null chat_template=null
```

→ Ollama 0.32.5는 이 두 모델에 대해 **Go 템플릿이 아니라 내장 renderer/parser**를 쓴다
(`go_template=null`). 따라서 **템플릿 문자열로는 이미지 위치를 확인할 수 없고, 클라이언트에서 제어할 수도 없다.**

**결론 / 제약 명시:** 스펙 §6-1이 요구한 "이미지를 텍스트 앞에" 배치는 **native API 레벨에서 제어 불가능**하다.
`messages[].images` 배열과 `content`가 한 메시지 객체에 함께 실리고, 실제 배치는 Ollama 내장 renderer가 결정한다.
러너(`src/run_vlm.py`)는 스펙 지시대로 **프롬프트 텍스트 앞에 개행 하나를 두는 선에서만** 처리한다
(`image_before_text: true`). **두 모델에 동일하게 적용되므로 비교 공정성에는 영향이 없다.**

### 2.4 VRAM 실측 — 텍스트 전용 / 이미지 포함 (스크립트: `scripts/measure_vram.py`)

`num_ctx = 8192` 고정, 스모크 이미지 640x480 PNG(8170 bytes) 사용.

```
--- BASELINE (모델 로드 전) ---
$ ollama ps    -> (비어 있음)
$ nvidia-smi memory.used -> 1552 MiB
```

**qwen3-vl:4b**
```
[text-only]  wall=7.3s  prompt_eval_count=16    eval_count=99   total_duration=5.3s  load_duration=4.0s
  response: 'hello'
--- 텍스트 전용 호출 직후 ---
NAME           ID              SIZE      PROCESSOR    CONTEXT    UNTIL
qwen3-vl:4b    1343d82ebee3    4.2 GB    100% GPU     8192       4 minutes from now
nvidia-smi memory.used -> 6715 MiB

[with-image] wall=4.8s  prompt_eval_count=1063  eval_count=127  total_duration=2.8s  load_duration=0.2s
  response: 'I see a red rectangle, a blue circle, and the text "VLM SMOKE TEST 12345".'
--- 이미지 포함 호출 직후 ---
qwen3-vl:4b    1343d82ebee3    4.2 GB    100% GPU     8192       4 minutes from now
nvidia-smi memory.used -> 6877 MiB

$ ollama stop qwen3-vl:4b
--- stop 직후 ---
$ ollama ps -> (비어 있음)
nvidia-smi memory.used -> 1552 MiB
```

**gemma4:e2b**
```
[text-only]  wall=10.5s prompt_eval_count=22   eval_count=151  total_duration=8.5s  load_duration=7.0s
  response: 'Hello'
--- 텍스트 전용 호출 직후 ---
NAME          ID              SIZE      PROCESSOR    CONTEXT    UNTIL
gemma4:e2b    7fbdbf8f5e45    1.7 GB    100% GPU     8192       4 minutes from now
nvidia-smi memory.used -> 4394 MiB

[with-image] wall=5.7s  prompt_eval_count=162  eval_count=331  total_duration=3.7s  load_duration=0.3s
  response: 'The image shows a grid of rectangular shapes containing Roman numerals and horizontal lines.'
                                                        ^^^^ 오답 — §2.6 참조
--- 이미지 포함 호출 직후 ---
gemma4:e2b    7fbdbf8f5e45    1.7 GB    100% GPU     8192       4 minutes from now
nvidia-smi memory.used -> 4428 MiB
```

#### VRAM 실측 정리표

| 항목 | qwen3-vl:4b | gemma4:e2b |
|---|---|---|
| `ollama ps` SIZE | **4.2 GB** | **1.7 GB** |
| `ollama ps` PROCESSOR | **100% GPU** | **100% GPU** |
| `ollama ps` CONTEXT | 8192 | 8192 |
| nvidia-smi 기준선 | 1552 MiB | 1552 MiB |
| nvidia-smi (텍스트 후) | 6715 MiB | 4394 MiB |
| nvidia-smi (이미지 후) | **6877 MiB** | **4428 MiB** |
| 기준선 대비 증가 (이미지 후) | **5325 MiB** | **2876 MiB** |
| stop 후 회수 | 1552 MiB (완전 회수 ✅) | 1072~1165 MiB (완전 회수 ✅) |
| prompt_eval_count (텍스트) | 16 | 22 |
| prompt_eval_count (이미지) | 1063 | 162 |
| 이미지 토큰 증분 | **+1047** | **+140** |

**관찰 1 — 오프로딩은 발생하지 않았다.** 두 모델 모두 `PROCESSOR = 100% GPU`다.
스펙 §4.3이 예상한 "gemma4 E2B의 Per-Layer Embeddings가 CPU로 밀리는" 상황은 일어나지 않았다.
따라서 스펙 §4.4의 VRAM 절감 레버(num_ctx 4096 / `OLLAMA_FLASH_ATTENTION` / `OLLAMA_KV_CACHE_TYPE`)는
**적용할 필요가 없었고, 실제로 적용하지 않았다.** 효과 여부는 측정한 바 없으므로 기록하지 않는다.

**관찰 2 — `num_ctx`는 8192를 유지했다.** 두 모델 동일. 낮출 이유(OOM/과도한 오프로딩)가 발생하지 않았다.

**관찰 3 — gemma4:e2b의 GPU 점유가 파일 크기(7.2GB)보다 훨씬 작다 (1.7GB).**
E2B는 총 5.1B 파라미터 중 실제 활성 경로만 상주하는 구조라 이 자체는 이상하지 않다.
다만 이것이 §2.6의 vision 이상과 관련이 있는지는 **확인하지 못했다 (미해결)**.

**관찰 4 — 이미지 토큰 수가 두 모델에서 크게 다르다 (1047 vs 140).**
qwen3-vl은 입력 해상도에 비례해 토큰을 늘리는 동적 방식이고, gemma4는 256 토큰 상한의 고정 방식이다
(`server.log`: `decoding image batch 1/1, n_tokens_batch = 256`). 이 차이는 아래 §2.6 해석의 근거가 된다.

### 2.5 언로드 검증 (Gate 2 필수 항목)

```
$ ollama stop qwen3-vl:4b   -> ollama ps 비어 있음, nvidia-smi 1552 MiB (기준선 복귀)
$ ollama stop gemma4:e2b    -> ollama ps 비어 있음, nvidia-smi 1072 MiB (기준선 복귀)
```
→ **순차 로드 실험의 전제인 "확실한 언로드"가 검증되었다.**
(Phase 6에서 러너를 통한 자동 언로드도 별도로 재검증했다 — §6.2)

#### 실패 기록 — `scripts/measure_vram.py` 1차 실행 중단
```
UnicodeDecodeError: 'cp949' codec can't decode byte 0xe2 in position 18: illegal multibyte sequence
TypeError: can only concatenate str (not "NoneType") to str
  File "scripts/measure_vram.py", line 31, in sh
```
- 원인: `subprocess.run(text=True)`가 Windows 기본 코드페이지 **cp949**로 디코딩하는데,
  `ollama stop`이 UTF-8/ANSI 이스케이프를 출력해 디코딩이 실패 → `stdout`이 `None`이 되어 연쇄 TypeError.
- 조치: `sh()`를 바이트로 받아 `decode("utf-8", errors="replace")`로 고정. 수정 후 정상 동작.
- 영향: 이 예외는 **gemma4의 마지막 `ollama stop` 출력 표시 단계**에서 발생했다.
  그 앞의 측정값들은 모두 정상적으로 수집되었으므로 위 표의 수치는 유효하다.

### Gate 2 판정

- [x] 두 모델 모두 `ollama list`에 존재
- [x] 두 모델의 quantization 동일 (**둘 다 Q4_K_M**)
- [x] 두 모델 모두 capabilities에 `vision` 포함
- [x] 두 모델 각각 텍스트 호출 성공 + `ollama ps` 출력 기록
- [x] `ollama stop` 후 VRAM이 실제로 회수됨을 `nvidia-smi`로 확인 (양쪽 다 기준선 복귀)

**Gate 2 → PASS**

> 단, 이 게이트는 "capabilities에 vision이 **선언**되어 있는가"만 확인한다.
> vision이 **실제로 동작하는가**는 Gate 6(스모크 테스트)의 검증 항목이며, 거기서 gemma4가 실패한다. §6.3 참조.

---

## 2.6 ⚠ 중대 발견 — `gemma4:e2b`의 vision이 실질적으로 동작하지 않음

§2.4에서 gemma4:e2b가 스모크 이미지를 "로마 숫자가 든 격자"로 답한 것을 보고, 스펙 §8/§11이
"이 실험 전체에서 가장 흔한 실패 모드"로 지목한 **이미지 미전달** 가설부터 순서대로 격리 검증했다.

### 1차 진단 (`scripts/diag_vision.py`)

| # | 조건 | prompt_eval_count | 응답 |
|---|---|---|---|
| A | 이미지 **미첨부**, 같은 질문 | 35 | "Please provide an image. I need an image in order to tell you what I see..." |
| B | 원본 640x480 첨부 | 167 | "a large grid or table composed of multiple identical rectangular cells..." |
| C | 2배 확대 1280x960 | 303 | "resembles a large form, receipt, or a series of scanned documents that have been heavily redacted..." |
| D | 원본 + 단순 질문("큰 원의 색은?") | 164 | **"No image was provided for me to analyze."** |
| E | **완전한 순백색 이미지** (대조군) | 293 | "a large grid or table format, characterized by repetitive cells and lines..." |

해석:
- **A vs B**: 이미지를 안 보내면 "이미지를 달라"고 하고, 보내면 `prompt_eval_count`가 오른다.
  → **이미지는 확실히 전달되고 있다.** 스펙이 경고한 "미전달" 가설(base64 접두사, `images` 필드 위치)은 **기각.**
- **E (결정적)**: **아무것도 없는 순백색 이미지에 대해 "격자/표/셀"을 상세히 묘사한다.**
  → 입력 이미지의 내용과 무관하게 동일한 환각을 내놓는다. 시각 정보가 의미 있게 디코딩되지 않고 있다.
- **D**: 이미지 토큰이 164개나 들어갔는데도 "이미지가 제공되지 않았다"고 답한다. B/C/E와 모순되는 응답이며,
  vision 임베딩이 일관성 없는 신호를 주고 있음을 시사한다.
- **C**: 해상도를 2배로 올려도 개선되지 않는다 → 해상도 가설도 **기각.**

### 2차 진단 (`scripts/diag_vision2.py`) — 단색 자극 + 포맷/엔드포인트 교차

vision이 최소한으로 통과해야 하는 과제(단색 전면의 색 맞히기)로, 남은 변수를 교차 제거했다.

| 자극 | 포맷 | 엔드포인트 | **gemma4:e2b** | **qwen3-vl:4b** |
|---|---|---|---|---|
| 순수 RED (220,20,20) 896x896 | PNG | `/api/chat` | `Red` ✅ | `red` ✅ |
| 순수 GREEN (20,180,60) 896x896 | PNG | `/api/chat` | **`Black`** ❌ | `green` ✅ |
| 순수 RED | **JPEG** | `/api/chat` | **`Brown`** ❌ | `red` ✅ |
| 순수 RED | PNG | **`/api/generate`** | `Red` ✅ | `red` ✅ |
| gemma4 prompt_eval_count | | | 291 (전부 동일) | 1053 (전부 동일) |

**결론: gemma4:e2b는 단색 이미지의 색조차 안정적으로 맞히지 못한다.**
- **초록색을 "Black"**, **빨강 JPEG를 "Brown"** 으로 답한다. 2/4 정답은 우연 수준이다.
- **qwen3-vl:4b는 완전히 동일한 클라이언트 코드·이미지·엔드포인트로 4/4 정답.**
  → 클라이언트 버그, base64 인코딩, 이미지 파일 자체, API 엔드포인트, 이미지 포맷 가설이 **전부 기각된다.**
- 남는 것은 **모델 자체 또는 Ollama 런타임의 gemma4 vision 경로 문제**뿐이다.

### 런타임 로그 확인 (`%LOCALAPPDATA%\Ollama\server.log`)

에러나 경고는 없다. vision 타워는 정상적으로 로드되고 이미지도 "디코딩됨"으로 기록된다:
```
handle_gemma4_clip: detected Ollama-format gemma4 GGUF used as mmproj; translating
clip_model_loader: has vision encoder / has audio encoder
load_hparams: projector:          gemma4v
load_hparams: n_embd: 768  n_head: 12  n_layer: 16  projection_dim: 1536
load_hparams: image_size: 224  patch_size: 16  n_merge: 3
load_hparams: image_min_pixels: 92160   image_max_pixels: 645120
srv load_model: [mtmd] estimated worst-case memory usage of mmproj is 1355.14 MiB
slot process_mtmd: encoding mtmd batch from idx = 12, n_chunks = 1
decoding image batch 1/1, n_tokens_batch = 256
image decoded (batch 1/1) in 18 ms
```
비교용 qwen3-vl:4b:
```
load_hparams: projector: qwen3vl_merger
load_hparams: image_size: 768   image_min_pixels: 1048576  image_max_pixels: 4194304
decoding image batch 1/2, n_tokens_batch = 512
image decoded (batch 1/2) in 101 ms
```

→ **파이프라인은 에러 없이 끝까지 돈다. 산출되는 임베딩만 무의미하다.**
→ 이 층위에서 클라이언트가 고칠 수 있는 것은 없다. 러너 코드 문제가 아니다.

### 미검증 가설 (남은 후보)

1. **Ollama 버전 버그.** 설치본 `0.32.5`, 최신 릴리스 **`v0.32.6` (2026-08-04 공개)**.
   ```powershell
   ollama --version                                  # -> 0.32.5
   # GitHub API: ollama/ollama releases/latest -> tag v0.32.6, published 2026-08-04T18:49:20Z
   ```
   gemma4는 비교적 새 아키텍처이고 Ollama가 전용 renderer(`renderer=gemma4`)와 전용 clip 변환
   (`handle_gemma4_clip: ... translating`)을 쓰고 있어, 이 경로의 회귀 가능성이 있다. **미검증.**
2. **양자화된 vision 타워의 품질 저하.** mmproj가 Q4로 눌리면서 시각 임베딩이 붕괴했을 가능성. **미검증.**
3. **모델 blob 손상.** `ollama pull`이 다이제스트를 검증하고 exit 0으로 끝났으므로 가능성은 낮다. **미검증.**

> **스펙 §1-4에 따라 여기서 임의로 스펙을 바꾸지 않는다.** 모델 교체(`gemma3:4b` 등)나 Ollama 업그레이드는
> 사용자 결정 사항이므로 보고하고 대기한다. Ollama 업그레이드는 시스템 설치 작업이라 스펙 §1-6에 따라
> 명령만 제시한다.

---

## Phase 3 — 프로젝트 스캐폴드

### 3.1 디렉터리 생성

명령:
```powershell
New-Item -ItemType Directory -Force -Path config, data\images, prompts, src, scripts, results\raw
```
출력:
```
C:\Users\jongt\Desktop\claudeproj\local_ai\config
C:\Users\jongt\Desktop\claudeproj\local_ai\data
C:\Users\jongt\Desktop\claudeproj\local_ai\prompts
C:\Users\jongt\Desktop\claudeproj\local_ai\results
C:\Users\jongt\Desktop\claudeproj\local_ai\scripts
C:\Users\jongt\Desktop\claudeproj\local_ai\src
C:\Users\jongt\Desktop\claudeproj\local_ai\data\images
C:\Users\jongt\Desktop\claudeproj\local_ai\results\raw
```
스펙 §5 구조 대비 추가한 것: `scripts/` (스펙 §5의 `scripts/make_test_image.py` 경로에 이미 암시되어 있음).

### 3.2 Python 환경

명령:
```powershell
py -3 --version
py -3 -m venv .venv
.venv\Scripts\python.exe -m pip install requests pillow
.venv\Scripts\python.exe -m pip list
```
출력:
```
Python 3.14.4          (요구치 3.10+ 충족)

Successfully installed certifi-2026.7.22 charset_normalizer-3.4.9 idna-3.18
                       pillow-12.3.0 requests-2.34.2 urllib3-2.7.0

Package            Version
------------------ ---------
certifi            2026.7.22
charset-normalizer 3.4.9
idna               3.18
pillow             12.3.0
pip                26.2.1
requests           2.34.2
urllib3            2.7.0
```
→ `requests`와 `pillow`(+ requests 의존성)만 설치. **transformers / torch / vllm 등 무거운 의존성 없음** (스펙 §5 준수).

### 3.3 테스트 이미지 생성

명령: `.venv\Scripts\python.exe scripts\make_test_image.py`
출력:
```
saved : C:\Users\jongt\Desktop\claudeproj\local_ai\data\images\_smoke.png
size  : 640x480  mode=RGB
bytes : 8170
ground truth: red rectangle (top-left) / blue circle (bottom-right) / text 'VLM SMOKE TEST 12345'
```

**스펙 §5 참고 코드에서 1군데 변경:** `ImageDraw.text()`의 기본 비트맵 폰트는 약 11px라
640x480 안에서 너무 작아, **모델 성능과 무관하게 OCR 검증이 실패**할 수 있다.
`arialbd.ttf` 34px로 그리도록 바꿨다(폰트 부재 시 기본 폰트 폴백 + 경고).
생성된 이미지를 육안 확인한 결과 빨간 사각형/파란 원/텍스트 모두 선명하며, 실제로 qwen3-vl:4b가
`VLM SMOKE TEST 12345`를 정확히 읽어내어 이 변경이 타당했음이 확인되었다.

### Gate 3 판정

- [x] 디렉터리 구조 생성 완료
- [x] venv 및 `requests`, `pillow` 설치 확인 (`pip list` 위 출력)
- [x] `data/images/_smoke.png` 생성 확인 (8170 bytes, 640x480 RGB)

**Gate 3 → PASS**

---

## Phase 4 — 설정 파일

- `config/models.json` 생성 — §2.3의 실측 내장 파라미터 반영 (qwen3vl 샘플링 교체)
- `prompts/prompts.json` 생성 — 스펙 §6 3종(`describe` / `ocr` / `structured`) 그대로

스펙 대비 변경 2건:
1. `shared.timeout_sec`: 300 → **600**. 스펙 §11 트러블슈팅표가 CPU 오프로딩 시 600까지 올리라고 명시한 값을
   선제 적용했다. (실측상 오프로딩은 없었고 최장 호출도 55.5s라 실제로는 여유가 크다.)
2. `_future` 키에 `gemma4:e4b` 항목을 비활성 상태로 넣어 두었다 (스펙 §12 "구조만 열어둘 것").

`num_ctx`는 **두 모델 모두 8192**로 동일하다 (스펙 §4.4 필수 조건).

### Gate 4 판정

- [x] `config/models.json`, `prompts/prompts.json` 생성
- [x] 실측 내장 파라미터와 config 값의 차이를 기록 (§2.3의 차이 표)

**Gate 4 → PASS**

---

## Phase 5 — 러너 구현 (`src/run_vlm.py`)

스펙 §7의 요구사항 10개를 모두 구현했다. 요점:
- 루프 순서 **모델 → 이미지 → 프롬프트** (모델당 1회 로드)
- 모델의 **마지막 호출에 `keep_alive: 0`**, 추가로 안전망 `ollama stop <tag>` 호출
- **native `/api/chat`** 사용 (OpenAI 호환 엔드포인트는 `keep_alive` 제어 불가라 부적합)
- 이미지는 **접두사 없는 순수 base64**를 `messages[0].images`에
- `stream: false`, 호출 1회 = JSONL 1줄 즉시 append + `flush()`
- Ollama 메트릭(`total_duration`/`load_duration`/`prompt_eval_count`/`eval_count`/`eval_duration`) 저장
  (Ollama의 duration은 **나노초**이므로 ms로 환산해 기록)
- 연결 오류 시 1회 재시도 → 실패해도 `error` 필드로 기록하고 **전체 실행은 계속**
- 4MB 초과 이미지는 장변 1536px로 리사이즈 후 `image_sent`에 실제 전송 파일 기록
- `--dry-run` 지원

### Gate 5 검증

명령: `.venv\Scripts\python.exe src\run_vlm.py --dry-run`
출력:
```
models  : ['qwen3vl', 'gemma4e2b']
images  : ['_smoke.png']
prompts : ['describe', 'ocr', 'structured']
repeat  : 1
num_ctx : 8192
total combinations = 2 x 1 x 3 x 1 = 6

   1. qwen3vl    | _smoke.png  | describe    | rep=0
   2. qwen3vl    | _smoke.png  | ocr         | rep=0
   3. qwen3vl    | _smoke.png  | structured  | rep=0
   4. gemma4e2b  | _smoke.png  | describe    | rep=0
   5. gemma4e2b  | _smoke.png  | ocr         | rep=0
   6. gemma4e2b  | _smoke.png  | structured  | rep=0
--- 6 combinations ---
```

명령: `Select-String -Path src\run_vlm.py -Pattern 'qwen3-vl|gemma4'`
출력: `-> 하드코딩된 모델 태그 없음 (Gate 5 통과)`

- [x] `--dry-run`이 조합 수를 정확히 출력 (모델 2 × 이미지 1 × 프롬프트 3 = 6)
- [x] 코드에 하드코딩된 모델 태그 없음 (전부 config에서 로드)

**Gate 5 → PASS**

---

## Phase 6 — 스모크 테스트

### 6.1 실행

명령: `.venv\Scripts\python.exe src\run_vlm.py --images data\images\_smoke.png --repeat 1`
결과 파일: `results/raw/20260806-232733.jsonl` (6 레코드, 에러 0건)

정답: **빨간 사각형(좌상단) / 파란 원(우하단) / "VLM SMOKE TEST 12345"**

### 6.2 실행 중 동시 로드 검증 (별도 잡에서 3초 간격 `ollama ps` 샘플링)

```
[23:27:33] loaded=0 ::
[23:27:37] loaded=0 ::
[23:27:40] loaded=1 :: qwen3-vl:4b
   ... (qwen3-vl:4b 단독, 15회 연속) ...
[23:28:26] loaded=1 :: qwen3-vl:4b
[23:28:30] loaded=0 ::            <- qwen3vl 언로드 완료
[23:28:33] loaded=0 ::
[23:28:36] loaded=0 ::
[23:28:40] loaded=1 :: gemma4:e2b <- 두 번째 모델 로드
   ... (gemma4:e2b 단독) ...
[23:29:00] loaded=1 :: gemma4:e2b

=== 최대 동시 로드 수 === 1
=== 종료 상태 === ollama ps 비어 있음 / nvidia-smi 1072 MiB
```

→ **최대 동시 로드 수 = 1.** 첫 모델이 완전히 내려간 뒤 두 번째가 올라온다.
→ **두 번째 모델 로드 시 OOM 없음.** 실행 종료 후 두 모델 모두 언로드되고 VRAM이 기준선으로 복귀.

> 참고: 그 직전 실행에서는 샘플링 중 두 모델이 동시에 보였는데, 이는 §2.6의 진단 스크립트들이
> `keep_alive="5m"`으로 남겨둔 **잔여 로드** 때문이었다. 러너 동작 문제가 아님을 확인하기 위해
> 깨끗한 상태(`loaded=0`)에서 위와 같이 재검증했다.

### 6.3 응답 전문 및 검증

#### qwen3-vl:4b

**`describe`** (pec=1072, eval=2061, total=34.3s)
> 이미지의 구체적인 요소를 **객체, 색상, 위치**에 따라 설명합니다:
> ### 1. **빨간색 정사각형 프레임** — 색상: 빨간색 테두리, 내부는 백색. 위치: 전체 이미지의 **상단 왼쪽**
> ### 2. **검정색 텍스트** — 위치: 빨간 프레임의 **아래쪽 중앙**, "VLM SMOKE TEST 12345"라는 문구
> ### 3. **파란색 원** — 깊은 파란색으로 채워진 단순 원(테두리 없음). 위치: 텍스트의 **오른쪽 하단**
> ### 4. **배경** — 단순한 **백색** 배경

**`ocr`** (pec=1082, eval=103, total=1.8s)
> `VLM SMOKE TEST 12345`

**`structured`** (pec=1090, eval=831, total=12.1s)
> ```
> {"objects":[{"name":"rectangle","color":"red","position":"top-left"},{"name":"circle","color":"blue","position":"bottom-right"}],"text_found":["VLM SMOKE TEST 12345"]}
> ```
> → 유효 JSON, 코드펜스 없음, 스키마 준수, 내용 전부 정답. **PASS**

#### gemma4:e2b

**`describe`** (pec=169, eval=984, total=17.1s)
> 제공해주신 이미지는 매우 구조화된 패턴으로 이루어진 이미지입니다. 전체적으로 흰색과 밝은 회색 또는
> 베이지색 톤의 직사각형 프레임들이 격자 형태로 배열되어 있습니다. (…) 여러 개의 동일하거나 유사한
> 직사각형 프레임들이 규칙적인 격자(Grid) 형태로 반복되어 배열된 것을 보여줍니다.

→ **전면 오답.** 빨간 사각형·파란 원·텍스트 어느 것도 언급하지 않는다. 존재하지 않는 격자를 묘사한다.

**`ocr`** (pec=177, eval=411, total=4.6s)
> 〇
> 〇
> 〇
> (동일 문자 29줄 반복)

→ **전면 오답.** `12345` 없음. 정답이 아닐 뿐 아니라 출력이 붕괴했다.

**`structured`** (pec=186, eval=443, total=4.8s)
> ````
> ```json
> {"objects":[{"name":"text block","color":"white","position":"[43, 28, 957, 960]"}],"text_found":[]}
> ```
> ````
> → 코드펜스를 벗기면 유효 JSON이고 스키마도 맞다 → 형식 준수는 `PASS(fenced)`.
> 그러나 **내용은 전면 오답**이고, `text_found`가 빈 배열이다.

### Gate 6 판정

- [ ] **두 모델 모두 빨간 사각형과 파란 원을 언급하는가?**
      → **qwen3vl PASS / gemma4e2b FAIL.** ❌
- [ ] **`ocr`에서 숫자 `12345`가 나오는가?**
      → **qwen3vl PASS(`VLM SMOKE TEST 12345`) / gemma4e2b FAIL(`〇` 반복).** ❌
- [x] **`prompt_eval_count`가 텍스트 전용보다 유의하게 큰가?**
      → qwen3vl 16 → 1072 (**+1056**), gemma4e2b 22 → 169 (**+147**). 둘 다 유의하게 증가.
      **이미지 토큰은 두 모델 모두 실제로 들어갔다.**
- [x] **한 시점에 모델이 하나만 로드되어 있는가?** → §6.2에서 최대 동시 로드 수 = 1 확인
- [x] **두 번째 모델 실행 시 OOM이 발생하지 않는가?** → 발생하지 않음

**Gate 6 → FAIL (gemma4:e2b)**

**진단 결론:** 스펙 §8이 경고한 "이미지가 모델에 전달되지 않은 것" 은 **아니다.**
`prompt_eval_count` 증가와 §2.6의 A/B 대조가 전달을 입증하고, 동일 코드로 qwen3-vl:4b는 완벽히 통과한다.
gemma4:e2b는 **이미지를 받고도 시각 정보를 디코딩하지 못한다** (순백색 이미지에도 동일한 격자 환각).

**스펙 §8의 지시에 따라 이 상태로 Phase 7의 배치 실행으로 넘어가지 않는다.**
Phase 7의 리포트 파이프라인 자체는 구현·검증했으나(§7), gemma4e2b가 포함된 비교 결과는
**모델 품질 비교로 해석해서는 안 된다.** 현 시점의 `results/report.md`는 파이프라인 동작 확인용 샘플이다.

---

## Phase 7 — 리포트 생성 (`src/report.py`)

명령: `.venv\Scripts\python.exe src\report.py`
출력:
```
리포트 생성: C:\Users\jongt\Desktop\claudeproj\local_ai\results\report.md
  조합 3개 / 레코드 6개 / 모델 ['qwen3vl', 'gemma4e2b']
```

구현 내용:
- **(이미지, 프롬프트) 조합별로 모델을 나란히** 배치 (모델별 섹션 분리 금지 요구사항 준수)
- 응답 200자 초과 시 표에는 요약, 전문은 하단 `<details>` 접기
- `structured` 프롬프트는 **유효 JSON 여부를 자동 판정**해 표에 행 추가
  - 판정을 `PASS` / `PASS(fenced)` / `FAIL` 3단계로 나눴다. 프롬프트가 "다른 말은 붙이지 마"라고
    지시했으므로, ` ```json ` 펜스를 두른 응답은 JSON으로는 유효하되 **지시는 어긴 것**이라 구분이 필요하다.
    (실제로 qwen3vl=PASS, gemma4e2b=PASS(fenced)로 갈렸다 — 지시 준수도 축이 작동함)
- 상단에 모델별 `structured` PASS/FAIL 집계 요약표

### Gate 7 판정

- [x] `results/report.md` 생성, 두 모델 응답이 같은 표에 나란히 표시됨
- [x] JSON 파싱 판정 동작 (PASS / PASS(fenced) / FAIL 구분 확인)

**Gate 7 → PASS** (파이프라인 기준. 내용 해석은 Gate 6 실패로 인해 유보)

---

## 최종 상태 요약

| Gate | 내용 | 판정 |
|---|---|---|
| Gate 0 | 환경 확인 | PASS |
| Gate 1 | Ollama 설치·검증 | PASS |
| Gate 2 | 모델 다운로드·VRAM 실측·언로드 | PASS |
| Gate 3 | 프로젝트 스캐폴드 | PASS |
| Gate 4 | 설정 파일 | PASS |
| Gate 5 | 러너 구현 | PASS |
| **Gate 6** | **스모크 테스트 (이미지 인식)** | **FAIL — gemma4:e2b** |
| Gate 7 | 리포트 생성 | PASS |

### 실측 VRAM 최종표

| | qwen3-vl:4b | gemma4:e2b |
|---|---|---|
| `ollama ps` SIZE | 4.2 GB | 1.7 GB |
| **GPU/CPU 분할** | **100% GPU** | **100% GPU** |
| nvidia-smi 증가분(기준선 1552 MiB 대비) | 5325 MiB | 2876 MiB |
| num_ctx | 8192 | 8192 |
| quantization | Q4_K_M | Q4_K_M |
| 언로드 후 회수 | 완전 회수 | 완전 회수 |
| **스모크 테스트 vision** | **정상** | **실패** |

### 미해결 이슈

1. **`gemma4:e2b` vision 미동작 (Gate 6 FAIL).** §2.6 참조.
   → **사용자 결정: "Ollama 0.32.6 업그레이드 후 재검증".** 진행 상황은 아래 Phase 8 참조.
2. `ollama ps`의 gemma4:e2b SIZE가 1.7GB로 파일 크기(7.2GB) 대비 작은 점이 vision 이상과
   관련 있는지 **확인하지 못함.**

### 스펙과 달라진 부분 (전부 상기 본문에 근거 기재)

| # | 항목 | 스펙 | 실제 | 사유 |
|---|---|---|---|---|
| 1 | 프로젝트 루트명 | `vlm-compare/` | `local_ai/` | `local_ai_config.md`가 이미 이 디렉터리에 있음 |
| 2 | qwen3vl 샘플링 | temp 0.7 / top_p 0.8 | temp 1 / top_p 0.95 | 스펙 §6 notes의 "실측값으로 교체" 지시 이행 |
| 3 | `timeout_sec` | 300 | 600 | 스펙 §11 권장치 선제 적용 |
| 4 | 테스트 이미지 폰트 | 기본 비트맵(≈11px) | TrueType 34px | 기본 폰트가 너무 작아 OCR 검증이 무효화될 위험 |
| 5 | 다운로드 총량 | 약 11GB (예고) | 약 9.74GB (실측) | 레지스트리 매니페스트 실측 |
| 6 | VRAM 절감 레버 | 필요 시 적용 | **미적용** | 오프로딩이 발생하지 않아 적용 사유 없음. 효과 측정한 바 없음 |


---

## Phase 8 — gemma4:e2b vision 복구 시도 (Gate 6 재판정)

Gate 6 실패에 대해 사용자가 선택한 조치: **Ollama 0.32.5 → 0.32.6 업그레이드 후 재검증.**

### 8.1 업그레이드 대상 확인

명령:
```powershell
winget search --id Ollama --source winget
winget list --name Ollama
```
출력:
```
이름                  장치 ID                   버전
-------------------------------------------------------
Ollama                Ollama.Ollama             0.32.6
Ollama (Portable)     Ollama.Ollama.Portable    0.32.5

이름                  장치 ID       버전   사용 가능 원본
-----------------------------------------------------------
Ollama version 0.32.5 Ollama.Ollama 0.32.5 0.32.6    winget
```
→ winget 기준으로도 설치본 **0.32.5**, 사용 가능 **0.32.6**으로 확인됨.

### 8.2 사용자에게 제시한 명령 (스펙 §1-6: 시스템 설치는 직접 실행하지 않음)

```powershell
winget upgrade --id Ollama.Ollama
```

**상태: 사용자 실행 대기 중.**

### 8.3 업그레이드 후 재검증 계획

1. `ollama --version`으로 0.32.6 반영 확인
2. `scripts/diag_vision2.py gemma4:e2b qwen3-vl:4b` — 단색 RED/GREEN 색 인식이
   **최소 검증선**이다. 여기를 통과하지 못하면 버전 가설은 기각된다.
3. 통과 시 `scripts/diag_vision.py gemma4:e2b`로 순백색 대조군(E) 환각이 사라졌는지 확인
4. `src/run_vlm.py`로 스모크 테스트 전체 재실행 → **Gate 6 재판정**
5. `src/report.py`로 리포트 재생성

> 업그레이드로 해결되지 않으면 버전 가설(§2.6 후보 1)이 기각되므로, 남은 후보
> (양자화된 vision 타워 품질 저하 / blob 손상)를 다시 사용자에게 보고하고 결정을 받는다.
