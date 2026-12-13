"""Install the small direct Japanese-Chinese model (upstream model card: MIT)."""
import concurrent.futures
import hashlib
import json
import os
import shutil
import ssl
import subprocess
import time
import urllib.request
from pathlib import Path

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


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def ensure_certificate_chain(url):
    """Let Windows fetch a missing intermediate certificate before Python connects.

    Some servers (object.pouta.csc.fi) omit the intermediate. Windows downloads it on
    first use and caches it in the system store, which Python reads; OpenSSL alone cannot.
    """
    try:
        urllib.request.urlopen(urllib.request.Request(url, method="HEAD"), timeout=30).close()
        return
    except Exception as error:  # the real download reports any other failure
        if not isinstance(getattr(error, "reason", None), ssl.SSLCertVerificationError):
            return
    print("Python 无法验证证书链，正在让 Windows 补全中间证书…", flush=True)
    try:
        subprocess.run(["powershell", "-NoProfile", "-Command",
                        "Invoke-WebRequest -UseBasicParsing -Method Head -Uri $env:GREPZZ_CERT_URL | Out-Null"],
                       env={**os.environ, "GREPZZ_CERT_URL": url}, check=False, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        pass


def download(url, destination, size, expected, chunk_size=8 * 1024 * 1024):
    """Resume bounded HTTP ranges, then verify the complete file before use."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists() and destination.stat().st_size == size and sha256(destination) == expected:
        print(f"Verified cached {destination.name}", flush=True)
        return
    chunks = destination.parent / (destination.name + ".chunks")
    chunks.mkdir(exist_ok=True)
    ensure_certificate_chain(url)

    def part(start):
        end = min(start + chunk_size, size) - 1
        target = chunks / str(start)
        if target.exists() and target.stat().st_size == end - start + 1:
            return target
        for attempt in range(3):
            try:
                separator = "&" if "?" in url else "?"
                request = urllib.request.Request(url + f"{separator}part={start}&verify={time.time_ns()}",
                                                 headers={"Range": f"bytes={start}-{end}"})
                with urllib.request.urlopen(request, timeout=30) as response:
                    if response.status != 206 or response.headers.get("Content-Range") != f"bytes {start}-{end}/{size}":
                        raise RuntimeError("Unexpected HTTP range response")
                    data = response.read(end - start + 2)
                if len(data) != end - start + 1:
                    raise RuntimeError("Truncated download")
                temporary = target.with_suffix(".part")
                temporary.write_bytes(data)
                temporary.replace(target)
                print(f"Downloaded {destination.name}: {end + 1:,}/{size:,}", flush=True)
                return target
            except Exception:
                if attempt == 2:
                    raise
        raise RuntimeError("Download failed")

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        parts = list(pool.map(part, range(0, size, chunk_size)))
    temporary = destination.with_suffix(destination.suffix + ".part")
    with temporary.open("wb") as output:
        for path in parts:
            with path.open("rb") as source:
                shutil.copyfileobj(source, output)
    if sha256(temporary) != expected:
        raise RuntimeError(f"Checksum mismatch for {destination.name}; discard its .chunks cache before retrying")
    temporary.replace(destination)


def install():
    cache = ROOT / 'build/model-downloads/nanosakura'
    destination = ROOT / 'resources/translation/ja_zh_nano'
    base = f'https://huggingface.co/{REPO}/resolve/{REVISION}/'
    for name, (size, digest) in FILES.items():
        download(base + name, cache / name, size, digest)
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
