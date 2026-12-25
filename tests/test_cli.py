"""The log file used without a console."""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sparescreen import cli


class LogFileTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.log = Path(tmp.name) / "sub" / "sparescreen.log"
        self.old = self.log.with_name("sparescreen.log.1")
        patch = mock.patch.object(cli, "LOG_FILE", self.log)
        patch.start()
        self.addCleanup(patch.stop)

    def start(self, text):
        """One run of SpareScreen that prints `text`."""
        with mock.patch.object(sys, "stdout"), mock.patch.object(sys, "stderr"):
            cli.log_to_file()
            print(text)
            sys.stdout.close()

    def test_keeps_the_previous_one(self):
        self.start("first: crashed")
        self.assertFalse(self.old.exists())
        self.start("second")
        self.assertEqual((self.old.read_text(), self.log.read_text()), ("first: crashed\n", "second\n"))
        self.start("third")
        self.assertEqual((self.old.read_text(), self.log.read_text()), ("second\n", "third\n"))

    def test_does_not_wipe_the_log_of_the_one_running(self):
        self.start("running")
        with mock.patch.object(cli.os, "replace", side_effect=PermissionError):  # Windows: the file is in use
            self.start("started again by mistake")
        self.assertEqual(self.log.read_text(), "running\nstarted again by mistake\n")


if __name__ == "__main__":
    unittest.main()
