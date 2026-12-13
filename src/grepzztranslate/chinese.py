"""Offline Chinese-to-Japanese translation with the OPUS-MT zho-jpn model (CTranslate2 INT8)."""
import json
import re
from pathlib import Path

# Same punctuation folding as the upstream OPUS-MT preprocess.sh for zho sources.
_PUNCT = str.maketrans({'，': ',', '、': ',', '”': '"', '“': '"', '∶': ':', '：': ':', '？': '?', '《': '"',
                        '》': '"', '）': ')', '！': '!', '（': '(', '；': ';', '」': '"', '「': '"', '～': '~',
                        '’': "'", '━': '-', '〈': '<', '〉': '>', '【': '[', '】': ']', '％': '%'})
_FULLWIDTH_DIGITS = {ord(c): str(i) for i, c in enumerate('０１２３４５６７８９')}
_JAPANESE_CHAR = r'[぀-ヿ㐀-鿿ｦ-ﾟ）」』]'


def normalize_source(text: str) -> str:
    text = text.translate(_PUNCT).replace('…', '...').translate(_FULLWIDTH_DIGITS)
    text = re.sub(r'[。．] *', '. ', text)
    text = re.sub(r'[⁠​﻿]', '', re.sub(r'[\x00-\x1f\x7f]', ' ', text))
    return re.sub(r' +', ' ', text).strip()


def restore_punctuation(text: str) -> str:
    # Inputs are folded to ASCII punctuation, so fold back after Japanese characters.
    for ascii_mark, japanese_mark in (('.', '。'), (',', '、'), ('?', '？'), ('!', '！')):
        text = re.sub(rf'(?<={_JAPANESE_CHAR})\{ascii_mark}(?!\d) *', japanese_mark, text)
    return text.strip()


def split_sentences(text: str) -> list[str]:
    return [part.strip() for part in re.split(r'(?<=[。！？!?])\s*|\n+', text) if part.strip()]


class ChineseJapaneseService:
    FILES = ('model/model.bin', 'model/source_vocabulary.json', 'model/target_vocabulary.json',
             'source.spm', 'target.spm')

    def __init__(self, root: Path):
        self.root = root
        self._engine = None

    def available(self) -> bool:
        try:
            if not all((self.root / name).is_file() and (self.root / name).stat().st_size for name in self.FILES):
                return False
            metadata = json.loads((self.root / 'metadata.json').read_text(encoding='utf-8'))
            return metadata.get('backend') == 'opus-mt-marian-ct2-int8' and metadata.get('format_version') == 1
        except (OSError, ValueError, AttributeError):
            return False

    def _load(self):
        if self._engine is None:
            import ctranslate2
            import sentencepiece

            source = sentencepiece.SentencePieceProcessor(model_file=str(self.root / 'source.spm'))
            translator = ctranslate2.Translator(str(self.root / 'model'), device='cpu', compute_type='int8',
                                                intra_threads=4)
            self._engine = (source, translator)
        return self._engine

    def translate(self, text: str) -> str:
        if not text.strip():
            raise ValueError('没有可翻译的中文文字。')
        if len(text) > 1200:
            raise ValueError('选区文字超过 1200 字符，请分段选择。')
        if not self.available():
            raise RuntimeError('中日模型资源不完整，请运行 scripts/install_chinese_japanese.py。')
        source, translator = self._load()
        tokens = [source.encode(normalize_source(sentence), out_type=str) for sentence in split_sentences(text)]
        tokens = [sentence for sentence in tokens if sentence]
        if any(len(sentence) > 256 for sentence in tokens):
            raise ValueError('单句过长，请缩小选区后重试。')
        results = translator.translate_batch(tokens, beam_size=4, max_decoding_length=512)
        decoded = [''.join(t for t in result.hypotheses[0] if t != '<unk>').replace('▁', ' ').strip()
                   for result in results]
        if not all(decoded):
            raise RuntimeError('本次中日翻译未生成结果，请检查原文。')
        return restore_punctuation(''.join(decoded))
