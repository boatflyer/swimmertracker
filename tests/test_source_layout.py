import ast
from dataclasses import asdict
import importlib.util
import json
from pathlib import Path

from swimresults.api.registry import API_PATHS, QUERY_SPECS
from swimresults.shared.paths import (
    MIGRATIONS_DIR,
    PROJECT_ROOT,
    STATIC_DIR,
    TEMPLATES_DIR,
)
from tests.test_cleanup_workflows import populated


GROUPS = {
    "access",
    "admin",
    "api",
    "athletes",
    "clubs",
    "imports",
    "meets",
    "platform",
    "results",
    "runtime",
    "shared",
}
FEATURES = GROUPS - {"shared", "platform", "runtime", "api"}


def test_source_groups_and_dependency_boundaries():
    source = PROJECT_ROOT / "src" / "swimresults"
    assert {
        p.name for p in source.iterdir() if p.is_dir() and p.name != "__pycache__"
    } == GROUPS
    for old in (
        "app",
        "infra",
        "auth",
        "adminpanel",
        "auditlog",
        "dashboard",
        "exports",
        "hy3",
        "meet_manager",
        "notifications",
        "queries",
        "relays",
        "seasonal_roster",
        "spreadsheet",
        "standards",
        "swimmers",
    ):
        assert importlib.util.find_spec(f"swimresults.{old}") is None
    for path in source.rglob("*.py"):
        relative = path.relative_to(source)
        group = relative.parts[0]
        package = "swimresults." + ".".join(relative.parts[:-1])
        for node in ast.walk(ast.parse(path.read_text())):
            modules = []
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                module = node.module or ""
                if node.level:
                    module = importlib.util.resolve_name(
                        "." * node.level + module, package
                    )
                modules = [module]
            for module in modules:
                if not module.startswith("swimresults."):
                    continue
                target = module.split(".")[1]
                assert target in GROUPS, (relative, module)
                if group == "shared":
                    assert target == "shared", (relative, module)
                if group in FEATURES:
                    assert target != "runtime", (relative, module)
                    if module.endswith((".web", "_web")):
                        assert target == group, (relative, module)


def test_route_and_query_contracts_survive_consolidation(populated):
    _, app, _ = populated
    actual = {
        "routes": sorted(
            (rule.rule, rule.endpoint, sorted(rule.methods), rule.defaults)
            for rule in app.url_map.iter_rules()
        ),
        "queries": {key: asdict(spec) for key, spec in QUERY_SPECS.items()},
        "paths": API_PATHS,
    }
    expected = json.loads(
        Path(__file__)
        .with_name("fixtures")
        .joinpath("source_layout_contract.json")
        .read_text()
    )
    assert (
        json.loads(json.dumps(actual, default=lambda value: sorted(value))) == expected
    )
    assert Path(app.template_folder) == TEMPLATES_DIR
    assert Path(app.static_folder) == STATIC_DIR
    assert MIGRATIONS_DIR == PROJECT_ROOT / "migrations" / "results"
