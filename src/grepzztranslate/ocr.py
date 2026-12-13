import logging
import re

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage

from .language import japanese_evidence, simplified_only

log = logging.getLogger(__name__)
CJK = re.compile(r"[\u3040-\u30ff\u3400-\u9fff]")
OCR_LANGUAGE_TAGS = {"en": "en-US", "ja": "ja-JP", "zh": "zh-Hans-CN"}


def _join_cjk(text: str) -> str:
    text = "".join(line.strip() for line in text.splitlines())
    return re.sub(r"(?<=[\u3000-\u9fff\uff00-\uffef]) +(?=[\u3000-\u9fff\uff00-\uffef])", "", text)


def ocr_candidates(outputs: dict[str, str]) -> dict[str, str]:
    """CJK readings of the same image, so the popup can switch between Japanese and Chinese."""
    candidates = {}
    for code, language in (("ja", "Japanese"), ("zh", "Chinese")):
        text = outputs.get(code, "")
        if CJK.search(text):
            candidates[language] = _join_cjk(text)
    return candidates


def select_ocr_text(outputs: dict[str, str]) -> str:
    japanese, chinese, english = outputs.get("ja", ""), outputs.get("zh", ""), outputs.get("en", "")
    # The Japanese engine turns simplified Chinese into kana-free look-alike kanji; the Chinese
    # engine turns Japanese-only kanji (図, 経) into look-alikes. Trust whichever engine sees
    # characters only its own language uses.
    if CJK.search(chinese) and (simplified_only(chinese) > japanese_evidence(japanese) or not CJK.search(japanese)):
        cjk_text = chinese
    else:
        cjk_text = japanese
    cjk_count = len(CJK.findall(cjk_text))
    latin_count = len(re.findall(r"[A-Za-z]", cjk_text))
    # 少数の誤認識漢字だけで英文を上書きしない。
    if cjk_count and (cjk_count >= latin_count or not english.strip()):
        return _join_cjk(cjk_text)
    return english or japanese or chinese


def preprocess(image: QImage, scale: float = 2.0, max_dimension: int = 4096) -> QImage:
    if image.isNull():
        raise ValueError("截图为空")
    factor = min(scale, max_dimension / max(image.width(), image.height()))
    processed = image.scaled(max(1, round(image.width() * factor)), max(1, round(image.height() * factor)),
                             Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
    return processed.convertToFormat(QImage.Format.Format_ARGB32)


class OCRService:
    @staticmethod
    def available_languages() -> list[str]:
        import winrt.windows.foundation.collections
        from winrt.windows.media.ocr import OcrEngine

        return [language.language_tag for language in OcrEngine.available_recognizer_languages]

    def __init__(self, languages: list[str], scale: float = 2.0) -> None:
        from winrt.windows.globalization import Language
        from winrt.windows.media.ocr import OcrEngine

        self.scale = scale
        self.max_dimension = OcrEngine.max_image_dimension
        self.engines = {}
        self.missing = []
        for code in languages:
            engine = OcrEngine.try_create_from_language(Language(OCR_LANGUAGE_TAGS[code]))
            if engine:
                self.engines[code] = engine
            else:
                self.missing.append(code)
        if not self.engines:
            raise RuntimeError("未安装可用的 Windows OCR 英语/日语/中文语言资源。请查看 README 的 OCR 资源说明。")
        log.info("OCR initialized: %s; missing: %s", list(self.engines), self.missing)

    async def recognize(self, image: QImage) -> str:
        return (await self.recognize_detailed(image))[0]

    async def recognize_detailed(self, image: QImage) -> tuple[str, dict[str, str]]:
        outputs = await self._recognize_scale(image, self.scale)
        # 大きな日本語文字は拡大後に認識されない場合がある。
        if not select_ocr_text(outputs).strip() and self.scale != 1:
            outputs = await self._recognize_scale(image, 1.0)
        return select_ocr_text(outputs), ocr_candidates(outputs)

    async def _recognize_scale(self, image: QImage, scale: float) -> dict[str, str]:
        from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
        from winrt.windows.storage.streams import DataWriter

        processed = preprocess(image, scale, self.max_dimension)
        writer = DataWriter()
        writer.write_bytes(bytes(processed.constBits()))
        bitmap = SoftwareBitmap.create_copy_from_buffer(writer.detach_buffer(), BitmapPixelFormat.BGRA8,
                                                        processed.width(), processed.height())
        writer.close()
        outputs = {}
        try:
            for code, engine in self.engines.items():
                result = await engine.recognize_async(bitmap)
                outputs[code] = "\n".join(line.text for line in result.lines)
        finally:
            bitmap.close()
        return outputs
