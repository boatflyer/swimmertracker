import gzip
import hashlib
from pathlib import Path
import re


def fingerprint_assets(directory: Path) -> str:
    assets = directory / 'assets'
    paths = sorted(path for path in assets.rglob('*') if path.is_file() and path.suffix != '.gz')
    digest = hashlib.sha256(Path(__file__).read_bytes())
    digest.update(hashlib.sha256((directory / 'index.html').read_bytes()).digest())
    for path in paths:
        digest.update(path.relative_to(assets).as_posix().encode() + b'\0')
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    fingerprint = digest.hexdigest()[:20]
    prefix = f'/demo/assets/{fingerprint}/'
    for path in [directory / 'index.html', *paths]:
        if path.suffix not in {'.html', '.css', '.js', '.svg'}:
            continue
        content = path.read_text().replace('/static/', '/demo/assets/')
        content = re.sub(r'(/demo/assets/[^\s\"\'<>?#]+)\?v=[0-9a-f]+', r'\1', content)
        path.write_text(content.replace('/demo/assets/', prefix))
    for path in paths:
        if path.suffix in {'.json', '.css', '.js', '.svg', '.hy3'}:
            encoded = path.read_bytes()
            compressed = gzip.compress(encoded, compresslevel=9, mtime=0)
            if len(compressed) < len(encoded):
                path.with_suffix(path.suffix + '.gz').write_bytes(compressed)
    staging = directory / 'fingerprinted-assets'
    assets.rename(staging)
    assets.mkdir()
    staging.rename(assets / fingerprint)
    return prefix


