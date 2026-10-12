import re
from uuid import UUID, uuid5


_PUBLIC_ID_NAMESPACE = UUID("8f5cb9cf-4024-46a1-8db8-d95f05c5a593")


def is_public_id(value: object) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[a-f0-9]{32}", value) is not None


def stable_public_id(domain: str, key: str) -> str:
    return uuid5(_PUBLIC_ID_NAMESPACE, f"{domain}:{key}").hex
