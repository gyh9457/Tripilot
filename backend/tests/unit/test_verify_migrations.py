from unittest.mock import AsyncMock

import pytest


@pytest.mark.parametrize("actual", [("expected",), ("old",)])
async def test_migration_heads_must_match_current_release(monkeypatch, actual):
    from src.infrastructure.cli import verify_migrations

    engine = AsyncMock()
    connection = AsyncMock()
    connection.run_sync.return_value = actual
    engine.connect = lambda: connection
    connection.__aenter__.return_value = connection
    monkeypatch.setattr(verify_migrations, "get_expected_heads", lambda: {"expected"})
    monkeypatch.setattr(verify_migrations, "create_async_engine", lambda *a, **kw: engine)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://synthetic")
    if actual == ("old",):
        with pytest.raises(ValueError, match="Migration version mismatch"):
            await verify_migrations.verify()
    else:
        assert await verify_migrations.verify() == {"expected"}
    assert engine.dispose.await_count == 1
