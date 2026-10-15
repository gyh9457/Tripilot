"""Execution identity is scoped to an admitted operation, independent of HTTP."""
from contextlib import contextmanager
from contextvars import ContextVar

_current = ContextVar("planning_operation", default=None)


@contextmanager
def operation_context(operation):
    token = _current.set(operation)
    try:
        yield
    finally:
        _current.reset(token)


def current_operation():
    return _current.get()
