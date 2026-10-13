"""Run the fixed Japanese reading corpus locally; semantic scoring remains manual."""
import argparse
import json
import os
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--backend', choices=['lfm', 'cat', 'nano'], required=True)
    parser.add_argument('--model', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--runtime', type=Path, default=ROOT / 'resources/translation/ja_en_lfm/runtime')
    args = parser.parse_args()
    from grepzztranslate.translation import TranslationService
    bridge = TranslationService(ROOT / 'resources/translation')
    from grepzztranslate.japanese_direct import JapaneseDirectService
    direct = JapaneseDirectService(args.model)
    cases = json.loads((ROOT / 'tests/data/japanese_translation_cases.json').read_text(encoding='utf-8'))
    results = []
    for case in cases:
        text = case['source']
        if args.backend == 'nano':
            start = time.monotonic()
            chinese = direct.translate(text)
            result = {**case, 'chinese': chinese, 'seconds': round(time.monotonic() - start, 3)}
            results.append(result)
            print(json.dumps(result, ensure_ascii=False), flush=True)
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding='utf-8')
            continue
        if args.backend == 'lfm':
            prompt = '<|im_start|>system\nTranslate to English.<|im_end|>\n<|im_start|>user\n' + text + '<|im_end|>\n<|im_start|>assistant\n'
        else:
            prompt = '<|user|>Translate the following Japanese text into English.\n\n' + text + '</s><|assistant|>'
        runtime = args.runtime.resolve()
        start = time.monotonic()
        env = os.environ.copy()
        env['GGML_BACKEND_DL_PATH'] = str(runtime)
        proc = subprocess.run([str(runtime / 'llama-completion.exe'), '-m', str(args.model.resolve()), '-p', prompt,
                               '-no-cnv', '--no-display-prompt', '--no-escape', '--simple-io', '--offline',
                               '-c', '4096', '-n', '1024', '-t', '4', '--temp', '0', '--seed', '42'],
                              cwd=runtime, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=90,
                              creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        if proc.returncode:
            raise RuntimeError(proc.stderr.decode('utf-8', errors='replace')[-2000:])
        english = proc.stdout.decode('utf-8').strip().removesuffix('[end of text]').strip()
        chinese = bridge._translate_pair(english, 'en_zh')
        result = {**case, 'english': english, 'chinese': chinese, 'seconds': round(time.monotonic() - start, 3)}
        results.append(result)
        print(json.dumps(result, ensure_ascii=False), flush=True)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding='utf-8')


if __name__ == '__main__':
    main()
