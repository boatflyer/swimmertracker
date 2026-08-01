from __future__ import annotations

import sqlite3
from typing import Any, Callable

from flask import Flask, abort, current_app, g, request

from app.tenants import Tenant, TenantRegistry, resolve_tenant_with_explicit_slug


_RESULTS_KEY = "_results_db_connection"
_HY3_KEY = "_hy3_db_connection"
_TENANT_KEY = "_tenant"


def _registry() -> TenantRegistry:
    registry = current_app.config.get("TENANT_REGISTRY")
    if registry is None:
        raise RuntimeError("TENANT_REGISTRY is not configured on the current Flask app.")
    return registry


def current_tenant() -> Tenant:
    tenant = g.get(_TENANT_KEY) if hasattr(g, "get") else getattr(g, _TENANT_KEY, None)
    if tenant is not None:
        return tenant
    host = request.host if request else None
    explicit_slug = None
    if request is not None:
        explicit_slug = request.environ.get("swimresults.club_slug")
    try:
        tenant = resolve_tenant_with_explicit_slug(_registry(), host=host, explicit_slug=explicit_slug)
    except LookupError:
        abort(404)
    setattr(g, _TENANT_KEY, tenant)
    return tenant


def get_results_db() -> sqlite3.Connection:
    connection = getattr(g, _RESULTS_KEY, None)
    if connection is not None:
        return connection
    tenant = current_tenant()
    connector: Callable[..., sqlite3.Connection] = current_app.config["CONNECT_RESULTS_DB"]
    connection = connector(
        tenant.results_db_path,
        club_slug=tenant.database_slug,
        bootstrap_from_legacy=tenant.slug == _registry().default.slug,
    )
    setattr(g, _RESULTS_KEY, connection)
    return connection


def get_hy3_db() -> sqlite3.Connection:
    connection = getattr(g, _HY3_KEY, None)
    if connection is not None:
        return connection
    tenant = current_tenant()
    if tenant.hy3_db_path == tenant.results_db_path:
        connection = get_results_db()
        setattr(g, _HY3_KEY, connection)
        return connection

    connector: Callable[..., sqlite3.Connection] = current_app.config["CONNECT_HY3_DB"]
    connection = connector(
        tenant.hy3_db_path,
        club_slug=tenant.database_slug,
        bootstrap_from_legacy=tenant.slug == _registry().default.slug,
    )
    setattr(g, _HY3_KEY, connection)
    return connection


def register_db_teardown(app: Flask) -> None:
    @app.before_request
    def _validate_explicit_club_slug() -> None:
        if request is None:
            return
        if request.environ.get("swimresults.club_slug"):
            current_tenant()

    @app.teardown_appcontext
    def _close_connections(_exception: BaseException | None = None) -> None:
        for key in (_RESULTS_KEY, _HY3_KEY):
            connection = g.pop(key, None) if hasattr(g, "pop") else getattr(g, key, None)
            if connection is None:
                continue
            try:
                connection.close()
            except sqlite3.Error:
                pass
