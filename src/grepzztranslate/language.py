import re
import unicodedata

from .models import Token

JAPANESE = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uff66-\uff9f]")
KANA = re.compile(r"[\u3040-\u30ff\uff66-\uff9f]")
HAN = re.compile(r"[\u3400-\u9fff]")
# Common in Chinese sentences but rare as a pair inside kana-free Japanese words.
CHINESE_MARKERS = set("我你他她它的了吗呢吧是在很没这那么")


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", text)).strip()


def _encodable(char: str, encoding: str) -> bool:
    try:
        char.encode(encoding)
        return True
    except UnicodeEncodeError:
        return False


def simplified_only(text: str) -> int:
    """Han characters that Japanese text cannot contain (outside the Japanese character set)."""
    return sum(1 for c in HAN.findall(text) if not _encodable(c, "cp932"))


def japanese_only(text: str) -> int:
    """Han characters outside Simplified Chinese (Japanese shinjitai such as 図/経, or traditional forms)."""
    return sum(1 for c in HAN.findall(text) if _encodable(c, "cp932") and not _encodable(c, "gb2312"))


def distinctive_kana(text: str) -> int:
    """Hiragana, plus katakana in runs of two or more; lone katakana such as ー/イ/カ/エ are
    what OCR makes of hanzi strokes (一, 亻, 力, 工)."""
    text = re.sub(r"\s+", "", text)  # OCR puts spaces between CJK characters.
    hiragana = len(re.findall(r"[\u3041-\u309f]", text))
    runs = (m.group() for m in re.finditer(r"[\u30a1-\u30fa\u30fc]{2,}", text))
    return hiragana + sum(len(run) for run in runs if run.strip("ー"))


def japanese_score(japanese_reading: str, chinese_reading: str = "") -> int:
    """Evidence that OCR'd text is Japanese, given what the Japanese and Chinese engines read."""
    return distinctive_kana(japanese_reading) + japanese_only(chinese_reading)


def ambiguous_han(text: str) -> bool:
    """Kana-free Han text that could be read as either Chinese or Japanese."""
    return bool(HAN.search(text)) and not KANA.search(text)


def japanese_readable(text: str) -> bool:
    return ambiguous_han(text) and simplified_only(text) == 0


class LanguageDetector:
    def detect(self, text: str) -> str:
        kana = len(KANA.findall(text))
        han = len(HAN.findall(text))
        latin = len(re.findall(r"[A-Za-z]", text))
        if latin and latin > kana + han:
            return "English"
        if not kana + han:
            return "English" if latin else "Unknown"
        simplified = simplified_only(text)
        if kana and kana >= simplified:
            return "Japanese"
        if simplified > japanese_only(text):
            return "Chinese"
        if japanese_only(text):
            return "Japanese"
        if len(CHINESE_MARKERS.intersection(text)) >= 2:
            return "Chinese"
        return "Japanese"


def hiragana(text: str) -> str:
    return "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in text)


class JapaneseLanguageService:
    def __init__(self, dictionary_path=None) -> None:
        from sudachipy import dictionary, tokenizer

        self.dictionary = dictionary.Dictionary(dict=str(dictionary_path)) if dictionary_path else dictionary.Dictionary()
        self.tokenizer = self.dictionary.create()
        self.mode = tokenizer.Tokenizer.SplitMode.C

    def analyze(self, text: str) -> list[Token]:
        return [Token(m.surface(), hiragana(m.reading_form()), m.dictionary_form(), ", ".join(p for p in m.part_of_speech() if p != "*"))
                for m in self.tokenizer.tokenize(text, self.mode)]


class EnglishLanguageService:
    def candidates(self, text: str) -> list[str]:
        word = text.casefold().strip(" \"“”‘’.,!?;:()[]")
        candidates = [word]
        if word.endswith("ies"):
            candidates.append(word[:-3] + "y")
        if word.endswith("ied"):
            candidates.append(word[:-3] + "y")
        for suffix in ("ing", "ed"):
            if word.endswith(suffix) and len(word) > len(suffix) + 2:
                stem = word[:-len(suffix)]
                candidates.extend([stem + "e", stem])
                if len(stem) > 2 and stem[-1] == stem[-2]:
                    candidates.append(stem[:-1])
        if word.endswith("es"):
            candidates.append(word[:-2])
        if word.endswith("s") and not word.endswith("ss"):
            candidates.append(word[:-1])
        return list(dict.fromkeys(candidates))
