import asyncio
import json
from pathlib import Path

import pytest
from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QFont, QImage, QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QPushButton

from grepzztranslate.chinese import normalize_source, restore_punctuation
from grepzztranslate.config import Config, ConfigManager
from grepzztranslate.furigana import FuriganaText
from grepzztranslate.lookup import LookupService
from grepzztranslate.models import LookupResult, Token
from grepzztranslate.ocr import OCRService, ocr_candidates, select_ocr_text
from grepzztranslate.paths import PathManager
from grepzztranslate.resources import ResourceManager
from grepzztranslate.ui import LookupPopup

ROOT = Path(__file__).resolve().parents[1]


def real_service():
    service = LookupService(ResourceManager(PathManager(ROOT)))
    if not service.translation.available("Chinese"):
        pytest.skip("Install Chinese offline models for integration tests")
    return service


def test_ocr_prefers_engine_with_its_own_characters():
    # Japanese engine misreads simplified Chinese as kana-free look-alikes.
    chinese = {"en": "", "ja": "用 有 速 个 合 庠 枳 限 的 号", "zh": "用 有 这 个 仓 库 权 限 的 账 号"}
    assert select_ocr_text(chinese) == "用有这个仓库权限的账号"
    # Chinese engine misreads Japanese-only kanji (図 → 囡).
    japanese = {"en": "", "ja": "図 書 館", "zh": "囡 書 館"}
    assert select_ocr_text(japanese) == "図書館"
    assert select_ocr_text({"en": "", "ja": "具 体 的 な 説 明", "zh": "具 体 的 説 明"}) == "具体的な説明"
    assert select_ocr_text({"en": "", "ja": "", "zh": "图 书 馆"}) == "图书馆"
    assert select_ocr_text({"en": "beautiful world", "ja": "beautiful world", "zh": "beautiful world"}) == "beautiful world"
    assert ocr_candidates(japanese) == {"Japanese": "図書館", "Chinese": "囡書館"}


@pytest.mark.parametrize("ja, zh, expected", [
    # Real dark-mode screen captures at 150% scaling: the Japanese engine rewrites hanzi as
    # Japanese forms (对→対, 绿→録, 输→輸) and lone kana look-alikes (一→ー), which must not win.
    ("原 来 是 録 色 的 , 対 凋 后 色 , NAND 就 ー 」 它", "原 来 是 绿 色 的 ， 对 调 后 - 色 ， NAN D 就 到 它",
     "原来是绿色的，对调后 - 色， NAND 就到它"),
    ("思 完 全 ー 祥 コ 亟 祥 ー 看 ー NAND 就 是 色 。", "思 完 全 一 样 ， 亻 亟 样 一 看 ， NAND 就 是 - 色 。",
     "思完全一样，亻亟样一看， NAND 就是 - 色。"),
    ("速 也 明 了 お 陶 ℃ MOS 甦 会 取 反 ・ 輸 入 高 屯 平 吋 , NMOS 出 彳 主 イ 。",
     "这 也 说 明 了 知 阝 句 ℃ MOS 会 取 反 ' 输 入 高 电 平 时 ， NMOS 出 彳 主 低 。",
     "这也说明了知阝句 ℃ MOS 会取反 ' 输入高电平时， NMOS 出彳主低。"),
    # Real Japanese keeps the Japanese reading: kana runs and hiragana.
    ("コ ー ヒ ー を 飲 み ま す", "コ ー 匕 ー 飲 ", "コーヒーを飲みます"),
])
def test_ocr_choice_on_real_screen_readings(ja, zh, expected):
    assert select_ocr_text({"en": "", "ja": ja, "zh": zh}) == expected


def test_marian_punctuation_round_trip():
    assert normalize_source("你好，世界！（测试）１２３。") == "你好,世界!(测试)123."
    assert restore_punctuation("すみませんが, もう一度言っていただけますか?") == "すみませんが、もう一度言っていただけますか？"
    assert restore_punctuation("価格は3.5ドルです.") == "価格は3.5ドルです。"


def test_unknown_tokens_are_dropped():
    service = real_service().translation.chinese_japanese
    assert "<unk>" not in service.translate("办氵去是 - 入的红绿对调，再交给 NAND")


def test_old_default_config_gains_chinese_ocr(tmp_path):
    manager = ConfigManager(tmp_path / "config.json")
    manager.path.write_text(json.dumps({"ocr_languages": ["en", "ja"]}), encoding="utf-8")
    assert manager.load().ocr_languages == ["en", "ja", "zh"]
    manager.path.write_text(json.dumps({"ocr_languages": ["en"]}), encoding="utf-8")
    assert manager.load().ocr_languages == ["en"]
    assert Config().ocr_languages == ["en", "ja", "zh"]


@pytest.mark.parametrize("text, japanese, english", [
    ("今天天气很好，我们去公园散步吧。", "天気", "walk"),
    ("非常抱歉给您添麻烦了。", "迷惑", "sorry"),
    ("我在日本住了三年，但是日语还是说得不太好。", "日本語", "Japan"),
    ("图书馆", "図書館", "ibrary"),
])
def test_real_chinese_translation(text, japanese, english):
    result = real_service().lookup(text)
    assert result.language == "Chinese" and result.translated
    labels = dict(result.translations)
    assert japanese in labels["日语"] and english in labels["英语"]
    assert result.target_tokens and "".join(t.surface for t in result.target_tokens) == labels["日语"]
    assert result.normalized_text == text


def test_ambiguous_han_offers_switch_both_ways():
    service = real_service()
    japanese = service.lookup("手机")
    assert japanese.language == "Japanese" and japanese.alternate_language == "Chinese"
    chinese = service.lookup(japanese.alternate_text, japanese.alternate_language)
    assert chinese.language == "Chinese" and "携帯" in dict(chinese.translations)["日语"]
    assert chinese.alternate_language == "Japanese" and chinese.alternate_text == "手机"
    # Simplified-only characters cannot be Japanese, so no switch is offered.
    assert service.lookup("我们去公园吧").alternate_language == ""
    # Kana makes it Japanese for sure.
    assert service.lookup("今日はいい天気です。").alternate_language == ""


def test_switch_uses_other_ocr_reading():
    service = real_service()
    result = service.lookup("図書館", alternatives={"Japanese": "図書館", "Chinese": "囡书馆"})
    assert result.alternate_language == "Chinese" and result.alternate_text == "囡书馆"
    # Clearly simplified sentence: stray look-alikes from the Japanese engine do not offer a switch.
    sentence = service.lookup("用有这个仓库权限的账号登录并授权。",
                              alternatives={"Japanese": "用有速个合庠枳限的号登隶并授経。", "Chinese": "用有这个仓库权限的账号登录并授权。"})
    assert sentence.language == "Chinese" and sentence.alternate_language == ""
    # Japanese forms the Japanese engine writes for hanzi (对→対) are not evidence either.
    rewritten = service.lookup("原来是绿色的，对调后变成红色", alternatives={"Japanese": "原来是録色的,対凋后変成紅色"})
    assert rewritten.language == "Chinese" and rewritten.alternate_language == ""


def test_popup_shows_chinese_result_and_switch(qt_app):
    result = LookupResult("手机", "手机", "Chinese", translated=True, meaning="携帯電話\nCell phone.",
                          translations=[("日语", "携帯電話"), ("英语", "Cell phone.")],
                          target_tokens=[Token("携帯電話", "けいたいでんわ", "携帯電話", "名詞")],
                          alternate_language="Japanese", alternate_text="手机")
    popup = LookupPopup()
    requests = []
    popup.language_requested.connect(lambda text, language: requests.append((text, language)))
    popup.show_result(result, QRect(20, 20, 60, 20))
    assert popup.language.text() == "中文"
    assert popup.findChild(FuriganaText) is not None
    texts = [w.text() for w in popup.content.findChildren(type(popup.language))]
    assert "英语译文" in texts and "Cell phone." in texts and "手机" in texts
    switch = next(b for b in popup.content.findChildren(QPushButton) if b.objectName() == "switch")
    QTest.mouseClick(switch, Qt.MouseButton.LeftButton)
    assert requests == [("手机", "Japanese")]
    popup.close()


def test_real_windows_ocr_reads_simplified_chinese(qt_app):
    if not any(x.startswith("zh-Hans") for x in OCRService.available_languages()):
        pytest.skip("Install Windows Simplified Chinese OCR")
    text = "用有这个仓库权限的账号登录"
    image = QImage(650, 100, QImage.Format.Format_RGB32)
    image.fill(Qt.GlobalColor.white)
    painter = QPainter(image)
    painter.setPen(Qt.GlobalColor.black)
    font = QFont("Microsoft YaHei")
    font.setPixelSize(38)
    painter.setFont(font)
    painter.drawText(20, 60, text)
    painter.end()
    actual, candidates = asyncio.run(OCRService(["en", "ja", "zh"]).recognize_detailed(image))
    assert actual == text
    assert candidates["Chinese"] == text
