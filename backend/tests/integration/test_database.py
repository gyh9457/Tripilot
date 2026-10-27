from sqlalchemy import text


async def test_engine_connects_to_test_db(db_engine):
    async with db_engine.connect() as conn:
        result = await conn.execute(text("SELECT current_database()"))
        db_name = result.scalar()
    assert db_name == "tripilot_test"
