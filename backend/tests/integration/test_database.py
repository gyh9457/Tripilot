from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.infrastructure.persistence.database import get_engine


async def test_engine_connects_to_test_db(db_engine):
    async with db_engine.connect() as conn:
        result = await conn.execute(text("SELECT current_database()"))
        db_name = result.scalar()
    assert db_name == "tripilot_test"


async def test_tables_created(db_engine):
    async with db_engine.connect() as conn:
        result = await conn.execute(
            text(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema='public' ORDER BY table_name"
            )
        )
        tables = {row[0] for row in result}
    assert {"users", "trips", "days", "trip_items"} <= tables
