from pathlib import Path

import pytest

from grepzztranslate.ocr import select_ocr_text
from grepzztranslate.translation import TranslationService
from grepzztranslate.lookup import LookupService
from grepzztranslate.paths import PathManager
from grepzztranslate.resources import ResourceManager


def test_english_ocr_not_overridden_by_stray_kanji():
    assert select_ocr_text({"en": "beautiful world", "ja": "beautiful wor旧"}) == "beautiful world"
    assert select_ocr_text({"en": "oo", "ja": "経験を積む"}) == "経験を積む"


def fake_ocr(pages):
    """OCRService whose engine pass returns pages[scale] = (outputs, word heights in source px)."""
    from grepzztranslate.ocr import OCRService
    service = OCRService.__new__(OCRService)
    service.scale = 2
    calls = []

    async def recognize(image, scale):
        calls.append(scale)
        return pages.get(scale, ({}, []))
    service._recognize_scale = recognize
    return service, calls


def test_large_text_is_read_at_native_size():
    import asyncio
    service, calls = fake_ocr({1.0: ({"ja": "今日はいい天気です。"}, [30, 31, 29])})
    assert asyncio.run(service.recognize(None)) == "今日はいい天気です。"
    assert calls == [1.0]


def test_small_or_missing_text_is_enlarged():
    import asyncio
    service, calls = fake_ocr({1.0: ({"en": "srnall"}, [10, 10]), 3.2: ({"en": "small text"}, [32])})
    assert asyncio.run(service.recognize(None)) == "small text"
    assert calls == [1.0, 3.2]
    service, calls = fake_ocr({2: ({"ja": "今日はいい天気です。"}, [24])})
    assert asyncio.run(service.recognize(None)) == "今日はいい天気です。"
    assert calls == [1.0, 2]
    # Enlarging found nothing: keep the native reading.
    service, calls = fake_ocr({1.0: ({"en": "tiny"}, [8])})
    assert asyncio.run(service.recognize(None)) == "tiny"


def test_missing_models_and_length_limit(tmp_path):
    service = TranslationService(tmp_path)
    with pytest.raises(RuntimeError, match="未安装"):
        service.translate("beautiful world", "English")
    with pytest.raises(ValueError, match="1200"):
        service.translate("a" * 1201, "English")


@pytest.mark.parametrize("text,language,expected", [
    ("beautiful world", "English", "美丽"),
    ("The situation deteriorated rapidly.", "English", "恶化"),
    ("I am reading a book.", "English", "书"),
    ("今日はいい天気です。", "Japanese", "天气"),
])
def test_real_offline_translation(text, language, expected):
    root = Path(__file__).resolve().parents[1]
    service = LookupService(ResourceManager(PathManager(root)))
    if not service.translation.available(language):
        pytest.skip("Install offline models for integration tests")
    result = service.lookup(text)
    assert result.translated and expected in result.meaning
    assert "▁" not in result.meaning
    assert result.normalized_text == text
    assert not result.components


def test_dictionary_still_preferred():
    root = Path(__file__).resolve().parents[1]
    result = LookupService(ResourceManager(PathManager(root))).lookup("apple")
    assert result.meaning and not result.translated


@pytest.mark.parametrize("text, expected", [
    ("If it doesn’t rain, I’ll go to the library tomorrow.", ("不下雨", "图书馆")),
    ("It’s not guaranteed that he won’t come.", ("不能保证", "不会来")),
])
def test_typographic_apostrophes_keep_negation(text, expected):
    root = Path(__file__).resolve().parents[1]
    service = LookupService(ResourceManager(PathManager(root)))
    if not service.translation.available("English"):
        pytest.skip("Install offline models for integration tests")
    result = service.lookup(text)
    assert result.translated and all(word in result.meaning for word in expected)
    assert result.normalized_text == text
