"""Install the direct Chinese-Japanese OPUS-MT model (CC-BY-4.0) as CTranslate2 INT8.

The Hugging Face copy (Helsinki-NLP/opus-mt-tc-big-zh-ja) has a broken merged vocabulary,
so this converts the original Marian release, which keeps separate source/target vocabularies.
"""
import json
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from install_japanese_direct import download, sha256  # noqa: E402

URL = ('https://object.pouta.csc.fi/Tatoeba-MT-models/zho-jpn/'
       'opusTCv20210807-sepvoc_transformer-big_2022-07-28.zip')
SIZE = 776428705
SHA256 = 'bee6b96f9ab1abe50808374d926c2211798a2437ed684d700fc37f5da4d7d1da'
PREFIX = 'opusTCv20210807-sepvoc.spm32k-spm32k.'
MODEL = PREFIX + 'transformer-big.model1.npz.best-perplexity.npz'
VOCABS = (PREFIX + 'src.vocab', PREFIX + 'trg.vocab')
KEEP = ('source.spm', 'target.spm', 'LICENSE', 'README.md')


def write_yaml_vocab(source: Path, target: Path) -> int:
    # The converter reads "token: index" lines; JSON quoting is valid YAML for any token.
    tokens = [line for line in source.read_text(encoding='utf-8').split('\n') if line]
    with target.open('w', encoding='utf-8') as output:
        for index, token in enumerate(tokens):
            output.write(f'{json.dumps(token, ensure_ascii=False)}: {index}\n')
    return len(tokens)


def install():
    from ctranslate2.converters import MarianConverter

    archive = ROOT / 'build/model-downloads/zh_ja_marian.zip'
    destination = ROOT / 'resources/translation/zh_ja'
    download(URL, archive, SIZE, SHA256)
    (ROOT / 'build').mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT / 'build') as work:
        work = Path(work)
        with zipfile.ZipFile(archive) as package:
            for name in (MODEL, *VOCABS, *KEEP):
                package.extract(name, work)
        vocab_paths = []
        for name, label in zip(VOCABS, ('src', 'trg')):
            target = work / f'{label}.yml'
            if write_yaml_vocab(work / name, target) != 32000:
                raise RuntimeError('Unexpected vocabulary size')
            vocab_paths.append(str(target))
        staging = work / 'zh_ja'
        print('Converting zh-ja model to CTranslate2 INT8 (about 1 minute)...', flush=True)
        MarianConverter(str(work / MODEL), vocab_paths).convert(str(staging / 'model'), quantization='int8', force=True)
        for name in KEEP:
            shutil.copyfile(work / name, staging / ('README-upstream.md' if name == 'README.md' else name))
        (staging / 'provenance.json').write_text(json.dumps({
            'url': URL, 'sha256': SHA256, 'license': 'CC-BY-4.0',
            'authors': 'Language Technology Research Group at the University of Helsinki (OPUS-MT, Tatoeba-Challenge)',
            'conversion': 'ctranslate2 MarianConverter, int8',
            'files_sha256': {p.relative_to(staging).as_posix(): sha256(p) for p in sorted(staging.rglob('*')) if p.is_file()},
        }, indent=2), encoding='utf-8')
        (staging / 'metadata.json').write_text(json.dumps({
            'backend': 'opus-mt-marian-ct2-int8', 'format_version': 1, 'license': 'CC-BY-4.0',
            'model': 'opusTCv20210807-sepvoc_transformer-big_2022-07-28 (zho-jpn)'}), encoding='utf-8')
        if destination.exists():
            shutil.rmtree(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(staging), destination)
    sys.path.insert(0, str(ROOT / 'src'))
    from grepzztranslate.chinese import ChineseJapaneseService
    sample = ChineseJapaneseService(destination).translate('今天天气很好。')
    if not sample:
        raise RuntimeError('Installed zh-ja model produced no output')
    print(f'Installed direct Chinese-Japanese model: {destination} (sample: {sample})', flush=True)


if __name__ == '__main__':
    install()
