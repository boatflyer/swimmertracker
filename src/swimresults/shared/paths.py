from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]
TEMPLATES_DIR = PROJECT_ROOT / "templates"
STATIC_DIR = PROJECT_ROOT / "static"
MIGRATIONS_DIR = PROJECT_ROOT / "migrations" / "results"
RESOURCES_DIR = PROJECT_ROOT / "resources"
DEFAULT_STANDARDS_DB_PATH = RESOURCES_DIR / "standards.sqlite"
