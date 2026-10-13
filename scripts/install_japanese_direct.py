"""Install the small direct Japanese-Chinese model (upstream model card: MIT)."""
import json
import shutil
from pathlib import Path
from install_japanese_model import download, sha256

ROOT = Path(__file__).resolve().parents[1]
REPO = 'telecomadm1145/NanoSakura-0.3B-Onnx'
REVISION = 'a46f2ed2dd1b8a601f0d8f5cb381804e745fae72'
FILES = {
    'i8/encoder.onnx': (165539887, '985b9765ae200b3bf012074904e6317a06965e9d593d5394530a331c3c05aac4'),
    'i8/cross_kv.onnx': (14243628, '1dac4a88a9b43c346a07810fa60f5cd8d8f9ab1c81cee55d8d96bf7415b3b7b7'),
    'i8/decoder_step.onnx': (110929406, '802ce8c28dc01cbfd5ad72f628b46cc83208f4bab02f34586c449e93403b092e'),
}
SMALL = {'i8/config.json': 'a724b4a48d6421dba2758f9da4d6660a24cd4eaa',
         'tokenizer.json': 'b2f37442c47fa9cfb5495647d07e0df841d93669',
         'README.md': 'bf6258f3cba760033717d4ec288550c75639059b'}


def install():
    cache = ROOT / 'build/model-downloads/nanosakura'
    destination = ROOT / 'resources/translation/ja_zh_nano'
    base = f'https://huggingface.co/{REPO}/resolve/{REVISION}/'
    for name, (size, digest) in FILES.items():
        download(base + name, cache / name, size, digest)
    # tokenizer JSON is larger than the legacy small-metadata helper's limit.
    import urllib.request
    import hashlib
    for name, blob in SMALL.items():
        target = cache / name
        data = target.read_bytes() if target.exists() else b''
        if hashlib.sha1(f'blob {len(data)}\0'.encode() + data).hexdigest() != blob:
            with urllib.request.urlopen(base + name, timeout=30) as response:
                data = response.read(6_000_001)
            if len(data) > 6_000_000 or hashlib.sha1(f'blob {len(data)}\0'.encode() + data).hexdigest() != blob:
                raise RuntimeError('Model metadata checksum mismatch')
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
    destination.mkdir(parents=True, exist_ok=True)
    (destination / 'metadata.json').write_text('{"format_version":0}', encoding='utf-8')
    hashes = {}
    for name in [*FILES, *SMALL]:
        filename = 'README-upstream.md' if name == 'README.md' else Path(name).name
        target = destination / filename
        temporary = target.with_suffix(target.suffix + '.part')
        shutil.copyfile(cache / name, temporary)
        digest = sha256(temporary)
        if digest != sha256(cache / name):
            raise RuntimeError('Installed file checksum mismatch')
        temporary.replace(target)
        hashes[filename] = digest
    (destination / 'provenance.json').write_text(json.dumps({'repository': REPO, 'revision': REVISION,
        'license': 'MIT (declared in upstream model card)', 'files_sha256': hashes}, indent=2), encoding='utf-8')
    (destination / 'metadata.json').write_text(json.dumps({'backend': 'nanosakura-onnx-int8',
        'format_version': 1, 'license': 'MIT', 'model': 'NanoSakura-0.3B-Onnx'}), encoding='utf-8')
    print(f'Installed direct Japanese-Chinese model: {destination}')


if __name__ == '__main__':
    install()
