import asyncio
from functools import lru_cache
from typing import Any

from django.conf import settings
from surrealdb import Surreal


@lru_cache(maxsize=1)
def surreal_client() -> Surreal:
    return Surreal(settings.SURREAL_URL)


async def _ensure_signin() -> None:
    client = surreal_client()
    await client.connect()
    await client.signin({"user": settings.SURREAL_USER, "pass": settings.SURREAL_PASS})
    await client.use(settings.SURREAL_NAMESPACE, settings.SURREAL_DATABASE)


def create_relationship(source: str, relation: str, target: str, metadata: dict[str, Any] | None = None) -> bool:
    metadata = metadata or {}

    async def _run() -> bool:
        await _ensure_signin()
        client = surreal_client()
        query = (
            f"RELATE {source}->{relation}->{target} "
            f"CONTENT {metadata};"
        )
        await client.query(query)
        return True

    try:
        return asyncio.run(_run())
    except Exception:
        return False
