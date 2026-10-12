#!/usr/bin/env bash
set -euo pipefail

if [[ -z "${MIGRATION_DATABASE_URL:-}" ]]; then
  echo "MIGRATION_DATABASE_URL must point to a dedicated migration-check database" >&2
  exit 2
fi

cd "$(dirname "$0")/../backend"
export DATABASE_URL="$MIGRATION_DATABASE_URL"

uv run --locked --extra dev alembic upgrade head
uv run --locked --extra dev python - <<'PY'
import asyncio
import os

from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool


async def verify():
    expected = set(ScriptDirectory.from_config(Config("alembic.ini")).get_heads())
    engine = create_async_engine(os.environ["DATABASE_URL"], poolclass=NullPool)
    try:
        async with engine.connect() as connection:
            actual = set(await connection.run_sync(
                lambda conn: MigrationContext.configure(conn).get_current_heads()
            ))
    finally:
        await engine.dispose()
    if actual != expected:
        raise SystemExit(f"Migration version mismatch: actual={sorted(actual)}, expected={sorted(expected)}")
    print(f"Migration heads verified: {', '.join(sorted(actual))}")


asyncio.run(verify())
PY
