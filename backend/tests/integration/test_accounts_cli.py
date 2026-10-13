from argparse import Namespace
from io import StringIO

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.infrastructure.persistence.user_repository import SQLModelUserRepository


@pytest.mark.parametrize("password_stdin", [False, True])
async def test_cli_secure_create_disable_enable_list(db_engine, monkeypatch, capsys, password_stdin):
    from src.infrastructure.cli import accounts
    factory = async_sessionmaker(db_engine, class_=AsyncSession)
    def password_input(prompt):
        assert not password_stdin, 'explicit stdin must not prompt'
        return 'private-password123'
    monkeypatch.setattr(accounts, 'getpass', password_input)
    monkeypatch.setattr(accounts.sys, 'stdin', StringIO('private-password123\n'))
    async with factory() as session:
        repo = SQLModelUserRepository(session)
        await accounts.execute(Namespace(command='create', email='cli@example.com', display_name='CLI', password_stdin=password_stdin), repo)
        user = await repo.get_by_email('cli@example.com')
        assert user is not None
        assert accounts.BcryptPasswordHasher().verify('private-password123', user.hashed_password)
        await accounts.execute(Namespace(command='disable', email=user.email), repo)
        disabled = await repo.get_by_id(user.id)
        assert disabled is not None
        assert not disabled.is_active
        await accounts.execute(Namespace(command='enable', email=user.email), repo)
        enabled = await repo.get_by_id(user.id)
        assert enabled is not None
        assert enabled.token_version == 1
        await accounts.execute(Namespace(command='list'), repo)
    output = capsys.readouterr().out
    assert 'cli@example.com' in output
    assert 'private-password123' not in output
    assert user.hashed_password not in output


async def test_cli_rejects_interactive_password_when_echo_cannot_be_disabled(db_engine, monkeypatch, capsys):
    import warnings
    from getpass import GetPassWarning

    import pytest

    from src.infrastructure.cli import accounts

    def unsafe_getpass(prompt):
        warnings.warn('Cannot control echo on the terminal.', GetPassWarning)
        return 'would-be-echoed-password'

    monkeypatch.setattr(accounts, 'getpass', unsafe_getpass)
    factory = async_sessionmaker(db_engine, class_=AsyncSession)
    async with factory() as session:
        repo = SQLModelUserRepository(session)
        with pytest.raises(ValueError, match='Secure interactive password input unavailable'):
            await accounts.execute(Namespace(command='create', email='unsafe@example.com', display_name=None, password_stdin=False), repo)
        assert await repo.get_by_email('unsafe@example.com') is None
    captured = capsys.readouterr()
    assert 'would-be-echoed-password' not in captured.out + captured.err
