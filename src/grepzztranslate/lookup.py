import logging
import re
import sys

from .dictionary import EnglishDictionaryService, JapaneseDictionaryService
from .language import (EnglishLanguageService, JapaneseLanguageService, LanguageDetector, ambiguous_han,
                       japanese_readable, japanese_score, normalize, simplified_only)
from .models import LookupResult
from .resources import ResourceManager
from .translation import TranslationService

log = logging.getLogger(__name__)


class LookupService:
    def __init__(self, resources: ResourceManager) -> None:
        self.english = EnglishDictionaryService(resources.dictionary_path("english"))
        self.japanese = JapaneseDictionaryService(resources.dictionary_path("japanese"))
        self.english_language = EnglishLanguageService()
        self.translation = TranslationService(resources.paths.resources / "translation")
        self.japanese_language = None
        self.japanese_error = ""
        try:
            custom = resources.paths.resources / "sudachi" / "system.dic"
            if getattr(sys, "frozen", False) and not custom.is_file():
                raise FileNotFoundError("缺少 resources/sudachi/system.dic，请完整解压发行包。")
            self.japanese_language = JapaneseLanguageService(custom if custom.exists() else None)
        except Exception:
            log.exception("Sudachi initialization failed")
            self.japanese_error = "Sudachi 读音资源不可用，请安装依赖或重新加载资源。"

    def lookup(self, text: str, language: str = "", alternatives: dict[str, str] | None = None) -> LookupResult:
        """language forces Japanese/Chinese; alternatives are other OCR readings of the same image."""
        normalized = normalize(text)
        language = language or LanguageDetector().detect(normalized)
        log.info("Detected language: %s; Dictionary lookup", language)
        result = LookupResult(text, normalized, language)
        if not normalized:
            result.message = "No text recognized.\n没有识别到文字，请重新框选完整单词并留少量边距。"
            return result
        if language == "Unknown":
            result.message = "Unsupported language.\n当前支持英语、日语和中文，请检查识别原文。"
            return result
        self._set_alternate(result, alternatives or {})
        if language == "Chinese":
            return self._lookup_chinese(result)
        entry = None
        try:
            if language == "English":
                result.source = self.english.description()
                for candidate in self.english_language.candidates(normalized):
                    entry = self.english.lookup(candidate)
                    if entry:
                        break
            else:
                result.source = self.japanese.description()
                if self.japanese_language:
                    result.tokens = self.japanese_language.analyze(normalized)
                    result.reading = "".join(t.reading if t.reading != "*" else t.surface for t in result.tokens)
                entry = self.japanese.lookup(normalized)
                if not entry and len(result.tokens) == 1:
                    entry = self.japanese.lookup(result.tokens[0].dictionary_form)
        except Exception as exc:
            log.exception("Dictionary lookup failed")
            result.message = str(exc)
            return result
        if entry:
            for field in ("headword", "phonetic", "part_of_speech", "meaning"):
                setattr(result, field, entry.get(field))
            result.reading = result.reading or entry.get("reading")
            log.info("Lookup success")
        elif self.translation.available(language):
            try:
                result.meaning = self.translation.translate(normalized, language)
                result.translated = True
                result.source = "本地离线翻译 · " + ("日→中 · NanoSakura" if language == "Japanese" else "英→中")
                log.info("Offline translation complete: %s", language)
            except Exception as exc:
                log.exception("Offline translation failed")
                result.message = str(exc)
        elif language == "English" and len(normalized.split()) > 1:
            words = list(dict.fromkeys(re.findall(r"[A-Za-z]+(?:['’\-][A-Za-z]+)*", normalized)))
            for word in words[:12]:
                component = self.lookup(word)
                if component.meaning:
                    result.components.append(component)
            result.message = "本地词库未收录整个短语/句子。\n以下为逐词释义，不是整句翻译。"
            if not result.components:
                result.message += "\n其中也没有匹配的单词，请检查 OCR 原文或专有名称。"
            if len(words) > 12:
                result.message += "\n本次仅查询前 12 个不同单词。"
            log.info("Phrase lookup: %d component matches", len(result.components))
        else:
            result.message = "No definition found.\n文字已识别，但当前词库未收录。可修正 OCR 文字后重查。"
            if language == "English":
                result.suggestions = self.english.suggest(normalized)
            elif "演示词库" in result.source:
                result.message += "\n日语目前仍是演示词库，读音由 Sudachi 提供。"
            log.info("Lookup failed: no definition")
        if language == "Japanese" and self.japanese_error:
            result.message = "\n".join(filter(None, [result.message, self.japanese_error]))
        return result

    def _set_alternate(self, result: LookupResult, alternatives: dict[str, str]) -> None:
        def plausible_japanese(text: str, simplified: int) -> bool:
            # A couple of stray look-alikes in a clearly simplified sentence is not a Japanese reading.
            evidence = japanese_score(text, alternatives.get("Chinese", ""))
            return evidence > 0 and evidence * 2 >= simplified

        if result.language == "Japanese" and ambiguous_han(result.normalized_text) and self.translation.available("Chinese"):
            result.alternate_language = "Chinese"
        elif result.language == "Chinese" and (japanese_readable(result.normalized_text) or plausible_japanese(
                alternatives.get("Japanese", ""), simplified_only(result.normalized_text))):
            result.alternate_language = "Japanese"
        if result.alternate_language:
            result.alternate_text = normalize(alternatives.get(result.alternate_language) or result.normalized_text)

    def _lookup_chinese(self, result: LookupResult) -> LookupResult:
        result.source = "本地离线翻译 · 中→日 OPUS-MT · 中→英 Argos"
        try:
            japanese, english = self.translation.translate_chinese(result.normalized_text)
        except Exception as exc:
            log.exception("Chinese translation failed")
            result.message = str(exc)
            return result
        result.translations = [("日语", japanese), ("英语", english)]
        result.meaning = f"{japanese}\n{english}"
        result.translated = True
        if self.japanese_language:
            try:
                result.target_tokens = self.japanese_language.analyze(japanese)
            except Exception:
                log.exception("Sudachi reading of translation failed")
        log.info("Offline translation complete: Chinese")
        return result
