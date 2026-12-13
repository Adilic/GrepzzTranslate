"""Run the fixed Chinese corpus through zh->ja / zh->en; semantic scoring remains manual.

Uses the installed runtime models (resources/translation/zh_ja, zh_en). The English-pivot
comparison runs only if an Argos en->ja package is unpacked at build/candidates/en_ja.
"""
import argparse
import json
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def timed(fn, text):
    start = time.monotonic()
    out = fn(text)
    return out, round(time.monotonic() - start, 3)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    from grepzztranslate.translation import TranslationService
    service = TranslationService(ROOT / 'resources/translation')
    pivot_root = ROOT / 'build/candidates'
    pivot = TranslationService(pivot_root) if (pivot_root / 'en_ja/model/model.bin').is_file() else None
    cases = json.loads((ROOT / 'tests/data/chinese_translation_cases.json').read_text(encoding='utf-8'))
    results = []
    for case in cases:
        english, t_en = timed(lambda text: service._translate_pair(text, 'zh_en'), case['source'])
        direct, t_direct = timed(service.chinese_japanese.translate, case['source'])
        result = {**case, 'english_argos': english, 'japanese_direct': direct,
                  'seconds': {'zh_en': t_en, 'direct': t_direct}}
        if pivot:
            japanese, t_pivot = timed(lambda text: pivot._translate_pair(text, 'en_ja'), english)
            result['japanese_pivot'] = japanese
            result['seconds']['pivot_total'] = round(t_en + t_pivot, 3)
        results.append(result)
        print(json.dumps(result, ensure_ascii=False), flush=True)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(results, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
