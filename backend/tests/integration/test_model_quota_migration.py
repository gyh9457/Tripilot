import asyncio
import os
import sys
from datetime import datetime
from uuid import uuid4

import asyncpg
import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy.engine import make_url


@pytest.mark.parametrize('legacy', [False, True])
async def test_quota_upgrade_empty_and_legacy(legacy):
    """Use disposable databases so migration history is verified, not create_all."""
    url = make_url(os.environ['DATABASE_URL'])
    database = f'quota_migration_{uuid4().hex}'
    connection = await asyncpg.connect(
        host=url.host, port=url.port, user=url.username, password=url.password,
        database='postgres',
    )
    await connection.execute(f'CREATE DATABASE {database}')
    try:
        migration_url = url.set(database=database).render_as_string(hide_password=False)
        environment = {**os.environ, 'DATABASE_URL': migration_url}

        async def upgrade(revision):
            process = await asyncio.create_subprocess_exec(
                sys.executable, '-m', 'alembic', 'upgrade', revision,
                env=environment, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            _, error = await process.communicate()
            assert process.returncode == 0, error.decode()

        if legacy:
            await upgrade('a7b8c9d0e1f2')
            previous = await asyncpg.connect(
                host=url.host, port=url.port, user=url.username,
                password=url.password, database=database,
            )
            try:
                await previous.execute(
                    'INSERT INTO users (id,email,hashed_password,created_at,token_version) VALUES ($1,$2,$3,$4,7)',
                    uuid4(), 'legacy@example.com', 'preserved-hash',
                    datetime(2026, 1, 1),  # noqa: DTZ001 — legacy column is timestamp without timezone
                )
            finally:
                await previous.close()
        await upgrade('head')
        current = await asyncpg.connect(
            host=url.host, port=url.port, user=url.username,
            password=url.password, database=database,
        )
        try:
            assert await current.fetchval('SELECT count(*) FROM model_daily_quotas') == 0
            expected_heads = set(ScriptDirectory.from_config(Config('alembic.ini')).get_heads())
            applied_heads = {row['version_num'] for row in await current.fetch(
                'SELECT version_num FROM alembic_version'
            )}
            assert applied_heads == expected_heads
            activity_columns = await current.fetch(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema='public' AND table_name='planning_runs' "
                "AND column_name IN ('activity_version', 'activity_history_state', "
                "'activity_seq', 'activity_complete')"
            )
            assert {row['column_name'] for row in activity_columns} == {
                'activity_version', 'activity_history_state', 'activity_seq', 'activity_complete',
            }
            assert await current.fetchval('SELECT count(*) FROM planning_activity_events') == 0
            event_columns = await current.fetch(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema='public' AND table_name='planning_activity_events'"
            )
            assert {row['column_name'] for row in event_columns} == {
                'run_id', 'seq', 'activity_id', 'state', 'payload',
            }
            cancellation_columns = await current.fetch(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema='public' AND table_name='planning_operations' "
                "AND column_name IN ('cancel_requested_at', 'previous_trip')"
            )
            assert {row['column_name'] for row in cancellation_columns} == {
                'cancel_requested_at', 'previous_trip',
            }
            if legacy:
                row = await current.fetchrow('SELECT hashed_password,token_version,is_active FROM users')
                assert tuple(row.values()) == ('preserved-hash', 7, True)
            await current.execute("INSERT INTO model_daily_quotas (day,scope,used) VALUES ('2026-10-13','global',1)")
            assert await current.fetchval('SELECT used FROM model_daily_quotas') == 1
        finally:
            await current.close()
    finally:
        await connection.execute(f'DROP DATABASE {database} WITH (FORCE)')
        await connection.close()
