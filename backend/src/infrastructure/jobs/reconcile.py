"""Maintenance-only cleanup after the exact owner process is confirmed stopped."""
import argparse
import asyncio

from src.infrastructure.persistence.database import dispose_database
from src.infrastructure.persistence.planning_operations import get_planning_operations


async def reconcile(owner, confirmed_stopped, all_owners=False):
    try:
        count = await get_planning_operations().reconcile(owner, confirmed_stopped=confirmed_stopped, all_owners=all_owners)
        print(f"Interrupted {count} operations for confirmed stopped owner {owner}")
    finally:
        await dispose_database()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    scope = parser.add_mutually_exclusive_group(required=True)
    scope.add_argument("--owner")
    scope.add_argument("--all", action="store_true", dest="all_owners")
    parser.add_argument("--confirmed-stopped", action="store_true", required=True)
    args = parser.parse_args()
    asyncio.run(reconcile(args.owner, args.confirmed_stopped, args.all_owners))


if __name__ == "__main__":
    main()
