"""Updates: finding a newer release, and swapping the executable for it (no network, no real restart)."""

import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

from sparescreen import panel, update
from sparescreen.config import ConfigStore
from tests.test_signing import HASHED, MINISIGN_KEY

RELEASE = {
    "tag_name": "v0.12.0",
    "html_url": "https://github.com/gustacassel/SpareScreen/releases/tag/v0.12.0",
    "assets": [
        {"name": "sparescreen-windows-x64.exe", "browser_download_url": "https://example.test/win.exe"},
        {"name": "sparescreen-linux-x64", "browser_download_url": "https://example.test/linux"},
        {"name": "SHA256SUMS", "browser_download_url": "https://example.test/sums"},
    ],
}
NEW = b"the new version"


class MarkerCase(unittest.TestCase):
    """A temporary folder with the trial's marker in it, so tests never see this PC's own."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.marker = self.folder / "home" / "update.json"
        patch = mock.patch.object(update, "MARKER", self.marker)
        patch.start()
        self.addCleanup(patch.stop)

    def try_version(self, version="0.12.0"):
        update.write_marker({"state": "trying", "from": "0.11.0", "to": version})


class Response(io.BytesIO):
    """Stands in for urlopen()'s response."""

    def __init__(self, data):
        super().__init__(data)
        self.headers = {"Content-Length": str(len(data))}


class VersionTest(unittest.TestCase):
    def test_parse_and_compare(self):
        self.assertEqual(update.parse_version("v0.11.0"), (0, 11, 0))
        self.assertEqual(update.parse_version("1.2"), (1, 2))
        self.assertEqual(update.parse_version("v1.0-beta"), ())
        self.assertEqual(update.parse_version(None), ())
        self.assertTrue(update.is_newer("0.12.0", "0.11.0"))
        self.assertTrue(update.is_newer("0.10.0", "0.9.9"))  # numbers, not text
        self.assertFalse(update.is_newer("0.11.0", "0.11.0"))
        self.assertFalse(update.is_newer("0.10.0", "0.11.0"))
        self.assertFalse(update.is_newer("nonsense", "0.11.0"))

    def test_parse_sums(self):
        digest = "a" * 64
        text = f"{digest}  sparescreen-linux-x64\n{'B' * 64} *sparescreen-windows-x64.exe\nnot a line\n"
        self.assertEqual(update.parse_sums(text), {"sparescreen-linux-x64": digest,
                                                   "sparescreen-windows-x64.exe": "b" * 64})


class CheckTest(MarkerCase):
    def test_finds_a_newer_release(self):
        updater = update.Updater(current="0.11.0", frozen=True, platform="win32")
        with mock.patch.object(update, "_get", return_value=json.dumps(RELEASE).encode()):
            updater.check()
        self.assertEqual(updater.available(), "0.12.0")
        self.assertTrue(updater.can_install())
        self.assertEqual(updater.read(), {"version": "0.11.0", "latest": "0.12.0"})
        self.assertIsNone(updater.error)

    def test_up_to_date(self):
        updater = update.Updater(current="0.12.0", frozen=True, platform="win32")
        with mock.patch.object(update, "_get", return_value=json.dumps(RELEASE).encode()):
            updater.check()
        self.assertIsNone(updater.available())
        self.assertFalse(updater.can_install())

    def test_failures_are_kept_not_raised(self):
        updater = update.Updater(current="0.11.0")
        for problem in (OSError("offline"), b"not json", json.dumps({"tag_name": "nightly"}).encode(),
                        json.dumps(["unexpected"]).encode()):
            with mock.patch.object(update, "_get", side_effect=problem if isinstance(problem, Exception) else None,
                                   return_value=problem):
                updater.check()
            self.assertIn("Couldn't check for updates", updater.error)
            self.assertIsNone(updater.available())
            self.assertEqual(updater.status, "idle")

    def test_only_the_packaged_executable_installs(self):
        updater = update.Updater(current="0.11.0", frozen=False, platform="win32")
        updater.latest = {"version": "0.12.0", "url": "u", "assets": {"sparescreen-windows-x64.exe": "x",
                                                                      "SHA256SUMS": "s"}}
        self.assertFalse(updater.can_install())
        self.assertTrue(updater.how())

    def test_no_checksums_or_no_file_for_this_system(self):
        updater = update.Updater(current="0.11.0", frozen=True, platform="darwin")
        updater.latest = {"version": "0.12.0", "url": "u", "assets": {"sparescreen-macos-arm64": "x"}}
        self.assertFalse(updater.can_install())
        self.assertIn("checksums", updater.how())
        updater.latest["assets"] = {"SHA256SUMS": "s"}
        self.assertIn("no file for this system", updater.how())

    def test_setting_turns_the_check_off(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = ConfigStore(Path(tmp) / "config.json")
            self.assertTrue(update.Updater(config).enabled())  # on by default
            config.update({"update_check": False})
            self.assertFalse(update.Updater(config).enabled())


class InstallTest(MarkerCase):
    def setUp(self):
        super().setUp()
        self.exe = self.folder / "sparescreen-windows-x64.exe"
        self.exe.write_bytes(b"the old version")
        self.updater = update.Updater(current="0.11.0", frozen=True, executable=str(self.exe), platform="win32")
        self.updater.latest = {"version": "0.12.0", "url": "u",
                               "assets": {a["name"]: a["browser_download_url"] for a in RELEASE["assets"]}}
        self.updater.quit = mock.Mock()

    def run_install(self, data=NEW, listed="sparescreen-windows-x64.exe", version_output="SpareScreen 0.12.0\n"):
        sums = f"{hashlib.sha256(NEW).hexdigest()}  {listed}\n"
        ran = subprocess.CompletedProcess([], 0, stdout=version_output, stderr="")
        with mock.patch.object(update, "_get", return_value=sums.encode()), \
                mock.patch.object(update.urllib.request, "urlopen", return_value=Response(data)), \
                mock.patch.object(update.subprocess, "run", return_value=ran) as run:
            self.updater.status = "downloading"
            self.updater._install()  # what install() runs on its thread
        return run

    def test_swaps_and_restarts(self):
        run = self.run_install()
        self.assertEqual(self.exe.read_bytes(), NEW)
        self.assertEqual(self.updater.old_file.read_bytes(), b"the old version")
        self.assertFalse(self.updater.new_file.exists())
        self.assertEqual(run.call_args[0][0], [str(self.updater.new_file), "--version"])
        self.assertEqual(self.updater.status, "restarting")
        self.assertTrue(self.updater.relaunch_wanted)
        self.updater.quit.assert_called_once()
        self.assertEqual(update.read_marker(), {"state": "trying", "from": "0.11.0", "to": "0.12.0"})

    def check_untouched(self, message):
        self.assertEqual(self.exe.read_bytes(), b"the old version")
        self.assertFalse(self.updater.new_file.exists())
        self.assertFalse(self.updater.old_file.exists())
        self.assertEqual(self.updater.status, "failed")
        self.assertIn(message, self.updater.error)
        self.assertFalse(self.updater.relaunch_wanted)
        self.updater.quit.assert_not_called()
        self.assertFalse(self.marker.exists())

    def test_wrong_checksum_is_discarded(self):
        self.run_install(data=b"something else")
        self.check_untouched("checksum")

    def test_checksums_without_this_file(self):
        self.run_install(listed="sparescreen-linux-x64")
        self.check_untouched("don't list")

    def test_a_file_that_does_not_start_is_not_installed(self):
        self.run_install(version_output="")
        self.check_untouched("didn't start")

    def test_another_version_that_contains_the_number_is_refused(self):
        self.updater.latest["version"] = "12.0"  # the old 0.12.0 offered again as "12.0"
        self.run_install(version_output="SpareScreen 0.12.0\n")
        self.check_untouched("didn't start")

    def test_without_a_marker_the_update_still_goes_on(self):
        with mock.patch.object(update, "write_marker", side_effect=OSError("read-only")):
            self.run_install()
        self.assertEqual(self.exe.read_bytes(), NEW)
        self.assertTrue(self.updater.relaunch_wanted)

    def clean_up(self, answers=True):
        with mock.patch.object(update.threading, "Thread") as thread:
            self.updater.clean_up(("0.0.0.0", 1))
        with mock.patch.object(update.time, "sleep") as sleep, \
                mock.patch.object(update, "_answers", return_value=answers):
            thread.call_args[1]["target"]()  # run the removal here instead of on a thread
        return sleep

    def test_a_healthy_version_ends_its_trial_and_removes_the_old_file(self):
        self.updater.current = "0.12.0"
        self.updater.old_file.write_bytes(b"left over")
        self.try_version()
        sleep = self.clean_up()
        sleep.assert_called_once_with(update.HEALTHY_AFTER)  # not before it has proven itself
        self.assertFalse(self.updater.old_file.exists())
        self.assertFalse(self.marker.exists())

    def test_the_old_file_stays_while_the_new_version_does_not_answer(self):
        self.updater.current = "0.12.0"
        self.updater.old_file.write_bytes(b"the way back")
        self.try_version()
        self.clean_up(answers=False)
        self.assertTrue(self.updater.old_file.exists())
        self.assertTrue(update.on_trial("0.12.0"))

    def test_the_old_file_stays_when_updated_again_meanwhile(self):
        self.updater.old_file.write_bytes(b"the way back")
        self.try_version("0.13.0")
        self.clean_up()
        self.assertTrue(self.updater.old_file.exists())
        self.assertTrue(update.on_trial("0.13.0"))


class SignatureTest(InstallTest):
    """With a public key inside, everything InstallTest covers plus the signature. The
    signature itself is tested in test_signing.py."""

    def setUp(self):
        super().setUp()
        patch = mock.patch.object(update, "PUBLIC_KEY", MINISIGN_KEY)
        patch.start()
        self.addCleanup(patch.stop)
        self.updater.latest["assets"][update.SIGNATURE] = "https://example.test/sig"
        self.valid = True

    def run_install(self, **kwargs):
        with mock.patch.object(update, "minisign_verify", return_value=self.valid) as self.verify:
            return super().run_install(**kwargs)

    def test_checks_the_signature_of_the_checksums(self):
        self.assertTrue(self.updater.can_install())
        self.run_install()
        key, data, _ = self.verify.call_args[0]
        self.assertEqual(key, MINISIGN_KEY)
        self.assertEqual(update.parse_sums(data.decode()),
                         {"sparescreen-windows-x64.exe": hashlib.sha256(NEW).hexdigest()})

    def test_a_wrong_signature_is_refused(self):
        self.valid = False
        run = self.run_install()
        self.check_untouched("isn't signed with SpareScreen's key")
        run.assert_not_called()  # nothing of it was run

    def test_someone_elses_signature_is_refused_for_real(self):
        files = {"https://example.test/sums": f"{'a' * 64}  sparescreen-windows-x64.exe\n".encode(),
                 "https://example.test/sig": HASHED.encode()}  # right key, but signs other data
        with mock.patch.object(update, "_get", side_effect=files.__getitem__), \
                mock.patch.object(update.urllib.request, "urlopen") as urlopen:
            self.updater._install()
        self.check_untouched("isn't signed with SpareScreen's key")
        urlopen.assert_not_called()

    def test_an_unsigned_release_is_refused(self):
        del self.updater.latest["assets"][update.SIGNATURE]
        self.assertFalse(self.updater.can_install())
        self.assertIn("isn't signed", self.updater.how())
        self.run_install()  # even if asked anyway
        self.check_untouched("isn't signed")


class UndoneTest(MarkerCase):
    """What the version that was put back says and does."""

    def setUp(self):
        super().setUp()
        update.write_marker({"state": "undone", "from": "0.11.0", "to": "0.12.0", "reason": "it stopped"})

    def updater(self, current="0.11.0", latest="0.12.0"):
        updater = update.Updater(current=current, frozen=True, platform="win32")
        updater.latest = {"version": latest, "url": "u",
                          "assets": {a["name"]: a["browser_download_url"] for a in RELEASE["assets"]}}
        return updater

    def test_the_window_says_so_and_does_not_offer_it_again(self):
        updater = self.updater()
        updater.latest = None  # just started, not checked yet
        self.assertEqual(updater.state()["error"], "The update to 0.12.0 was undone: it stopped, so 0.11.0 was put back.")
        self.assertIn("undone", panel.Panel(updater=updater)._update_check()["detail"])
        updater = self.updater()
        updater.checked_at = 1
        state = updater.state()
        self.assertEqual((state["undone"], state["can_install"], state["error"]), ("0.12.0", False, None))
        self.assertIn("was undone", state["how"])
        with mock.patch.object(update.threading, "Thread") as thread:
            updater.install()
        thread.assert_not_called()

    def test_the_next_version_is_offered(self):
        updater = self.updater(latest="0.12.1")
        self.assertTrue(updater.can_install())
        self.assertEqual(updater.state()["how"], "")

    def test_forgotten_once_that_version_or_a_newer_one_runs(self):
        for current in ("0.12.0", "0.13.0"):
            self.assertIsNone(self.updater(current=current).state()["undone"])

    def test_a_damaged_marker_is_ignored(self):
        for text in ("", "[]", "{", '{"state": "undone"}', '{"state": "undone", "to": 5}'):
            self.marker.write_text(text, encoding="utf-8")
            self.assertIsNone(self.updater().undone, text)


class RunTest(MarkerCase):
    """update.run(): the packaged executable's main(), on trial or not."""

    def run_main(self, main, env=None):
        with mock.patch.dict(os.environ, {update.TRIAL_ENV: "0.12.0"} if env is None else env), \
                mock.patch.object(update.signal, "signal"):
            return update.run(main)

    def test_closing_it_ends_the_trial(self):
        seen = []
        self.try_version()
        self.assertIsNone(self.run_main(lambda: seen.append(os.environ.get(update.TRIAL_ENV))))
        self.assertEqual(seen, [None])  # not passed on to the programs it starts
        self.assertFalse(self.marker.exists())

        self.try_version()
        with self.assertRaises(KeyboardInterrupt):
            self.run_main(mock.Mock(side_effect=KeyboardInterrupt))
        self.assertFalse(self.marker.exists())

    def test_ends_the_trial_even_if_the_marker_is_being_read(self):
        self.try_version()
        real = os.unlink
        with mock.patch.object(update.Path, "unlink", autospec=True,
                               side_effect=[PermissionError(), None]) as unlink, \
                mock.patch.object(update.time, "sleep", side_effect=lambda s: real(self.marker)):
            update.end_trial("0.12.0")
        unlink.assert_called_once()
        self.assertFalse(update.on_trial())

    def test_a_crash_or_an_error_leaves_it_to_the_watcher(self):
        for problem in (RuntimeError("broken"), SystemExit(2)):  # 2: an option it no longer has
            self.try_version()
            with self.assertRaises(type(problem)):
                self.run_main(mock.Mock(side_effect=problem))
            self.assertTrue(update.on_trial("0.12.0"))
        self.assertEqual(self.run_main(lambda: 1), 1)  # couldn't use the port
        self.assertTrue(update.on_trial("0.12.0"))

    def test_another_copy_does_not_end_the_trial(self):
        self.try_version()
        self.run_main(lambda: 0, env={})
        self.run_main(lambda: 0, env={update.TRIAL_ENV: "0.11.5"})  # it just updated itself to 0.12.0
        self.assertTrue(update.on_trial("0.12.0"))

    def test_runs_the_watcher(self):
        main = mock.Mock()
        with mock.patch.object(update, "watch", return_value=0) as watch:
            self.assertEqual(self.run_main(main, env={update.WATCH_ENV: "1"}), 0)
        watch.assert_called_once_with()
        main.assert_not_called()


class WatchTest(MarkerCase):
    """The old version as the watcher of the new one, with real files and made-up processes."""

    def setUp(self):
        super().setUp()
        self.exe = self.folder / "sparescreen.exe"
        self.old = self.folder / "sparescreen.exe.old"
        self.exe.write_bytes(NEW)
        self.old.write_bytes(b"the old version")
        self.try_version()
        self.process = mock.Mock()
        self.process.is_running.return_value = True
        self.process.status.return_value = "running"
        self.on_sleep = lambda: None

    def watch(self, pid="123"):
        def sleep(seconds):
            self.slept.append(seconds)
            self.on_sleep()

        self.slept = []
        with mock.patch.dict(os.environ, {update.WATCH_ENV: pid, "KEPT": "1"}), \
                mock.patch.object(sys, "executable", str(self.old)), \
                mock.patch.object(sys, "argv", [str(self.old), "--no-usb"]), \
                mock.patch.object(update.psutil, "Process", return_value=self.process), \
                mock.patch.object(update.time, "sleep", side_effect=sleep), \
                mock.patch.object(update, "_stop_all") as self.stop_all, \
                mock.patch.object(update, "_spawn") as self.spawn:
            return update.watch()

    def check_undone(self, reason):
        self.assertEqual(self.exe.read_bytes(), b"the old version")
        self.assertFalse(self.old.exists())
        saved = update.read_marker()
        self.assertEqual((saved["state"], saved["from"], saved["to"]), ("undone", "0.11.0", "0.12.0"))
        self.assertIn(reason, saved["reason"])
        self.stop_all.assert_called_once_with(self.exe)
        self.spawn.assert_called_once()
        command, env = self.spawn.call_args[0]
        self.assertEqual(command, [str(self.exe), "--no-usb", "--background"])
        self.assertEqual(env["KEPT"], "1")
        self.assertNotIn(update.WATCH_ENV, env)  # it isn't a watcher, and nobody watches it
        self.assertNotIn(update.TRIAL_ENV, env)

    def check_left_alone(self):
        self.assertEqual(self.exe.read_bytes(), NEW)
        self.assertTrue(self.old.exists())
        self.spawn.assert_not_called()

    def test_puts_the_old_file_back_after_a_crash(self):
        def crash():
            if len(self.slept) == 3:
                self.process.is_running.return_value = False

        self.on_sleep = crash
        self.assertEqual(self.watch(), 0)
        self.check_undone("stopped working")
        self.assertEqual(self.slept, [1, 1, 1, update.GRACE])

    def test_a_dead_process_not_collected_yet_counts_as_dead(self):
        self.process.status.return_value = update.psutil.STATUS_ZOMBIE
        self.watch()
        self.check_undone("stopped working")

    def test_puts_the_old_file_back_when_it_never_gets_to_work(self):
        self.watch()
        self.check_undone("never got to work")
        self.assertEqual(len(self.slept), update.WATCH_FOR)

    def test_could_not_even_be_started(self):
        self.watch(pid="0")
        self.check_undone("stopped working")

    def test_leaves_a_healthy_or_closed_version_alone(self):
        self.on_sleep = lambda: update.end_trial("0.12.0")
        self.assertEqual(self.watch(), 0)
        self.check_left_alone()
        # Closed: the process went away first and the marker during the grace time.
        self.try_version()
        self.process.is_running.return_value = False
        self.assertEqual(self.watch(), 0)
        self.assertEqual(self.slept, [update.GRACE])
        self.check_left_alone()

    def test_never_undoes_twice(self):
        self.process.is_running.return_value = False
        self.watch()
        self.old.write_bytes(b"the old version")
        self.exe.write_bytes(NEW)
        self.watch()  # the marker already says it was undone
        self.check_left_alone()

    def test_does_nothing_if_it_cannot_be_remembered(self):
        self.process.is_running.return_value = False
        with mock.patch.object(update, "write_marker", side_effect=OSError("read-only")):
            self.assertEqual(self.watch(), 1)
        self.check_left_alone()

    def test_a_file_that_stays_locked(self):
        self.process.is_running.return_value = False
        real = os.replace
        with mock.patch.object(update.os, "replace", side_effect=lambda a, b: (_ for _ in ()).throw(
                PermissionError()) if Path(a) == self.old else real(a, b)):
            self.assertEqual(self.watch(), 1)
        self.check_left_alone()
        self.assertTrue(update.on_trial("0.12.0"))

    def test_only_the_old_file_watches(self):
        self.old = self.exe
        self.assertEqual(self.watch(), 0)
        self.spawn.assert_not_called()


class StopAllTest(unittest.TestCase):
    def test_ends_only_what_runs_from_that_file(self):
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        self.addCleanup(child.wait)
        self.addCleanup(child.kill)
        process = update.psutil.Process(child.pid)
        others = mock.Mock(info={"exe": str(Path(sys.executable).with_name("other"))})
        hidden = mock.Mock(info={"exe": None})  # another user's process
        process.info = {"exe": process.exe()}
        with mock.patch.object(update.psutil, "process_iter", return_value=[process, others, hidden]):
            update._stop_all(Path(process.exe()))
        self.assertFalse(update._alive(child.pid, process))
        others.kill.assert_not_called()
        hidden.kill.assert_not_called()


class AnswersTest(unittest.TestCase):
    def test_any_reply_counts(self):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_error(404)

            def log_message(self, *args):
                pass

        server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        port = server.server_address[1]
        self.assertTrue(update._answers(("0.0.0.0", port)))
        server.shutdown()
        server.server_close()
        with mock.patch.object(update.time, "sleep"):
            self.assertFalse(update._answers(("127.0.0.1", port)))
        self.assertTrue(update._answers(None))


class RelaunchTest(MarkerCase):
    def relaunch_on_trial(self, platform, **patches):
        """relaunch() right after an update, and the watcher it starts: (command, env)."""
        exe = self.folder / "sparescreen"
        self.exe, self.old = str(exe), str(exe) + ".old"
        Path(self.old).write_bytes(b"the old version")
        self.try_version()
        with mock.patch.object(sys, "platform", platform), \
                mock.patch.object(sys, "argv", [self.exe, "--no-usb"]), \
                mock.patch.object(sys, "executable", self.exe), \
                mock.patch.object(update.os, "execve", create=True) as self.execve, \
                mock.patch.object(update, "_spawn", **patches) as self.spawn:
            update.relaunch({"EXTRA": "1"})

    def test_windows_starts_the_watcher_after_the_new_version(self):
        self.relaunch_on_trial("win32", side_effect=[77, 78])
        (new, new_env), (watcher, env) = (call[0] for call in self.spawn.call_args_list)
        self.assertEqual(new, [self.exe, "--no-usb", "--background"])
        self.assertEqual(new_env[update.TRIAL_ENV], "0.12.0")
        self.assertNotIn(update.WATCH_ENV, new_env)
        self.assertEqual(watcher, [self.old, "--no-usb"])
        self.assertEqual((env[update.WATCH_ENV], env["EXTRA"]), ("77", "1"))
        self.assertNotIn(update.TRIAL_ENV, env)

    def test_windows_new_version_that_cannot_be_started(self):
        with self.assertRaises(OSError):
            self.relaunch_on_trial("win32", side_effect=[OSError("blocked"), 78])
        self.assertEqual(self.spawn.call_args[0][1][update.WATCH_ENV], "0")

    def test_others_start_the_watcher_before_being_replaced(self):
        self.relaunch_on_trial("linux", return_value=78)
        (command, env), = (call[0] for call in self.spawn.call_args_list)
        self.assertEqual(command, [self.old, "--no-usb"])
        self.assertEqual(env[update.WATCH_ENV], str(os.getpid()))  # the new version keeps this id
        self.assertEqual(self.execve.call_args[0][2][update.TRIAL_ENV], "0.12.0")

    def test_without_a_watcher_the_update_goes_on(self):
        self.relaunch_on_trial("linux", side_effect=OSError("blocked"))
        self.execve.assert_called_once()

    def test_windows_starts_a_windowless_copy(self):
        with mock.patch.object(sys, "platform", "win32"), \
                mock.patch.object(sys, "argv", ["sparescreen.exe", "--no-usb"]), \
                mock.patch.object(sys, "executable", r"C:\Apps\sparescreen.exe"), \
                mock.patch.object(update.subprocess, "Popen") as popen:
            update.relaunch({"EXTRA": "1"})
        args, kwargs = popen.call_args
        self.assertEqual(args[0], [r"C:\Apps\sparescreen.exe", "--no-usb", "--background"])
        self.assertEqual(kwargs["env"]["EXTRA"], "1")
        self.assertEqual(kwargs["env"]["PYINSTALLER_RESET_ENVIRONMENT"], "1")

    def test_others_replace_the_process(self):
        with mock.patch.object(sys, "platform", "linux"), \
                mock.patch.object(sys, "argv", ["sparescreen", "--no-usb"]), \
                mock.patch.object(sys, "executable", "/opt/sparescreen"), \
                mock.patch.object(update.os, "execve", create=True) as execve:
            update.relaunch()
        self.assertEqual(execve.call_args[0][:2], ("/opt/sparescreen", ["/opt/sparescreen", "--no-usb"]))


class PanelTest(MarkerCase):
    def setUp(self):
        super().setUp()
        self.updater = update.Updater(current="0.11.0", frozen=True, platform="win32")

    def test_check_row(self):
        p = panel.Panel(updater=self.updater)
        self.assertEqual(p._update_check()["action"]["id"], "update_check_now")
        self.updater.checked_at = 1
        self.assertIn("Up to date", p._update_check()["detail"])
        self.updater.latest = {"version": "0.12.0", "url": "u", "assets": {}}
        self.assertIn("0.12.0 is available", p._update_check()["detail"])
        self.assertIsNone(panel.Panel()._update_check())

    def test_actions(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = ConfigStore(Path(tmp) / "config.json")
            p = panel.Panel(updater=self.updater, config=config)
            with mock.patch.object(self.updater, "install") as install:
                self.assertTrue(p.act("update_install")["ok"])
            install.assert_called_once()
            self.assertTrue(p.act("update_auto", {"on": False})["ok"])
            self.assertFalse(config.read()["update_check"])


if __name__ == "__main__":
    unittest.main()


class CertificatesTest(unittest.TestCase):
    """The executable's own OpenSSL looks for certificates where the build machine keeps
    them; elsewhere (Fedora, macOS) it must be pointed at the system's list."""

    def test_uses_the_systems_list(self):
        found = {}
        with mock.patch.object(sys, "platform", "linux"), \
                mock.patch.dict(update.os.environ, {}, clear=True), \
                mock.patch.object(update.os.path, "isfile", lambda path: path == "/etc/pki/tls/certs/ca-bundle.crt"), \
                mock.patch.object(update.ssl, "create_default_context",
                                  side_effect=lambda **kw: found.update(kw) or "context"):
            self.assertEqual(update.ssl_context(), "context")
        self.assertEqual(found, {"cafile": "/etc/pki/tls/certs/ca-bundle.crt"})

    def test_windows_and_ssl_cert_file_keep_the_default(self):
        for platform, env in (("win32", {}), ("linux", {"SSL_CERT_FILE": "/my/certs.pem"})):
            with mock.patch.object(sys, "platform", platform), \
                    mock.patch.dict(update.os.environ, env, clear=True), \
                    mock.patch.object(update.ssl, "create_default_context") as create:
                update.ssl_context()
            create.assert_called_once_with()
