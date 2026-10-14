import pytest


def test_migration_cli_hides_driver_url_failure(monkeypatch, capsys):
    from src.infrastructure.cli import migrate

    synthetic_url = "postgresql+asyncpg://user:synthetic%40password@private-db/tripilot"

    def fail(*args, **kwargs):
        raise ValueError(f"invalid interpolation syntax in {synthetic_url}")

    monkeypatch.setattr(migrate.command, "upgrade", fail)
    with pytest.raises(SystemExit) as caught:
        migrate.main()
    output = capsys.readouterr()
    assert caught.value.code == 1
    assert output.out == ""
    assert output.err == "Database migration failed\n"
    assert synthetic_url not in output.err


def test_migration_cli_upgrades_packaged_head(monkeypatch, capsys):
    from src.infrastructure.cli import migrate

    called = []
    monkeypatch.setattr(migrate.command, "upgrade", lambda config, revision: called.append(revision))
    migrate.main()
    assert called == ["head"]
    assert capsys.readouterr().out == "Database migration completed\n"


def test_migrations_support_percent_encoded_database_password(monkeypatch):
    import io

    from alembic import command
    from alembic.config import Config

    monkeypatch.setattr("logging.config.fileConfig", lambda *args, **kwargs: None)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://user:synthetic%40password@db/tripilot")
    output = io.StringIO()
    # The initial revision is offline-compatible; later revisions inspect live data.
    command.upgrade(Config("alembic.ini", output_buffer=output), "049eaf2de0a6", sql=True)
    assert "CREATE TABLE" in output.getvalue()
    assert "synthetic" not in output.getvalue()
