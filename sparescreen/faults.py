"""What is failing right now, printed once when it starts and once when it's over.

Readings happen every second: without this, a broken one would either stay silent or fill
the log. Used by the sampler (one entry per data source, also shown in the PC window) and
by the sensors (one per tool or driver they read).
"""

from __future__ import annotations

import threading
import traceback


def describe(exc: BaseException) -> str:
    """The error's message, or its type when it has none."""
    return str(exc) or type(exc).__name__


def trace(exc: BaseException) -> str:
    return "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))


class Faults:
    CLEAR_AFTER = 3  # good readings in a row: one that fails now and then isn't printed each time

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._failing: dict[str, str] = {}  # name -> the latest error
        self._good: dict[str, int] = {}     # name -> good readings since then

    def failed(self, name: str, error: str, detail: str = "") -> None:
        with self._lock:
            new = name not in self._failing
            self._failing[name], self._good[name] = error, 0
        if new:
            print(f"[{name}] failing: {error}" + (f"\n{detail.rstrip()}" if detail else ""), flush=True)

    def ok(self, name: str) -> None:
        with self._lock:
            if name not in self._failing:
                return
            self._good[name] += 1
            if self._good[name] < self.CLEAR_AFTER:
                return
            del self._failing[name], self._good[name]
        print(f"[{name}] working again.", flush=True)

    def now(self) -> dict[str, str]:
        """{name: error} of what is failing."""
        with self._lock:
            return dict(self._failing)
