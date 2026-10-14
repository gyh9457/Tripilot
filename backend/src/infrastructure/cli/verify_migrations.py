"""Verify the live database matches this image's Alembic heads without migrating."""
import asyncio
import os
import sys

from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool


def get_expected_heads() -> set[str]:
    return set(ScriptDirectory.from_config(Config("alembic.ini")).get_heads())


async def verify() -> set[str]:
    expected = get_expected_heads()
    engine = create_async_engine(os.environ["DATABASE_URL"], poolclass=NullPool)
    try:
        async with asyncio.timeout(10):
            async with engine.connect() as connection:
                actual = set(await connection.run_sync(
                    lambda conn: MigrationContext.configure(conn).get_current_heads()
                ))
    finally:
        await engine.dispose()
    if actual != expected:
        raise ValueError("Migration version mismatch")
    return actual


def main() -> None:
    try:
        heads = asyncio.run(verify())
    except Exception:  # noqa: BLE001 - suppress credential-bearing driver errors
        print("Migration heads verification failed", file=sys.stderr)
        raise SystemExit(1) from None
    print(f"Migration heads verified: {', '.join(sorted(heads))}")


if __name__ == "__main__":
    main()
