"""Trusted operator account management: python -m src.infrastructure.cli.accounts."""
import argparse
import asyncio
import sys
import warnings
from getpass import GetPassWarning, getpass

from pydantic import BaseModel, EmailStr, Field

from src.application.use_cases.auth_use_cases import AuthUseCases
from src.domain.exceptions import DomainError
from src.domain.interfaces.user_repository import UserRepository
from src.infrastructure.auth.jwt import JWTTokenService
from src.infrastructure.auth.password import BcryptPasswordHasher
from src.infrastructure.email.console_email import ConsoleEmailSender
from src.infrastructure.persistence.database import get_session_factory
from src.infrastructure.persistence.user_repository import SQLModelUserRepository


class AccountInput(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8)
    display_name: str | None = None


async def execute(args: argparse.Namespace, users: UserRepository) -> None:
    if args.command == "list":
        for user in await users.list_users():
            print(f"{user.id}\t{user.email}\t{'active' if user.is_active else 'disabled'}")
        return
    if args.command == "create":
        if args.password_stdin:
            password = sys.stdin.readline().rstrip("\r\n")
        else:
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter("error", GetPassWarning)
                    password = getpass("Password: ")
            except GetPassWarning:
                raise ValueError("Secure interactive password input unavailable; use secure stdin") from None
        body = AccountInput(email=args.email, password=password, display_name=args.display_name)
        auth = AuthUseCases(users, BcryptPasswordHasher(), JWTTokenService(), ConsoleEmailSender())
        user = await auth.register(str(body.email), body.password, body.display_name)
    else:
        user = await users.get_by_email(args.email)
        if user is None:
            raise ValueError("account not found")
        user = await users.set_active(user.id, args.command == "enable")
    if user is None:
        raise ValueError("account not found")
    print(f"{args.command}: {user.email}")


async def run(args: argparse.Namespace) -> None:
    async with get_session_factory()() as session:
        await execute(args, SQLModelUserRepository(session))


def main() -> None:
    parser = argparse.ArgumentParser(description="Manage Tripilot accounts in a trusted server environment")
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create")
    create.add_argument("email")
    create.add_argument("--display-name")
    create.add_argument("--password-stdin", action="store_true", help="Read password from secure stdin")
    for command in ("disable", "enable"):
        commands.add_parser(command).add_argument("email")
    commands.add_parser("list")
    try:
        asyncio.run(run(parser.parse_args()))
    except DomainError as exc:
        parser.exit(1, f"{exc.code}\n")
    except ValueError:
        parser.exit(1, "Invalid account input or account not found\n")


if __name__ == "__main__":
    main()
