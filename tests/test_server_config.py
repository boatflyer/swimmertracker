from __future__ import annotations

from fnmatch import fnmatchcase
from http.client import HTTPConnection
from pathlib import Path
import subprocess
from threading import Thread
import tomllib

import pytest
from flask import Flask, request, url_for
from flask_limiter import Limiter
from waitress.server import create_server

from swimresults.platform.cloudflare_origin import CloudflareOrigin
from swimresults.runtime.server import waitress_server_options
from swimresults.shared.web_security import request_client_ip


def test_waitress_rejects_bodies_at_the_flask_upload_limit() -> None:
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 25 * 1024 * 1024

    options = waitress_server_options(app, host="127.0.0.1", port=5000, threads=8)

    assert options["max_request_body_size"] == 25 * 1024 * 1024
    assert options["max_request_header_size"] == 64 * 1024


def test_waitress_preserves_proxy_headers_only_from_loopback_caddy() -> None:
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 25 * 1024 * 1024
    app.config["TRUST_PROXY_HEADERS"] = "1"

    options = waitress_server_options(app, host="127.0.0.1", port=5000, threads=8)

    assert options["trusted_proxy"] == "127.0.0.1"
    assert options["trusted_proxy_count"] == 1
    assert options["trusted_proxy_headers"] == "x-forwarded-for x-forwarded-host x-forwarded-proto"
    assert options["clear_untrusted_proxy_headers"] is True


def test_waitress_rejects_proxy_trust_on_a_public_bind() -> None:
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 25 * 1024 * 1024
    app.config["TRUST_PROXY_HEADERS"] = "1"

    with pytest.raises(ValueError, match="loopback"):
        waitress_server_options(app, host="0.0.0.0", port=5000, threads=8)


def test_direct_cloudflare_origin_keeps_host_redirect_and_visitor_identity() -> None:
    app = Flask(__name__)
    app.config.update(MAX_CONTENT_LENGTH=25 * 1024 * 1024, TRUST_PROXY_HEADERS="1")
    canonical_host = "www.example.invalid"
    limiter = Limiter(request_client_ip, app=app, storage_uri="memory://")

    @app.get("/health")
    def health():
        return {
            "client_ip": request_client_ip(),
            "remote_addr": request.remote_addr,
            "url": url_for("health", _external=True),
        }

    @app.get("/limited")
    @limiter.limit("1/minute")
    def limited():
        return "", 204

    with pytest.raises(ValueError, match="loopback"):
        waitress_server_options(
            app, host="0.0.0.0", port=0, threads=2, cloudflare_host=canonical_host,
        )
    options = waitress_server_options(
        app, host="127.0.0.1", port=0, threads=2, cloudflare_host=canonical_host,
    )
    server = create_server(CloudflareOrigin(app, canonical_host), **options)
    worker = Thread(target=server.run, daemon=True)
    worker.start()
    connection = HTTPConnection("127.0.0.1", server.effective_port, timeout=3)
    try:
        def call(path="/health", *, method="GET", **headers):
            connection.request(method, path, headers=headers)
            response = connection.getresponse()
            return response, response.read()

        assert call()[0].status == 200
        assert call(method="HEAD")[0].status == 200
        assert call(method="POST")[0].status == 421
        assert call("/login")[0].status == 421
        edge_headers = {"CF-Connecting-IP": "2001:db8::123", "X-Forwarded-For": "198.51.100.5",
                        "X-Forwarded-Host": "wrong.example", "X-Forwarded-Proto": "http"}
        for ip in ("", "203.0.113.5, 203.0.113.6", "fe80::1%zone", "invalid"):
            assert call(Host=canonical_host, **{**edge_headers, "CF-Connecting-IP": ip})[0].status == 403
        assert call(Host="wrong.example", **edge_headers)[0].status == 421
        response, body = call(Host=canonical_host, **edge_headers)
        assert response.status == 200
        assert app.json.loads(body) == {
            "client_ip": "2001:db8::123",
            "remote_addr": "2001:db8::123",
            "url": "https://www.example.invalid/health",
        }
        assert call("/limited", Host=canonical_host, **edge_headers)[0].status == 204
        forwarded_chain = {**edge_headers, "X-Forwarded-For": "192.0.2.10, 198.51.100.6"}
        assert call("/limited", Host=canonical_host, **forwarded_chain)[0].status == 429
        second_visitor = {**forwarded_chain, "CF-Connecting-IP": "203.0.113.7"}
        assert call("/limited", Host=canonical_host, **second_visitor)[0].status == 204
        assert call("/limited", Host=canonical_host, **second_visitor)[0].status == 429
        response, _ = call("/a%2Fb?next=%2Fclub", Host="example.invalid", **edge_headers)
        assert response.status == 308
        assert response.getheader("Location") == "https://www.example.invalid/a%2Fb?next=%2Fclub"
        assert response.getheader("Strict-Transport-Security")
    finally:
        connection.close()
        server.close()
        worker.join(timeout=5)


def test_deploy_script_excludes_local_databases_and_import_uploads() -> None:
    script_path = Path(__file__).resolve().parents[1] / "scripts" / "rsync_deploy-host.sh"
    script = script_path.read_text(encoding="utf-8")
    installer_path = script_path.with_name("install_systemd_service.sh")
    installer = installer_path.read_text(encoding="utf-8")

    staging = script.split("rsync_args=(\n", 1)[1].split("\n)", 1)[0]
    promotion = script.split("rsync -a --delete", 2)[-1].split('"$stage_dir/"', 1)[0]
    assert "--exclude=/results/" in staging
    assert "--exclude=/results/" in promotion
    assert "--include=/resources/standards.sqlite" in staging
    assert "--exclude=.claude/" in script
    assert "sync --frozen --no-dev --reinstall-package swimresults" in script
    assert "git status --porcelain" not in script
    assert "Refusing to deploy uncommitted" not in script
    assert "version != 18" not in script
    assert 'migration_dir = Path(sys.argv[3])' in script
    assert 'migration_inventory' in script
    assert 'table == "meet_events" and before_count == 0' in script
    assert 'populated removals remain fatal' in script
    assert '${service_name}-imports.service' in script
    assert 'stop_worker_if_active' in script
    assert 'inventory_count < before_count' in script
    assert 'output.write(f"{table}\\t{inventory_count}\\n")' in script
    assert 'with open(sys.argv[4], encoding="utf-8")' in script
    assert 'table.endswith(("__team_rosters", "__team_roster_members"))' in script
    assert 'migration removed roster data from' in script
    assert 'official-fmc-2025-2026-long-roster-v4' in script
    assert 'before_count - count in {4, 8}' in script
    assert 'expected_removed = 4 * (1 + len(current_counts))' in script
    assert 'long_count == 276' in script
    assert 'all(current_count == 276 for current_count in current_counts)' in script
    assert 'Applying every pending database migration before promotion.' in script
    assert 'cmp "$backup_dir/counts-before.txt" "$backup_dir/counts-after.txt"' not in script
    assert "flock -n 9" in script
    assert "RSYNC_RETRIES" in script
    assert '--standards "$stage_dir/resources/standards.sqlite"' in script
    assert 'refresh_standards and table == "time_standards"' in script
    assert 'installed standards differ from the staged reference' in script
    assert '-H "Host: $public_host" -H \'CF-Connecting-IP: 127.0.0.1\'' in script
    result = subprocess.run(["bash", str(script_path), "--refresh-standards"], capture_output=True, text=True)
    assert result.returncode == 2
    assert "require --deploy" in result.stderr
    subprocess.run(["bash", "-n", str(script_path)], check=True)
    assert 'src/swimresults/runtime/factory.py' in installer
    assert 'app/factory.py' not in installer
    subprocess.run(["bash", "-n", str(installer_path)], check=True)


def test_all_source_python_packages_are_included_in_distribution() -> None:
    project_root = Path(__file__).resolve().parents[1]
    config = tomllib.loads((project_root / "pyproject.toml").read_text(encoding="utf-8"))
    discovery = config["tool"]["setuptools"]["packages"]["find"]
    assert discovery["where"] == ["src"]
    source_root = project_root / "src"
    source_packages = {
        ".".join(init_file.parent.relative_to(source_root).parts)
        for init_file in source_root.rglob("__init__.py")
    }
    assert "swimresults.runtime" in source_packages
    assert "swimresults.imports" in source_packages

    omitted = {
        package
        for package in source_packages
        if not any(fnmatchcase(package, pattern) for pattern in discovery["include"])
    }

    assert omitted == set()
