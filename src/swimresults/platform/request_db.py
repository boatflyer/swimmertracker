from __future__ import annotations

import sqlite3
from typing import Callable

from flask import Flask, abort, current_app, g, request

from swimresults.api.registry import uses_read_only_namespace
from swimresults.platform.club_namespace import NamespaceAccessMode
from swimresults.platform.tenants import (
    Tenant,
    TenantRegistry,
    resolve_tenant_with_explicit_slug,
)


_RESULTS_KEY = "_results_db_connection"
_TENANT_KEY = "_tenant"


def _registry() -> TenantRegistry:
    registry = current_app.config.get("TENANT_REGISTRY")
    if registry is None:
        raise RuntimeError(
            "TENANT_REGISTRY is not configured on the current Flask app."
        )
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
        tenant = resolve_tenant_with_explicit_slug(
            _registry(), host=host, explicit_slug=explicit_slug
        )
    except LookupError:
        abort(404)
    setattr(g, _TENANT_KEY, tenant)
    return tenant


def get_results_db() -> sqlite3.Connection:
    connection = getattr(g, _RESULTS_KEY, None)
    if connection is not None:
        return connection
    tenant = current_tenant()
    connector: Callable[..., sqlite3.Connection] = current_app.config[
        "CONNECT_RESULTS_DB"
    ]
    connection = connector(
        tenant.results_db_path,
        club_slug=tenant.database_slug,
        access_mode=(
            NamespaceAccessMode.READ_ONLY
            if uses_read_only_namespace(request.endpoint, request.method, request.view_args or {})
            else NamespaceAccessMode.READ_WRITE
        ),
    )
    setattr(g, _RESULTS_KEY, connection)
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
        for key in (_RESULTS_KEY,):
            connection = (
                g.pop(key, None) if hasattr(g, "pop") else getattr(g, key, None)
            )
            if connection is None:
                continue
            try:
                connection.close()
            except sqlite3.Error:
                pass
