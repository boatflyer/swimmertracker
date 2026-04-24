from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .club_namespace import normalize_club_slug


class ClubPathPrefixMiddleware:
    """Support /club/<slug>/... URLs while keeping existing route handlers unchanged."""

    def __init__(self, app: Callable[..., Any]) -> None:
        self._app = app

    def __call__(self, environ: dict[str, Any], start_response: Callable[..., Any]) -> Any:
        path_info = str(environ.get("PATH_INFO") or "")
        if not path_info.startswith("/club/"):
            return self._app(environ, start_response)

        remainder = path_info[len("/club/") :]
        if not remainder:
            return self._app(environ, start_response)

        parts = remainder.split("/", 1)
        raw_slug = parts[0].strip()
        if not raw_slug:
            return self._app(environ, start_response)

        club_slug = normalize_club_slug(raw_slug)
        suffix = "/" + parts[1] if len(parts) == 2 and parts[1] else "/"

        script_name = str(environ.get("SCRIPT_NAME") or "")
        environ["SCRIPT_NAME"] = f"{script_name}/club/{club_slug}"
        environ["PATH_INFO"] = suffix
        environ["swimresults.club_slug"] = club_slug
        return self._app(environ, start_response)
