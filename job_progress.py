"""Production progress, optionally observed by the local task worker."""

from collections.abc import Callable
from contextlib import contextmanager

observer: Callable | None = None


def report(stage, state="running", **values):
    if observer is not None:
        observer(stage, state, values)


@contextmanager
def stage(name):
    report(name)
    try:
        yield
    except Exception:
        report(name, "failed")
        raise
    else:
        report(name, "done")
