"""ネットワークを使わない CPU 翻訳。モデルは初回のみ読み込む。"""
import json
import re
from pathlib import Path

from .chinese import ChineseJapaneseService
from .japanese_direct import JapaneseDirectService


class TranslationService:
    def __init__(self, root: Path):
        self.root = root
        self.models = {}
        self.japanese_direct = JapaneseDirectService(root / "ja_zh_nano")
        self.chinese_japanese = ChineseJapaneseService(root / "zh_ja")

    def _argos_available(self, pair: str) -> bool:
        return ((self.root / pair / "model" / "model.bin").is_file()
                and (self.root / pair / "sentencepiece.model").is_file())

    def available(self, language: str) -> bool:
        if language == "Japanese":
            return self.japanese_direct.available()
        if language == "Chinese":
            return self.chinese_japanese.available() and self._argos_available("zh_en")
        return self._argos_available("en_zh")

    def translate_chinese(self, text: str) -> tuple[str, str]:
        """Chinese source to (Japanese, English)."""
        if len(text) > 1200:
            raise ValueError("选区文字超过 1200 字符，请分段选择，以保证翻译速度。")
        if not self.available("Chinese"):
            raise RuntimeError("未安装中文离线翻译模型，请运行 setup-dev.ps1 或使用包含 resources/translation 的完整发行版。")
        return self.chinese_japanese.translate(text), self._translate_pair(text, "zh_en")

    def translate(self, text: str, language: str) -> str:
        if len(text) > 1200:
            raise ValueError("选区文字超过 1200 字符，请分段选择，以保证翻译速度。")
        if not self.available(language):
            raise RuntimeError("未安装离线翻译模型，请使用包含 resources/translation 的完整发行版。")
        if language == "Japanese":
            return self.japanese_direct.translate(text)
        if language == "Chinese":
            raise ValueError("中文原文请使用 translate_chinese")
        return self._translate_pair(text, "en_zh")

    def _translate_pair(self, text: str, pair: str) -> str:
        if pair == "en_zh":
            # The English tokenizer mishandles typographic apostrophes in contractions,
            # which can drop negation. Normalize only the model input, not the original.
            text = text.translate(str.maketrans({"’": "'", "‘": "'", "ʼ": "'"}))
        if pair not in self.models:
            import ctranslate2
            import sentencepiece

            path = self.root / pair
            tokenizer = sentencepiece.SentencePieceProcessor(model_file=str(path / "sentencepiece.model"))
            translator = ctranslate2.Translator(str(path / "model"), device="cpu", compute_type="int8", intra_threads=4)
            metadata = json.loads((path / "metadata.json").read_text(encoding="utf-8"))
            self.models[pair] = (tokenizer, translator, metadata.get("target_prefix", ""))
        tokenizer, translator, prefix = self.models[pair]
        sentences = [part.strip() for part in re.split(r"(?<=[.!?。！？])\s*|\n+", text) if part.strip()]
        tokens = [tokenizer.encode(sentence, out_type=str) for sentence in sentences]
        if any(len(sentence) > 256 for sentence in tokens):
            raise ValueError("单句过长，请缩小选区后重试。")
        results = translator.translate_batch(tokens, target_prefix=[[prefix]] * len(tokens) if prefix else None,
                                             beam_size=4, max_input_length=0, max_decoding_length=512,
                                             replace_unknowns=True, length_penalty=0.2)
        decoded = [tokenizer.decode(result.hypotheses[0]).replace("▁", " ").removeprefix(prefix).strip() for result in results]
        if not all(decoded):
            raise RuntimeError("本次离线翻译未生成结果，请检查识别原文。")
        return " ".join(decoded)
