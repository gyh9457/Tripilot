"""Seed real accounts and inspect persisted browser results in this run's database."""

import argparse
import asyncio
import json
from datetime import UTC, date, datetime
from uuid import UUID

from tests.browser_support.bootstrap import prepare_environment

ACCOUNTS = ("cancel@tripilot.example", "success@tripilot.example", "failure@tripilot.example",
            "quota@tripilot.example", "session@tripilot.example", "exclusion@tripilot.example",
            "cookie-old@tripilot.example", "cookie-new@tripilot.example",
            "mobile-chromium@tripilot.example", "mobile-webkit@tripilot.example")
PASSWORD = "E2e-password-2099!"


async def seed() -> dict:
    from src.application.use_cases.auth_use_cases import AuthUseCases
    from src.infrastructure.auth.jwt import JWTTokenService
    from src.infrastructure.auth.password import BcryptPasswordHasher
    from src.infrastructure.email.console_email import ConsoleEmailSender
    from src.infrastructure.persistence.database import get_session_factory
    from src.infrastructure.persistence.user_repository import SQLModelUserRepository

    async with get_session_factory()() as session:
        auth = AuthUseCases(
            SQLModelUserRepository(session),
            BcryptPasswordHasher(),
            JWTTokenService(),
            ConsoleEmailSender(),
        )
        for email in ACCOUNTS:
            await auth.register(email, PASSWORD, email.split("@")[0])
    return {"accounts": list(ACCOUNTS)}


async def check(email: str, conversation_id: UUID, status: str) -> dict:
    from sqlmodel import col, select

    from src.domain.entities.conversation import MessageType
    from src.infrastructure.persistence.database import get_session_factory
    from src.infrastructure.persistence.models import (
        ConversationModel,
        DayModel,
        MessageModel,
        TripItemModel,
        TripModel,
        UserModel,
    )

    async with get_session_factory()() as session:
        user = (
            await session.execute(select(UserModel).where(UserModel.email == email))
        ).scalar_one()
        conversation = (
            await session.execute(
                select(ConversationModel).where(
                    ConversationModel.id == conversation_id,
                    ConversationModel.user_id == user.id,
                    col(ConversationModel.deleted_at).is_(None),
                )
            )
        ).scalar_one()
        messages = (
            (
                await session.execute(
                    select(MessageModel).where(
                        MessageModel.conversation_id == conversation.id,
                    )
                )
            )
            .scalars()
            .all()
        )
        if len([m for m in messages if m.role == "user"]) < 3:
            raise AssertionError("Expected initial request, date clarification, and confirmation")
        trips = (
            (
                await session.execute(
                    select(TripModel).where(
                        TripModel.conversation_id == conversation.id,
                        col(TripModel.deleted_at).is_(None),
                    )
                )
            )
            .scalars()
            .all()
        )
        if len(trips) != 1 or trips[0].user_id != user.id:
            raise AssertionError("Expected one owned, persisted trip")
        trip = trips[0]
        days = (
            (
                await session.execute(
                    select(DayModel)
                    .where(
                        DayModel.trip_id == trip.id,
                    )
                    .order_by(col(DayModel.day_number))
                )
            )
            .scalars()
            .all()
        )
        failed = [m for m in messages if m.type == MessageType.GENERATION_FAILED.value]
        item_count = 0
        if status == "generated":
            if trip.status != "GENERATED" or failed:
                raise AssertionError("Expected generated trip without failure messages")
            if (trip.start_date, trip.end_date) != (date(2099, 5, 1), date(2099, 5, 2)):
                raise AssertionError("Unexpected persisted trip dates")
            if [(d.day_number, d.date) for d in days] != [
                (1, date(2099, 5, 1)),
                (2, date(2099, 5, 2)),
            ]:
                raise AssertionError("Expected two dated persisted days")
            for day in days:
                items = (
                    (
                        await session.execute(
                            select(TripItemModel).where(
                                TripItemModel.day_id == day.id,
                            )
                        )
                    )
                    .scalars()
                    .all()
                )
                if not items:
                    raise AssertionError("Expected persisted items on every day")
                item_count += len(items)
        elif trip.status != "PLANNING" or not failed or days:
            raise AssertionError("Expected persisted failure message and no generated days")
        return {
            "status": status,
            "conversation_id": str(conversation.id),
            "trip_id": str(trip.id),
            "messages": len(messages),
            "days": len(days),
            "items": item_count,
            "failure_messages": len(failed),
        }


async def snapshot(email: str, exhaust: bool = False) -> dict:
    """Read real rows; exhaust only this run's actor while the fake Worker gate is held."""
    from sqlmodel import select

    from src.infrastructure.persistence.database import get_session_factory
    from src.infrastructure.persistence.models import ModelQuotaModel, UserModel

    day = datetime.now(UTC).date()
    async with get_session_factory()() as session:
        user = (await session.execute(
            select(UserModel).where(UserModel.email == email)
        )).scalar_one_or_none()
        if user is None:
            return {"account_exists": False}
        rows = {}
        # Same lock order as production admission; no provider request holds these locks.
        for scope in ("global", str(user.id)):
            rows[scope] = (await session.execute(select(ModelQuotaModel).where(
                ModelQuotaModel.day == day, ModelQuotaModel.scope == scope
            ).with_for_update())).scalar_one_or_none()
        own = rows[str(user.id)]
        if exhaust:
            if email != "quota@tripilot.example" or own is None or rows["global"] is None:
                raise AssertionError("Only the gated quota actor may be exhausted")
            rows["global"].used += 1000 - own.used
            own.used = 1000
            await session.commit()
        return {"account_exists": True, "used": own.used if own else 0,
                "global_used": rows["global"].used if rows["global"] else 0}


def main() -> None:
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("seed")
    snapshotter = commands.add_parser("snapshot")
    snapshotter.add_argument("--email", required=True)
    snapshotter.add_argument("--exhaust", action="store_true")
    checker = commands.add_parser("check")
    checker.add_argument("--email", choices=ACCOUNTS, required=True)
    checker.add_argument("--conversation-id", type=UUID, required=True)
    checker.add_argument("--status", choices=("generated", "failed"), required=True)
    args = parser.parse_args()
    prepare_environment()
    if args.command == "seed":
        operation = seed()
    elif args.command == "snapshot":
        operation = snapshot(args.email, args.exhaust)
    else:
        operation = check(args.email, args.conversation_id, args.status)
    result = asyncio.run(operation)
    print(json.dumps(result))


if __name__ == "__main__":
    main()
