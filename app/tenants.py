from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable


@dataclass(frozen=True)
class Tenant:
    slug: str
    display_name: str
    results_db_path: Path
    hy3_db_path: Path
    standards_db_path: Path
    team_codes: frozenset[str] = frozenset({"FMC", "ILFMC"})
    namespace_slug: str = ""
    coach_email_domains: frozenset[str] = frozenset()

    @property
    def database_slug(self) -> str:
        return self.namespace_slug or self.slug


class TenantRegistry:
    def __init__(self, default: Tenant, *, others: Iterable[Tenant] = ()) -> None:
        self._default = default
        self._by_slug: dict[str, Tenant] = {default.slug: default}
        for tenant in others:
            self._by_slug[tenant.slug] = tenant

    @property
    def default(self) -> Tenant:
        return self._default

    def lookup(self, slug: str | None) -> Tenant | None:
        if not slug:
            return None
        return self._by_slug.get(slug)

    def get(self, slug: str | None) -> Tenant:
        return self.lookup(slug) or self._default

    def all(self) -> list[Tenant]:
        return list(self._by_slug.values())


def slug_from_host(host: str | None) -> str | None:
    if not host:
        return None
    head = host.split(":", 1)[0].strip().lower()
    if not head:
        return None
    label = head.split(".", 1)[0]
    return label or None


def resolve_tenant(registry: TenantRegistry, *, host: str | None) -> Tenant:
    return registry.get(slug_from_host(host))


def resolve_tenant_with_explicit_slug(
    registry: TenantRegistry,
    *,
    host: str | None,
    explicit_slug: str | None,
) -> Tenant:
    explicit = registry.lookup(explicit_slug)
    if explicit_slug and explicit is None:
        raise LookupError(f"Unknown tenant slug: {explicit_slug}")
    if explicit is not None:
        return explicit
    return resolve_tenant(registry, host=host)
