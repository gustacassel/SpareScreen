"""Small pure functions: names, game detection, config validation, status line."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sparescreen import dev, statusline
from sparescreen.activity import friendly_name
from sparescreen.games import HELPERS, game_name
from sparescreen.config import DEFAULTS, SCHEMA, SETTINGS, ConfigStore, clean
from sparescreen.hwinfo import short_cpu_name, short_gpu_name


class HardwareNamesTest(unittest.TestCase):
    def test_cpu_names(self):
        self.assertEqual(short_cpu_name("AMD Ryzen 5 7600X 6-Core Processor"), "Ryzen 5 7600X")
        self.assertEqual(short_cpu_name("13th Gen Intel(R) Core(TM) i7-13700K"), "Core i7-13700K")
        self.assertEqual(short_cpu_name("Intel(R) Core(TM) i5-8250U CPU @ 1.60GHz"), "Core i5-8250U")
        self.assertEqual(short_cpu_name("Apple M2 Pro"), "Apple M2 Pro")

    def test_gpu_names(self):
        self.assertEqual(short_gpu_name("NVIDIA GeForce RTX 4070"), "RTX 4070")
        self.assertEqual(short_gpu_name("AMD Radeon RX 7800 XT"), "Radeon RX 7800 XT")
        self.assertEqual(short_gpu_name("Intel(R) UHD Graphics 770"), "UHD Graphics 770")


class GameDetectionTest(unittest.TestCase):
    def test_store_libraries(self):
        cases = {
            r"D:\SteamLibrary\steamapps\common\Hollow Peaks\bin\game.exe": "Hollow Peaks",
            r"C:\Program Files\Epic Games\Some Game\Binaries\Win64\x.exe": "Some Game",
            r"C:\XboxGames\Another Game\Content\game.exe": "Another Game",
            "/home/user/.local/share/Steam/steamapps/common/Linux Game/run": "Linux Game",
        }
        for path, name in cases.items():
            self.assertEqual(game_name(path), name, path)

    def test_not_games(self):
        self.assertIsNone(game_name(r"C:\Windows\explorer.exe"))
        self.assertIsNone(game_name(r"D:\SteamLibrary\steamapps\common\Steamworks Shared\redist.exe"))
        self.assertIsNone(game_name(None))

    def test_helper_processes(self):
        self.assertTrue(HELPERS.search("UnityCrashHandler64.exe"))
        self.assertTrue(HELPERS.search("EasyAntiCheat.exe"))
        self.assertFalse(HELPERS.search("HollowPeaks.exe"))

    def test_friendly_name_falls_back_to_process_name(self):
        self.assertEqual(friendly_name("someapp.exe", None), "someapp")


class ConfigTest(unittest.TestCase):
    def test_clean_keeps_only_valid_values(self):
        self.assertEqual(clean({"theme": "neon", "rotate": 30, "sound": False}),
                         {"theme": "neon", "rotate": 30, "sound": False})
        self.assertEqual(clean({"theme": "grafite", "rotate": 7, "sound": "yes", "other": 1}), {})
        self.assertEqual(clean("not a dict"), {})

    def test_screens_keep_order_and_need_at_least_one(self):
        self.assertEqual(clean({"screens": ["pc", "hardware", "nope"]})["screens"], ["hardware", "pc"])
        self.assertNotIn("screens", clean({"screens": []}))
        self.assertEqual(clean({"screens": ["claude", "pc"]})["screens"], ["ai", "pc"])  # old name
        # The game screen is not a choice: it only shows in game mode.
        self.assertEqual(clean({"screens": ["music", "game"]})["screens"], ["music"])

    def test_game_mode_is_a_boolean(self):
        self.assertEqual(clean({"game_mode": False}), {"game_mode": False})
        self.assertEqual(clean({"game_mode": "off"}), {})

    def test_values_keep_their_type(self):
        self.assertEqual(clean({"rotate": False, "photo_seconds": True, "sound": 1, "notify": 0}), {})  # False == 0
        self.assertEqual(clean({"theme": ["neon"], "screens": "pc", "fan_names": [], "cpu_fan": 2}), {})

    def test_units(self):
        self.assertEqual((DEFAULTS["temp_unit"], DEFAULTS["clock"]), ("c", "24h"))  # as before the settings existed
        self.assertEqual(clean({"temp_unit": "f", "clock": "12h"}), {"temp_unit": "f", "clock": "12h"})
        self.assertEqual(clean({"temp_unit": "k", "clock": 12}), {})

    def test_night_hours_take_any_two_hours(self):
        for hours in ("22-7", "23-7", "0-8", "13-14", "8-8", "0-23"):  # the first three were the only choices once
            self.assertEqual(clean({"night_hours": hours}), {"night_hours": hours})
        self.assertEqual(clean({"night_hours": "07-09"}), {"night_hours": "7-9"})
        for wrong in ("24-7", "23-24", "-1-7", "23", "23-7-8", "23:00-7", " 23-7", "23-7\n", "", None, 23, [23, 7]):
            self.assertEqual(clean({"night_hours": wrong}), {}, wrong)

    def test_every_default_is_a_valid_value(self):
        self.assertEqual(clean(DEFAULTS), {s.key: s.default for s in SETTINGS})
        self.assertEqual(len({s.key for s in SETTINGS}), len(SETTINGS))

    def test_schema_only_goes_out_when_asked(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            store = ConfigStore(path)
            answer = store.update({})  # what the page sends to get it
            self.assertEqual(answer["schema"], SCHEMA)
            self.assertEqual(answer["theme"], "graphite")
            self.assertFalse(path.exists())  # nothing changed: nothing written
            store.update({"theme": "neon"})
            self.assertNotIn("schema", store.read())  # not with the data every second
            self.assertNotIn("schema", json.loads(path.read_text(encoding="utf-8")))

    def test_fan_names_and_cpu_fan(self):
        out = clean({"fan_names": {"Fan 2": "  Radiator  ", "Fan 3": "   "}, "cpu_fan": "Fan 2"})
        self.assertEqual(out["fan_names"], {"Fan 2": "Radiator"})  # empty name = back to original
        self.assertEqual(out["cpu_fan"], "Fan 2")
        self.assertIsNone(clean({"cpu_fan": None})["cpu_fan"])

    def test_new_screens_start_on_but_stay_off_once_turned_off(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(json.dumps({"screens": ["hardware", "pc"]}), encoding="utf-8")  # an old file
            store = ConfigStore(path)
            self.assertEqual(store.read()["screens"], ["hardware", "pc", "music", "photos"])
            store.update({"screens": ["hardware", "pc"]})
            self.assertEqual(ConfigStore(path).read()["screens"], ["hardware", "pc"])

    def test_store_persists_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sub" / "config.json"
            store = ConfigStore(path)
            self.assertEqual(store.read(), DEFAULTS)
            store.update({"theme": "light", "rotate": 99})
            self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["theme"], "light")
            again = ConfigStore(path).read()
            self.assertEqual(again["theme"], "light")
            self.assertEqual(again["rotate"], DEFAULTS["rotate"])  # invalid value ignored


class StatusLineTest(unittest.TestCase):
    def test_text(self):
        data = {"model": {"display_name": "Opus"}, "context_window": {"used_percentage": 12.4},
                "rate_limits": {"five_hour": {"used_percentage": 30}, "seven_day": {"used_percentage": 55.6}}}
        self.assertEqual(statusline.status_text(data), "Opus · ctx 12% · 5h 30% · week 56%")
        self.assertEqual(statusline.status_text({}), "Claude")

    def test_save_and_load_limits(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(statusline, "LIMITS_FILE", Path(tmp) / "x" / "limits.json"):
                self.assertIsNone(statusline.load_limits())
                statusline.save_limits({"five_hour": {"used_percentage": 10, "resets_at": 1}})
                saved = statusline.load_limits()
        self.assertEqual(saved["rate_limits"]["five_hour"]["used_percentage"], 10)
        self.assertIn("updated_at", saved)


if __name__ == "__main__":
    unittest.main()


class CodeVersionTest(unittest.TestCase):
    """The page reloads when the "dev" field changes: on every agent start, and in dev
    mode also when a page file changes."""

    def test_changes_with_each_start_only(self):
        with mock.patch.object(dev.time, "time", return_value=1000.0):
            first = dev.DevSource(watch_web=False)
        with mock.patch.object(dev.time, "time", return_value=1000.5):
            second = dev.DevSource(watch_web=False)
        self.assertEqual(first.read(), first.read())
        self.assertNotEqual(first.read(), second.read())  # a restart, even within the same second
        self.assertNotIn("-", first.read())  # page files aren't watched outside dev mode
        self.assertIn("-", dev.DevSource().read())
