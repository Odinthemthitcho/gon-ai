"""OCREngine — Nhận dạng văn bản trong hình ảnh và PDF scan (RapidOCR ONNX cục bộ + Tesseract fallback)."""

from __future__ import annotations

from pathlib import Path
import shutil
import subprocess
import threading

from gon_ai.config.logging_setup import get_logger

log = get_logger("ocr")


class OCREngine:
    """Bộ máy OCR tải lười (lazy-load), chạy hoàn toàn cục bộ trên máy người dùng.

    Thứ tự ưu tiên:
    1. RapidOCR (ONNX Runtime) — đóng gói sẵn model, chạy nhanh, không cần cài ngoài.
    2. Tesseract OCR (nếu có trên PATH với gói ngôn ngữ vie+eng).
    """

    def __init__(self, enabled: bool = True) -> None:
        self.enabled = enabled
        self._rapid_ocr = None
        self._rapid_init_failed = False
        self._lock = threading.Lock()
        self._tesseract_bin: str | None = shutil.which("tesseract")

    def _ensure_rapid(self):
        if self._rapid_ocr is not None or self._rapid_init_failed:
            return self._rapid_ocr
        with self._lock:
            if self._rapid_ocr is not None or self._rapid_init_failed:
                return self._rapid_ocr
            try:
                from rapidocr_onnxruntime import RapidOCR
                self._rapid_ocr = RapidOCR()
                log.info("RapidOCR ONNX initialized successfully.")
            except Exception as exc:
                self._rapid_init_failed = True
                log.warning("RapidOCR unavailable: %s", exc)
        return self._rapid_ocr

    def is_available(self) -> bool:
        if not self.enabled:
            return False
        if self._tesseract_bin:
            return True
        try:
            import rapidocr_onnxruntime  # noqa: F401
            return True
        except ImportError:
            return False

    def extract_text_from_image_path(self, image_path: str | Path) -> tuple[str, bool]:
        """Trích xuất văn bản từ file hình ảnh. Trả về (text, ocr_used)."""
        if not self.enabled:
            return "", False
        p = str(image_path)

        # Ưu tiên Tesseract với gói vie+eng nếu người dùng đã cài Tesseract (rất chính xác dấu tiếng Việt)
        if self._tesseract_bin:
            text = self._run_tesseract(p)
            if text:
                return text, True

        # Fallback sang RapidOCR ONNX tích hợp sẵn
        engine = self._ensure_rapid()
        if engine is not None:
            try:
                result, _ = engine(p)
                if result:
                    lines = [str(item[1]).strip() for item in result if len(item) >= 2 and item[1]]
                    return "\n".join(lines), True
            except Exception as exc:
                log.debug("RapidOCR failed for %s: %s", p, exc)

        return "", False

    def extract_text_from_pil_image(self, pil_image) -> tuple[str, bool]:
        """Nhận dạng văn bản trực tiếp từ đối tượng PIL Image (dùng cho trang PDF scan)."""
        if not self.enabled:
            return "", False
        engine = self._ensure_rapid()
        if engine is not None:
            try:
                import numpy as np
                arr = np.array(pil_image.convert("RGB"))
                result, _ = engine(arr)
                if result:
                    lines = [str(item[1]).strip() for item in result if len(item) >= 2 and item[1]]
                    return "\n".join(lines), True
            except Exception as exc:
                log.debug("RapidOCR PIL failed: %s", exc)
        return "", False

    def _run_tesseract(self, image_path: str) -> str:
        if not self._tesseract_bin:
            return ""
        for lang in ("vie+eng", "eng"):
            try:
                proc = subprocess.run(
                    [self._tesseract_bin, image_path, "stdout", "-l", lang, "--psm", "6"],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="ignore",
                    timeout=15,
                    check=False,
                )
                if proc.returncode == 0 and proc.stdout.strip():
                    return proc.stdout.strip()
            except Exception:
                continue
        return ""
