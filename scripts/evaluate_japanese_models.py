"""Run the fixed Japanese reading corpus through the direct model; semantic scoring remains manual."""
import argparse
import json
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model', type=Path, default=ROOT / 'resources/translation/ja_zh_nano')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    from grepzztranslate.japanese_direct import JapaneseDirectService
    direct = JapaneseDirectService(args.model)
    cases = json.loads((ROOT / 'tests/data/japanese_translation_cases.json').read_text(encoding='utf-8'))
    results = []
    for case in cases:
        start = time.monotonic()
        chinese = direct.translate(case['source'])
        result = {**case, 'chinese': chinese, 'seconds': round(time.monotonic() - start, 3)}
        results.append(result)
        print(json.dumps(result, ensure_ascii=False), flush=True)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding='utf-8')


if __name__ == '__main__':
    main()
