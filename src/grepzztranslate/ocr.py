import logging
import re
import statistics

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage

from .language import japanese_score, simplified_only

log = logging.getLogger(__name__)
CJK = re.compile(r"[\u3040-\u30ff\u3400-\u9fff]")
OCR_LANGUAGE_TAGS = {"en": "en-US", "ja": "ja-JP", "zh": "zh-Hans-CN"}
MIN_GLYPH_HEIGHT = 20
TARGET_GLYPH_HEIGHT = 32
MAX_SCALE = 4.0


def _join_cjk(text: str) -> str:
    text = "".join(line.strip() for line in text.splitlines())
    text = re.sub(r"(?<=[\u3000-\u9fff\uff00-\uffef]) +(?=[\u3000-\u9fff\uff00-\uffef])", "", text)
    # CJK engines sometimes split an all-caps word in two ("NAN D" for "NAND").
    return re.sub(r"\b([A-Z]{2,}) ([A-Z])\b", r"\1\2", text)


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
    # On Chinese text the Japanese engine writes Japanese forms of simplified characters
    # (对→対, 输→輸) and kana look-alikes (一→ー, 亻→イ), so its own output is weak evidence.
    # Count only kana it cannot get from hanzi shapes, plus Japanese-only kanji that even the
    # Chinese engine read (図書館 → 囡書館), against simplified-only hanzi from the Chinese engine.
    if CJK.search(chinese) and (simplified_only(chinese) > japanese_score(japanese, chinese) or not CJK.search(japanese)):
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
        # Windows OCR reads glyphs about 24-40 px tall best: smaller text needs enlarging, but
        # enlarging text that is already large (e.g. at 150% display scaling) loses characters,
        # especially Chinese. Read at native size first and enlarge only when the glyphs are small.
        outputs, heights = await self._recognize_scale(image, 1.0)
        height = statistics.median(heights) if heights else 0.0
        if not select_ocr_text(outputs).strip() or height < MIN_GLYPH_HEIGHT:
            scale = min(MAX_SCALE, max(1.5, TARGET_GLYPH_HEIGHT / height)) if height else self.scale
            enlarged, _ = await self._recognize_scale(image, scale)
            if select_ocr_text(enlarged).strip():
                outputs = enlarged
        return select_ocr_text(outputs), ocr_candidates(outputs)

    async def _recognize_scale(self, image: QImage, scale: float) -> tuple[dict[str, str], list[float]]:
        """Text per engine, plus word heights measured in source-image pixels."""
        from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
        from winrt.windows.storage.streams import DataWriter

        processed = preprocess(image, scale, self.max_dimension)
        factor = processed.height() / max(1, image.height())
        writer = DataWriter()
        writer.write_bytes(bytes(processed.constBits()))
        bitmap = SoftwareBitmap.create_copy_from_buffer(writer.detach_buffer(), BitmapPixelFormat.BGRA8,
                                                        processed.width(), processed.height())
        writer.close()
        outputs, heights = {}, []
        try:
            for code, engine in self.engines.items():
                result = await engine.recognize_async(bitmap)
                outputs[code] = "\n".join(line.text for line in result.lines)
                heights.extend(word.bounding_rect.height / factor for line in result.lines for word in line.words)
        finally:
            bitmap.close()
        return outputs, heights
