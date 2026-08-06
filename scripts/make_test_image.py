"""스모크 테스트용 이미지 생성.

정답이 명확한 입력을 만들어, 모델이 이미지를 '실제로 보고 있는지'를 검증하는 데 쓴다.
정답: 빨간 사각형 / 파란 원 / 텍스트 "VLM SMOKE TEST 12345"

스펙(local_ai_config.md §5)의 참고 코드에서 한 군데를 바꿨다:
  ImageDraw.text()의 기본 비트맵 폰트는 약 11px라 640x480 안에서 너무 작아
  OCR 프롬프트가 모델 성능과 무관하게 실패할 수 있다. TrueType 폰트로 크게 그린다.
  (폰트를 못 찾으면 기본 폰트로 폴백하되 경고를 출력한다.)
"""

import pathlib
import sys

from PIL import Image, ImageDraw, ImageFont

OUT = pathlib.Path(__file__).resolve().parent.parent / "data" / "images" / "_smoke.png"
TEXT = "VLM SMOKE TEST 12345"

# Windows 기본 설치 폰트 우선, 그 다음 흔한 리눅스 경로
FONT_CANDIDATES = [
    r"C:\Windows\Fonts\arialbd.ttf",
    r"C:\Windows\Fonts\arial.ttf",
    r"C:\Windows\Fonts\segoeui.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
]


def load_font(size: int) -> ImageFont.ImageFont:
    for path in FONT_CANDIDATES:
        if pathlib.Path(path).exists():
            return ImageFont.truetype(path, size)
    print("[warn] TrueType 폰트를 찾지 못해 기본 비트맵 폰트로 폴백한다. "
          "텍스트가 작아 OCR 검증이 부정확할 수 있다.", file=sys.stderr)
    return ImageFont.load_default()


def main() -> None:
    img = Image.new("RGB", (640, 480), "white")
    d = ImageDraw.Draw(img)

    # 빨간 사각형 (좌상단)
    d.rectangle([50, 50, 300, 200], outline="red", width=5)
    # 파란 원 (우하단)
    d.ellipse([350, 250, 550, 420], fill="blue")
    # 텍스트 (좌중단)
    d.text((60, 225), TEXT, fill="black", font=load_font(34))

    OUT.parent.mkdir(parents=True, exist_ok=True)
    img.save(OUT)

    print(f"saved : {OUT}")
    print(f"size  : {img.size[0]}x{img.size[1]}  mode={img.mode}")
    print(f"bytes : {OUT.stat().st_size}")
    print(f"ground truth: red rectangle (top-left) / blue circle (bottom-right) / text '{TEXT}'")


if __name__ == "__main__":
    main()
