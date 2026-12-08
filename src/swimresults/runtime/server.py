from __future__ import annotations

import argparse
from contextlib import nullcontext
import logging
import os
import socket
import signal
import threading
import time
from pathlib import Path
from typing import Any
from urllib.error import URLError
from urllib.request import urlopen

from flask import Flask

from swimresults.platform.cloudflare_origin import CloudflareOrigin, LOOPBACK_ADDRESSES
from swimresults.shared.web_security import trust_proxy_headers_enabled
from swimresults.imports.runtime import import_processing
from swimresults.athletes.profiles.ages.runtime import birthday_processing
from swimresults.runtime.factory import (
    DEFAULT_DB_PATH,
    DEFAULT_STANDARDS_DB_PATH,
    create_app,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Serve the Swimresults website.")
    parser.add_argument("--db", default=str(DEFAULT_DB_PATH))
    parser.add_argument("--standards-db", default=str(DEFAULT_STANDARDS_DB_PATH))
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=80)
    parser.add_argument("--debug", action="store_true")
    parser.add_argument(
        "--threads",
        type=int,
        default=int(os.getenv("SWIMRESULTS_THREADS", "8")),
        help="Waitress worker thread count (production mode only).",
    )
    return parser


def _send_sd_notify(message: str) -> None:
    address = os.environ.get("NOTIFY_SOCKET")
    if not address:
        return
    if address.startswith("@"):
        address = "\0" + address[1:]
    try:
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        try:
            sock.connect(address)
            sock.sendall(message.encode("utf-8"))
        finally:
            sock.close()
    except OSError:
        pass


def _start_watchdog_heartbeat(host: str, port: int, logger: logging.Logger) -> None:
    raw = os.environ.get("WATCHDOG_USEC")
    if not raw:
        return
    try:
        interval = max(int(raw) // 2_000_000, 1)
    except ValueError:
        return

    probe_host = "127.0.0.1" if host in {"0.0.0.0", ""} else host
    health_url = f"http://{probe_host}:{port}/health"

    def pulse() -> None:
        time.sleep(1)
        consecutive_failures = 0
        while True:
            try:
                with urlopen(health_url, timeout=interval) as response:
                    if 200 <= response.status < 500:
                        _send_sd_notify("WATCHDOG=1")
                        consecutive_failures = 0
                    else:
                        consecutive_failures += 1
                        logger.warning(
                            "watchdog health check returned %s", response.status
                        )
            except (URLError, OSError) as exc:
                consecutive_failures += 1
                if consecutive_failures >= 2:
                    logger.warning("watchdog health check failed: %s", exc)
            time.sleep(interval)

    threading.Thread(target=pulse, name="systemd-watchdog", daemon=True).start()


def _managed_restart_requester() -> Any:
    lock = threading.Lock()
    pending = False

    def request_restart() -> bool:
        nonlocal pending
        with lock:
            if pending:
                return False
            pending = True
        timer = threading.Timer(1.0, os.kill, args=(os.getpid(), signal.SIGTERM))
        timer.daemon = True
        timer.start()
        return True

    return request_restart


def waitress_server_options(
    app: Flask, *, host: str, port: int, threads: int, cloudflare_host: str = "",
) -> dict[str, Any]:
    options: dict[str, Any] = {
        "host": host,
        "port": port,
        "threads": threads,
        "ident": "swimresults",
        "max_request_body_size": int(app.config["MAX_CONTENT_LENGTH"]),
        "max_request_header_size": 64 * 1024,
    }
    if cloudflare_host:
        if host not in LOOPBACK_ADDRESSES:
            raise ValueError("Direct Cloudflare Tunnel mode requires a loopback Waitress bind.")
        options["clear_untrusted_proxy_headers"] = True
    elif trust_proxy_headers_enabled(app.config):
        if host not in LOOPBACK_ADDRESSES:
            raise ValueError(
                "Trusted proxy headers require a loopback Waitress bind address."
            )
        options.update(
            trusted_proxy=host,
            trusted_proxy_count=1,
            trusted_proxy_headers="x-forwarded-for x-forwarded-host x-forwarded-proto",
            clear_untrusted_proxy_headers=True,
        )
    return options


def main() -> int:
    args = build_parser().parse_args()
    app = create_app(Path(args.db), Path(args.standards_db))
    cloudflare_host = os.getenv("SWIMRESULTS_CLOUDFLARE_HOST", "").strip()
    if args.debug:
        if cloudflare_host:
            raise ValueError("Direct Cloudflare Tunnel mode requires Waitress.")
        processing = (
            import_processing(args.db)
            if os.environ.get("WERKZEUG_RUN_MAIN") == "true"
            else nullcontext()
        )
        birthdays = birthday_processing(args.db, app=app) if os.environ.get("WERKZEUG_RUN_MAIN") == "true" else nullcontext()
        with birthdays, processing:
            app.run(host=args.host, port=args.port, debug=True)
        return 0

    if os.getenv("SWIMRESULTS_APP_RESTART_ENABLED") == "1":
        app.config["APP_RESTART_REQUESTER"] = _managed_restart_requester()

    from waitress.server import create_server

    try:
        options = waitress_server_options(
            app, host=args.host, port=args.port, threads=args.threads,
            cloudflare_host=cloudflare_host,
        )
        server = create_server(
            CloudflareOrigin(app, cloudflare_host) if cloudflare_host else app,
            **options,
        )
    except OSError as exc:
        app.logger.error(
            "waitress failed to bind %s:%s — %s", args.host, args.port, exc
        )
        return 1

    app.logger.info(
        "serving via waitress host=%s port=%s threads=%s",
        args.host,
        args.port,
        args.threads,
    )
    try:
        with birthday_processing(args.db, app=app), import_processing(args.db):
            _send_sd_notify("READY=1")
            _start_watchdog_heartbeat(args.host, args.port, app.logger)
            server.run()
    except KeyboardInterrupt:
        app.logger.info("waitress received KeyboardInterrupt, stopping")
    except Exception:
        app.logger.exception("waitress crashed while serving")
        return 1
    finally:
        server.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
