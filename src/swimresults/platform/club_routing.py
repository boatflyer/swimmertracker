from __future__ import annotations

from collections.abc import Callable
from typing import Any

from flask import Flask, request, session

from swimresults.platform.club_namespace import normalize_club_slug


class TenantRoutes:
    def __init__(
        self,
        app: Flask,
        *,
        global_paths: tuple[str, ...] = (),
        dual_paths: tuple[str, ...] = (),
    ) -> None:
        self._app = app
        self.config = app.config
        self._global_paths = global_paths
        self._dual_paths = frozenset(dual_paths)

    def _is_global(self, rule: str) -> bool:
        return any(
            rule == prefix or rule.startswith(f"{prefix}/")
            for prefix in self._global_paths
        )

    def route(
        self, rule: str, **options: Any
    ) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        def decorator(view_function: Callable[..., Any]) -> Callable[..., Any]:
            endpoint = str(options.get("endpoint") or view_function.__name__)
            registration_options = {
                key: value for key, value in options.items() if key != "endpoint"
            }
            if self._is_global(rule):
                self._app.add_url_rule(
                    rule, endpoint, view_function, **registration_options
                )
                return view_function

            tenant_rule = (
                f"/club/<club_slug>{rule}" if rule != "/" else "/club/<club_slug>/"
            )
            self._app.add_url_rule(
                tenant_rule, endpoint, view_function, **registration_options
            )
            if rule in self._dual_paths:
                self._app.add_url_rule(
                    rule, endpoint, view_function, **registration_options
                )
            return view_function

        return decorator

    def get(
        self, rule: str, **options: Any
    ) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        return self.route(rule, methods=["GET"], **options)

    def post(
        self, rule: str, **options: Any
    ) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        return self.route(rule, methods=["POST"], **options)

    def before_request(self, function: Callable[..., Any]) -> Callable[..., Any]:
        return self._app.before_request(function)

    def context_processor(self, function: Callable[..., Any]) -> Callable[..., Any]:
        return self._app.context_processor(function)

    def url_defaults(self, function: Callable[..., Any]) -> Callable[..., Any]:
        return self._app.url_defaults(function)


def register_tenant_routing(app: Flask) -> None:
    @app.url_value_preprocessor
    def _capture_club_slug(
        _endpoint: str | None, values: dict[str, Any] | None
    ) -> None:
        if not values:
            return
        raw_slug = values.pop("club_slug", None)
        if raw_slug is not None:
            request.environ["swimresults.club_slug"] = normalize_club_slug(
                str(raw_slug)
            )

    @app.url_defaults
    def _supply_club_slug(endpoint: str, values: dict[str, Any]) -> None:
        if "club_slug" in values:
            return
        rules = app.url_map._rules_by_endpoint.get(endpoint, ())
        if not any("club_slug" in rule.arguments for rule in rules):
            return
        slug = request.environ.get("swimresults.club_slug") or session.get(
            "tenant_slug"
        )
        if isinstance(slug, str) and slug:
            values["club_slug"] = slug
