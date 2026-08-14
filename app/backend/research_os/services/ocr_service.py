"""OCR 服务 —— EasyOCR 引擎封装，支持 GPU 加速。"""

import logging
from pathlib import Path

logger = logging.getLogger(__name__)


class OCRService:
    """EasyOCR 封装，lazy 初始化，单例复用。"""

    def __init__(self):
        self._reader = None

    def _ensure_engine(self):
        """Lazy 初始化 EasyOCR 引擎（首次调用时加载）。"""
        if self._reader is not None:
            return
        try:
            import easyocr

            logger.info("Initializing EasyOCR (ch_sim, en)...")
            self._reader = easyocr.Reader(
                ["ch_sim", "en"],
                gpu=True,
            )
            logger.info("EasyOCR initialized successfully (GPU)")
        except Exception as exc:
            logger.error("Failed to initialize EasyOCR: %s", exc)
            raise

    def ocr_image(self, image_path: str | Path) -> str:
        """对单张图片执行 OCR，返回识别文本。

        Args:
            image_path: 图片文件的路径。

        Returns:
            识别出的文本字符串。无识别结果时返回空字符串。
        """
        self._ensure_engine()

        image_path = str(image_path)
        logger.debug("OCR processing: %s", image_path)

        try:
            result = self._reader.readtext(image_path)
        except Exception as exc:
            logger.error("OCR failed for %s: %s", image_path, exc)
            return ""

        if not result:
            return ""

        # result 格式: [(bbox, text, confidence), ...]
        lines = []
        for _bbox, text, _confidence in result:
            if text and text.strip():
                lines.append(text.strip())

        return "\n".join(lines)

    @property
    def is_initialized(self) -> bool:
        """引擎是否已初始化。"""
        return self._reader is not None


# 全局单例
_ocr_service: OCRService | None = None


def get_ocr_service() -> OCRService:
    """获取全局 OCR 服务实例（单例）。"""
    global _ocr_service
    if _ocr_service is None:
        _ocr_service = OCRService()
    return _ocr_service
