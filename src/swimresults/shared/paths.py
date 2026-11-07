import re
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]
TEMPLATES_DIR = PROJECT_ROOT / "templates"
STATIC_DIR = PROJECT_ROOT / "static"
MIGRATIONS_DIR = PROJECT_ROOT / "migrations" / "results"
RESOURCES_DIR = PROJECT_ROOT / "resources"
DEFAULT_STANDARDS_DB_PATH = RESOURCES_DIR / "standards.sqlite"
HISTORICAL_STANDARDS_PATH = RESOURCES_DIR / "standards_history.json"


def original_upload_name(value: str) -> str:
    return re.sub(r"^(?:\d{8}T\d{6}(?:\d{6})?-\d+-(?:[a-f0-9]{8,64}-)?)+", "", Path(str(value)).name)
