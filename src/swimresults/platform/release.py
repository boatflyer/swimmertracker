from functools import lru_cache
from hashlib import sha256

from swimresults.shared.paths import PROJECT_ROOT


@lru_cache(maxsize=1)
def build_id() -> str:
    digest = sha256()
    for folder, suffixes in (
        ("src/swimresults", {".py"}),
        ("templates", {".html"}),
        ("static", {".js", ".css", ".svg", ".woff2", ".png"}),
        ("migrations/results", {".sql"}),
    ):
        for path in sorted((PROJECT_ROOT / folder).rglob("*")):
            if path.suffix not in suffixes:
                continue
            digest.update(str(path.relative_to(PROJECT_ROOT)).encode())
            digest.update(path.read_bytes())
    return digest.hexdigest()[:20]
