"""Short async queries for the high-frequency API paths."""
import asyncio
import json
from urllib.parse import parse_qsl, urlencode, urlsplit

import asyncpg
from fastapi import Response

from .core import env, require

_pool = None
_lock = asyncio.Lock()


async def fetch(sql, *params):
    global _pool
    if _pool is None:
        async with _lock:
            if _pool is None:
                parts = urlsplit(env("DATABASE_URL").replace("postgresql+psycopg://", "postgresql://"))
                # asyncpg takes the timeout as a client option, not a server setting.
                options = dict(parse_qsl(parts.query))
                options.pop("connect_timeout", None)
                url = parts._replace(query=urlencode(options)).geturl()
                _pool = await asyncpg.create_pool(url, min_size=1, max_size=7,
                                                  timeout=8, command_timeout=12)
    return await _pool.fetchrow(sql, *params)


async def close():
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None


async def order_result(sql, *params):
    """SQL routines return only the customer's public fields."""
    try:
        row = await fetch(sql, *params)
    except asyncpg.RaiseError as error:
        # Only expose application messages from our own explicit checks.
        if error.detail in ("403", "404", "409"):
            require(False, int(error.detail), error.message)
        raise
    # Guarded statements return no row for inactive users and NULL for a role mismatch.
    require(row is not None, 401, "Inactive account")
    require(row[0] is not None, 403, "Forbidden")
    return Response(row[0], media_type="application/json")


def encode(obj):
    return json.dumps(obj, separators=(",", ":")) if obj is not None else None
