#!/usr/bin/env python3
"""删除历史（测试）行程数据。

配对 Tripilot 早期「全部为测试数据」的阶段使用。脚本按外键依赖顺序清理，
默认 **dry-run（只统计、不删除）**，必须显式传 --apply 才真正执行。

删除范围：仅行程与对话业务数据（trip_items / days / messages / trips /
conversations），**不删除 users 账号表**。

删除顺序（子表先于父表，避免外键冲突）：
    trip_items -> days -> messages -> trips -> conversations

用法：
    # 1) 先 dry-run 看会删多少
    backend/.venv/bin/python backend/scripts/delete_historical_trips.py

    # 2) 确认后真正执行
    backend/.venv/bin/python backend/scripts/delete_historical_trips.py --apply

说明：
    - 连接串取自环境变量 DATABASE_URL，否则回退解析 backend/.env，
      最后回退默认开发库地址。asyncpg 不接受 `postgresql+asyncpg://` 前缀，
      脚本会自动归一化为 `postgresql://`。
    - 所有删除在同一个事务内完成；任一步失败整体回滚。
"""

import argparse
import asyncio
import os
import sys
from pathlib import Path

# 脚本位于 backend/scripts/，项目根（含 .env 与 .venv）为 backend/
BACKEND_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DSN = "postgresql+asyncpg://tripilot:tripilot@localhost:5432/tripilot_dev"

# 删除顺序（子表在前，父表在后）：仅行程与对话数据，不触碰 users 表。
TABLES: list[str] = [
    "trip_items",
    "days",
    "messages",
    "trips",
    "conversations",
]


def resolve_dsn() -> str:
    """优先环境变量，其次解析 backend/.env，最后用默认开发库地址。"""
    env_dsn = os.getenv("DATABASE_URL")
    if env_dsn:
        return env_dsn
    env_path = BACKEND_DIR / ".env"
    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith("DATABASE_URL=") and not line.startswith("DATABASE_URL_TEST"):
                return line.split("=", 1)[1].strip()
    return DEFAULT_DSN


def normalize_dsn(dsn: str) -> str:
    """asyncpg 不接受 `postgresql+asyncpg://` 方言前缀，归一化为 `postgresql://`。"""
    return dsn.replace("+asyncpg", "")


async def count_rows(conn, table: str) -> int:
    return await conn.fetchval(f"SELECT COUNT(*) FROM {table}")


async def main() -> int:
    parser = argparse.ArgumentParser(description="删除历史行程数据（默认 dry-run）")
    parser.add_argument("--apply", action="store_true", help="真正执行删除（默认只统计）")
    parser.add_argument("--dsn", default=None, help="覆盖数据库连接串")
    args = parser.parse_args()

    raw_dsn = args.dsn or resolve_dsn()
    dsn = normalize_dsn(raw_dsn)

    try:
        import asyncpg
    except ImportError:
        print("✗ 未找到 asyncpg，请先安装（项目 .venv 已内置）。", file=sys.stderr)
        return 1

    try:
        conn = await asyncpg.connect(dsn)
    except Exception as exc:  # noqa: BLE001 - 连接失败需友好提示
        print(f"✗ 无法连接数据库：{exc}", file=sys.stderr)
        return 1

    try:
        # 统计删除前行数
        before = {t: await count_rows(conn, t) for t in TABLES}

        if not args.apply:
            print("=== DRY-RUN：以下为将要删除的数据量（未执行任何写入）===")
            for t in TABLES:
                print(f"  {t:16s}  {before[t]:>8d} 行")
            total = sum(before.values())
            print(f"  {'TOTAL':16s}  {total:>8d} 行")
            print("\n确认无误后加 --apply 执行。")
            return 0

        # 真正执行：单事务、全有或全无
        async with conn.transaction():
            print("=== APPLY：开始删除（单事务）===")
            for t in TABLES:
                deleted = await conn.execute(f"DELETE FROM {t}")
                # asyncpg execute 返回如 'DELETE 42'，解析数量
                n = int(deleted.split()[-1]) if deleted and deleted.split()[-1].isdigit() else before[t]
                print(f"  {t:16s}  已删除 {n:>8d} 行（删除前 {before[t]} 行）")

        # 删除后复核
        after = {t: await count_rows(conn, t) for t in TABLES}
        print("\n=== 删除后复核 ===")
        all_zero = all(v == 0 for v in after.values())
        for t in TABLES:
            flag = "OK" if after[t] == 0 else "⚠ 仍有残留"
            print(f"  {t:16s}  剩余 {after[t]:>8d} 行  {flag}")
        print("\n✓ 完成。" if all_zero else "\n⚠ 部分表仍有残留数据，请检查。")
        return 0 if all_zero else 2
    finally:
        await conn.close()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
