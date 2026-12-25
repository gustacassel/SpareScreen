"""Reads the data sources again and again and publishes what they say.

Each source is read on a thread of its own: one that is slow (a tool that hangs, a disk
waking up) can't hold up the others. On every round the sampler asks all of them for a
reading, gives them a moment and publishes the latest value of each, so a late one just
shows up in the next round. A source is never read twice at once, and always from the same
thread (psutil counts CPU usage per thread).

Rounds are `interval` seconds apart while somebody is looking (an open dashboard or the PC
window) and IDLE_EVERY apart otherwise: reading everything every second costs some CPU that
nobody would see. The sources don't mind: they measure the time between readings
themselves, and what must happen on its own (updates, resting a USB phone's screen, the
sleep notice) runs on other threads.
"""

from __future__ import annotations

import sys
import threading
import time
import traceback
from typing import TYPE_CHECKING, Any, Optional

from .faults import describe, trace
from .shapes import Json, Source

if TYPE_CHECKING:
    from .server import Clients, Hub

IDLE_EVERY = 5     # seconds between rounds with nobody looking (the page's charts break over 6)
FIRST_WAIT = 2.0   # seconds the first round waits for everyone, so the page starts complete
MOMENT = 0.3       # seconds the others do (at most half a round)
STUCK_AFTER = 30   # seconds without an answer: the last value is too old to show as if it were new


class Reader:
    """One source and its thread."""

    def __init__(self, source: Source, hub: Hub, answered: threading.Condition) -> None:
        self.source = source
        self.name = source.name
        self.value: Any = {"error": "no reading yet"}
        self.busy_since: Optional[float] = None  # when the reading going on now started
        self._hub = hub
        self._answered = answered
        self._go = threading.Event()
        self._thread = threading.Thread(target=self._loop, name=f"read-{self.name}", daemon=True)
        self._thread.start()

    def ask(self) -> bool:
        """Starts a reading, unless the last one is still going on."""
        busy_since = self.busy_since
        if busy_since is not None:
            self._check_stuck(time.monotonic() - busy_since)
            return False
        self.busy_since = time.monotonic()
        self._go.set()
        return True

    def _loop(self) -> None:
        while True:
            self._go.wait()
            self._go.clear()
            try:
                value = self.source.read()
                self._hub.faults.ok(self.name)
            except Exception as exc:  # one failing source does not take down the others
                value = {"error": describe(exc)}
                self._hub.faults.failed(self.name, value["error"], trace(exc))
            with self._answered:
                self.value, self.busy_since = value, None
                self._answered.notify_all()

    def _check_stuck(self, seconds: float) -> None:
        if seconds < STUCK_AFTER:
            return
        error = f"no answer for over {STUCK_AFTER} s"
        with self._answered:
            if self.busy_since is None:
                return  # it has just answered
            self.value = {"error": error}
        frame = sys._current_frames().get(self._thread.ident or 0)  # where it's waiting
        self._hub.faults.failed(self.name, error, "".join(traceback.format_stack(frame)) if frame else "")


class Sampler:
    def __init__(self, hub: Hub, sources: list[Source], interval: float, clients: Clients) -> None:
        self.hub = hub
        self.interval = max(interval, 0.1)  # --interval 0 would take a whole core
        self.clients = clients
        self._stopped = False
        self._answered = threading.Condition()
        self._readers = [Reader(source, hub, self._answered) for source in sources]

    def start(self) -> None:
        threading.Thread(target=self._loop, name="sampler", daemon=True).start()

    def stop(self) -> None:
        self._stopped = True
        self.clients.arrived.set()

    def _loop(self) -> None:
        wait = FIRST_WAIT
        due = time.monotonic()
        while not self._stopped:
            try:
                self.round(wait)
            except Exception as exc:  # e.g. a value JSON can't carry: the next round may be fine
                self.hub.faults.failed("sampler", describe(exc), trace(exc))
            else:
                self.hub.faults.ok("sampler")
            wait = min(MOMENT, self.interval / 2)
            # From when this round was due, not from now: reading takes time, and the rounds
            # would drift apart. After a long pause (the PC slept) there's nothing to catch up.
            due = max(due + self.pause(), time.monotonic())
            if self.clients.arrived.wait(due - time.monotonic()):
                self.clients.arrived.clear()
                due = time.monotonic()  # somebody opened the dashboard: fresh data right away

    def pause(self) -> float:
        return self.interval if self.clients.watching() else max(self.interval, IDLE_EVERY)

    def round(self, wait: float) -> None:
        """Asks every source and publishes what there is after at most `wait` seconds."""
        started = time.time()
        # Only the ones asked now are waited for: one stuck since before would delay every round.
        asked = [reader for reader in self._readers if reader.ask()]
        with self._answered:
            self._answered.wait_for(lambda: all(r.busy_since is None for r in asked), wait)
            snapshot: Json = {"time": started}
            for reader in self._readers:
                snapshot[reader.name] = reader.value
        self.hub.publish(snapshot)
        self.hub.history.add(snapshot)
