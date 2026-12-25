"""Reading the sources: a slow or broken one alone, idle rounds, what gets printed."""

import contextlib
import io
import threading
import time
import unittest
from unittest import mock

from sparescreen import panel, sampler
from sparescreen.faults import Faults
from sparescreen.history import History
from sparescreen.sampler import Reader, Sampler
from sparescreen.server import Clients, Hub


class Source:
    def __init__(self, name, read):
        self.name, self.read = name, read


def wait_until(condition, timeout=5):
    end = time.monotonic() + timeout
    while not condition():
        if time.monotonic() > end:
            raise AssertionError("it never happened")
        time.sleep(0.005)


def quiet():
    return contextlib.redirect_stdout(io.StringIO())


class SlowSourceTest(unittest.TestCase):
    def test_a_slow_source_does_not_hold_up_the_others(self):
        release, hub, count = threading.Event(), Hub(), []
        self.addCleanup(release.set)
        slow = Source("slow", lambda: release.wait(30) and "done")
        s = Sampler(hub, [slow, Source("fast", lambda: count.append(1) or len(count))], 0.1, Clients())
        for _ in range(3):
            s.round(0.05)
        self.assertEqual(hub.snapshot["fast"], 3)
        self.assertEqual(hub.snapshot["slow"], {"error": "no reading yet"})
        release.set()
        wait_until(lambda: s._readers[0].busy_since is None)
        s.round(1)
        self.assertEqual(hub.snapshot["slow"], "done")
        self.assertEqual(list(hub.snapshot), ["time", "slow", "fast"])

    def test_only_the_round_that_asked_waits_for_it(self):
        release = threading.Event()
        self.addCleanup(release.set)
        s = Sampler(Hub(), [Source("slow", lambda: release.wait(30))], 1, Clients())
        s.round(0.05)
        start = time.monotonic()
        s.round(10)  # still busy since the last round: nothing to wait for
        self.assertLess(time.monotonic() - start, 5)

    def test_always_the_same_thread(self):
        # psutil counts CPU usage per thread: another one each time would always read 0%.
        s = Sampler(Hub(), [Source("who", threading.get_ident)], 1, Clients())
        seen = set()
        for _ in range(3):
            s.round(5)
            seen.add(s.hub.snapshot["who"])
        self.assertEqual(len(seen), 1)

    def test_a_source_that_never_answers_stops_showing_old_data(self):
        release, hub = threading.Event(), Hub()
        self.addCleanup(release.set)
        answers = iter(["first"])
        s = Sampler(hub, [Source("stuck", lambda: next(answers, None) or release.wait(30))], 1, Clients())
        s.round(5)
        self.assertEqual(hub.snapshot["stuck"], "first")
        s.round(0.01)
        self.assertEqual(hub.snapshot["stuck"], "first")  # late, not stuck
        out = io.StringIO()
        with mock.patch.object(sampler, "STUCK_AFTER", 0), contextlib.redirect_stdout(out):
            s.round(0.01)
        self.assertIn("no answer", hub.snapshot["stuck"]["error"])
        self.assertIn("stuck", hub.faults.now())
        self.assertIn("release.wait", out.getvalue())  # where it's waiting

    def test_the_period_does_not_include_the_reading_time(self):
        hub, stamps = Hub(), []
        s = Sampler(hub, [Source("busy", lambda: time.sleep(0.09))], 0.2, Clients())
        publish = hub.publish
        with mock.patch.object(hub, "publish", side_effect=lambda snap: (stamps.append(snap["time"]), publish(snap))):
            s.start()
            self.addCleanup(s.stop)
            wait_until(lambda: len(stamps) >= 8)
        self.assertLess((stamps[7] - stamps[0]) / 7, 0.27)  # 0.29 or more if they added up

    def test_a_value_json_cannot_carry_does_not_end_the_sampler(self):
        hub, values = Hub(), iter([{1, 2}])
        s = Sampler(hub, [Source("odd", lambda: next(values, "fine"))], 0.1, Clients())
        with quiet():
            s.start()
            self.addCleanup(s.stop)
            wait_until(lambda: hub.snapshot.get("odd") == "fine")


class IdleTest(unittest.TestCase):
    def setUp(self):
        self.clients = Clients()
        self.clients._seen_at -= 3600  # nobody has looked for an hour

    def test_slower_with_nobody_looking(self):
        s = Sampler(Hub(), [], 1, self.clients)
        self.assertEqual(s.pause(), sampler.IDLE_EVERY)
        self.assertEqual(Sampler(Hub(), [], 60, self.clients).pause(), 60)  # the user's own, even slower
        key = self.clients.add({})
        self.clients._seen_at -= 3600
        self.assertEqual(s.pause(), 1)  # a dashboard is open, however long ago it was opened
        self.clients.remove(key)
        self.assertEqual(s.pause(), 1)  # the page may just be reloading
        self.clients._seen_at -= 3600
        self.assertEqual(s.pause(), sampler.IDLE_EVERY)
        self.clients.seen()  # the PC window asking
        self.assertEqual(s.pause(), 1)

    def test_a_new_client_gets_fresh_data_at_once(self):
        count = []
        s = Sampler(Hub(), [Source("n", lambda: count.append(1))], 0.1, self.clients)
        with mock.patch.object(sampler, "IDLE_EVERY", 60):
            s.start()
            self.addCleanup(s.stop)
            wait_until(lambda: count)
            time.sleep(0.3)
            self.assertEqual(len(count), 1)  # waiting a minute for the next one
            self.clients.add({})
            wait_until(lambda: len(count) >= 3)

    def test_history_keeps_its_line_while_idle(self):
        h = History()
        for i in range(5):
            h.add({"time": 1000 + i * sampler.IDLE_EVERY, "system": {"cpu": {"percent": 10}}})
        stamps = [p[0] for p in h.read()["points"]]
        self.assertEqual(len(stamps), 5)
        self.assertLess(sampler.IDLE_EVERY, 6)  # the page breaks the line over 3 steps


class HubTest(unittest.TestCase):
    def test_amended_values_win_over_the_round_going_on(self):
        hub = Hub()
        with mock.patch("sparescreen.server.time.time", return_value=100.0):
            hub.publish({"time": 98.0, "power": {"asleep": False}, "x": 1})
            hub.amend({"power": {"asleep": True}})
        self.assertEqual(hub.snapshot, {"time": 98.0, "power": {"asleep": True}, "x": 1})
        hub.publish({"time": 99.9, "power": {"asleep": False}})  # started before the notice
        self.assertTrue(hub.snapshot["power"]["asleep"])
        hub.publish({"time": 101.0, "power": {"asleep": False}})
        self.assertFalse(hub.snapshot["power"]["asleep"])

    def test_amend_before_any_reading(self):
        hub = Hub()
        hub.amend({"power": {"asleep": True}})
        self.assertEqual(hub.snapshot, {"power": {"asleep": True}})


class FaultsTest(unittest.TestCase):
    def test_printed_once_and_once_when_it_is_over(self):
        faults, out = Faults(), io.StringIO()
        with contextlib.redirect_stdout(out):
            faults.ok("a")
            for _ in range(5):
                faults.failed("a", "boom", "Traceback...")
                faults.ok("a")  # works now and then: still the same trouble
            for _ in range(faults.CLEAR_AFTER):
                faults.ok("a")
        self.assertEqual(out.getvalue(), "[a] failing: boom\nTraceback...\n[a] working again.\n")
        self.assertEqual(faults.now(), {})

    def test_a_failing_source_is_printed_with_its_traceback_and_shown_in_the_window(self):
        def broken():
            raise RuntimeError("sensor exploded")

        hub, out = Hub(), io.StringIO()
        s = Sampler(hub, [Source("media", broken), Source("empty", mock.Mock(side_effect=KeyError()))], 1, Clients())
        with contextlib.redirect_stdout(out):
            s.round(5)
            s.round(5)
        self.assertEqual(hub.snapshot["media"], {"error": "sensor exploded"})
        self.assertEqual(hub.snapshot["empty"], {"error": "KeyError"})  # never an empty text
        self.assertEqual(out.getvalue().count("[media] failing: sensor exploded"), 1)
        self.assertIn("in broken", out.getvalue())
        p = panel.Panel()
        self.assertIsNone(p._sources_check())
        p.hub = hub
        check = p.checks({})[0]
        self.assertEqual((check["id"], check["status"]), ("sources", "error"))
        self.assertIn("now playing (sensor exploded)", check["detail"])


class ReaderTest(unittest.TestCase):
    def test_not_asked_twice_while_busy(self):
        release, reads = threading.Event(), []
        self.addCleanup(release.set)
        r = Reader(Source("x", lambda: reads.append(1) or release.wait(30)), Hub(), threading.Condition())
        self.assertTrue(r.ask())
        self.assertFalse(r.ask())
        release.set()
        wait_until(lambda: r.busy_since is None)
        self.assertEqual(len(reads), 1)


if __name__ == "__main__":
    unittest.main()
