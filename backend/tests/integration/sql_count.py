from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import event


@contextmanager
def count_selects(engine) -> Iterator[dict]:
    """统计引擎实际发出的 SELECT 语句数（忽略 BEGIN/COMMIT 等事务控制语句）。

    用于验证 design D6 的「单次往返、无 N+1」主张：会话数翻倍，SELECT 数应保持为 1。
    """
    counter = {"count": 0}

    def _on_execute(conn, cursor, statement, parameters, context, executemany):
        if not isinstance(statement, str):
            return
        # 业务查询以 SELECT 或 WITH（CTE 查询，如列表首条消息派生）开头；
        # 排除 BEGIN/COMMIT/SET 等事务控制语句，避免污染计数。
        s = statement.strip().upper()
        if s.startswith("SELECT") or s.startswith("WITH"):
            counter["count"] += 1

    # SQLAlchemy 明确：异步事件未实现，需监听 sync_engine（async 执行路径仍经其分发）。
    sync_engine = engine.sync_engine
    event.listen(sync_engine, "before_cursor_execute", _on_execute)
    try:
        yield counter
    finally:
        event.remove(sync_engine, "before_cursor_execute", _on_execute)
