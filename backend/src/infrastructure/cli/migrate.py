"""Run packaged migrations with a secret-safe operator output boundary."""
import io
import logging
import os
import sys
from contextlib import redirect_stderr, redirect_stdout

from alembic import command
from alembic.config import Config


def main() -> None:
    previous_logging_level = logging.root.manager.disable
    try:
        if not os.environ.get("DATABASE_URL"):
            raise ValueError("DATABASE_URL is required")
        # Driver/configparser exceptions and migration logging may contain connection strings.
        logging.disable(logging.CRITICAL)
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            command.upgrade(Config("alembic.ini"), "head")
    except Exception:  # noqa: BLE001 - do not emit credential-bearing driver exceptions
        print("Database migration failed", file=sys.stderr)
        raise SystemExit(1) from None
    finally:
        logging.disable(previous_logging_level)
    print("Database migration completed")


if __name__ == "__main__":
    main()
