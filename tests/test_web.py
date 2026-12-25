"""Guards for the page: old-browser rules, element ids used by the script, settings, units, valid images."""

import datetime
import json
import re
import shutil
import subprocess
import unittest
import xml.dom.minidom
from pathlib import Path

from sparescreen import screen
from sparescreen.config import SCREENS, SETTINGS
from sparescreen.server import APP_DIR, app_js

WEB = Path(__file__).parent.parent / "sparescreen" / "web"


def _without_comments(code):
    code = re.sub(r"/\*.*?\*/", "", code, flags=re.S)
    return re.sub(r"(^|[^:\\])//.*", r"\1", code)


class OldBrowserRulesTest(unittest.TestCase):
    """The page must run on old phones (Chrome 49 / iOS 10): no modern syntax."""

    def test_javascript(self):
        code = _without_comments(app_js() + (WEB / "panel.js").read_text(encoding="utf-8"))
        forbidden = {
            "arrow function": r"=>",
            "template literal": r"`",
            "let/const": r"(^|[;{(\s])(let|const)\s",
            "optional chaining": r"\?\.[\w(\[]",
            "nullish coalescing": r"\?\?",
            "class syntax": r"(^|\s)class\s+\w+\s*[{e]",
            "async/await": r"\basync\s+function|\bawait\s",
        }
        for rule, pattern in forbidden.items():
            match = re.search(pattern, code, flags=re.M)
            self.assertIsNone(match, f"{rule} found: {match and match.group(0)!r}")

    def test_css(self):
        css = _without_comments((WEB / "style.css").read_text(encoding="utf-8"))
        for rule, pattern in {
            "flexbox/grid gap": r"(^|[;{\s])gap\s*:",
            "inset": r"(^|[;{\s])inset\s*:",
            "aspect-ratio": r"aspect-ratio\s*:",
            "CSS grid": r"display\s*:\s*grid",
        }.items():
            match = re.search(pattern, css, flags=re.M)
            self.assertIsNone(match, f"{rule} found: {match and match.group(0)!r}")


class ElementIdsTest(unittest.TestCase):
    def test_every_id_used_by_the_script_exists(self):
        html = (WEB / "app.html").read_text(encoding="utf-8")
        js = app_js()
        ids = set(re.findall(r'id="([\w-]+)"', html))
        used = set(re.findall(r'\$\("([\w-]+)"\)', js))
        self.assertTrue(used)
        self.assertEqual(used - ids, set())


class SettingsTest(unittest.TestCase):
    """The settings are defined in config.py only; the page must know what to do with them."""

    def test_every_kind_has_a_control(self):
        js = (APP_DIR / "09-settings.js").read_text(encoding="utf-8")
        controls = js[js.index("var CONTROLS = {"):js.index("var AFTER_CHANGE")]
        for kind in {s.kind for s in SETTINGS}:
            self.assertRegex(controls, rf"(?m)^    {kind}: ")

    def test_screens_and_themes_exist_in_the_page(self):
        html = (WEB / "app.html").read_text(encoding="utf-8")
        self.assertEqual(set(re.findall(r'data-name="(\w+)"', html)), set(SCREENS) | {"game"})
        css = (WEB / "style.css").read_text(encoding="utf-8")
        themes = {option[0] for s in SETTINGS if s.key == "theme" for option in s.options}
        self.assertEqual(set(re.findall(r'^html\[data-theme="(\w+)"\] \{', css, flags=re.M)) | {"graphite"}, themes)

    def test_temperatures_follow_the_unit(self):
        # Written with degrees() or tempUnit(), never with a fixed unit.
        for path in APP_DIR.glob("*.js"):
            if path.name != "00-core.js":
                self.assertNotRegex(_without_comments(path.read_text(encoding="utf-8")), "°[CF]", path.name)


@unittest.skipUnless(shutil.which("node"), "needs Node.js")
class FormatsTest(unittest.TestCase):
    """Runs the page's own functions, with just enough around them to load."""

    def run_js(self, code):
        files = "".join((APP_DIR / name).read_text(encoding="utf-8") for name in ("00-core.js", "03-night.js"))
        script = ('var location = { search: "" }, cfg = {};\n' + files +
                  "\nprocess.stdout.write(JSON.stringify((function () {" + code + "})())); process.exit(0);")
        out = subprocess.run(["node", "-"], input=script.encode(), stdout=subprocess.PIPE, check=True, timeout=30)
        return json.loads(out.stdout)

    def test_temperatures(self):
        code = "return ['c', 'f'].map(function (u) { cfg.temp_unit = u; return [0, 37.4, 95, null].map(degrees); });"
        self.assertEqual(self.run_js(code), [["0°C", "37°C", "95°C", ""], ["32°F", "99°F", "203°F", ""]])

    def test_times(self):
        code = ("return ['24h', '12h'].map(function (c) { cfg.clock = c;"
                " return [timeText(0, 5), timeText(9, 0), timeText(12, 30), timeText(23, 59)]; });")
        self.assertEqual(self.run_js(code), [["00:05", "09:00", "12:30", "23:59"],
                                             ["12:05 AM", "9:00 AM", "12:30 PM", "11:59 PM"]])

    def test_night_hours_are_the_same_as_the_agents(self):
        ranges = ["23-7", "0-8", "13-15", "8-8", "0-0", "22-0"]
        code = ("return " + json.dumps(ranges) + ".map(function (r) { cfg.night_hours = r; var on = [];"
                " for (var h = 0; h < 24; h++) on.push(isNightTime({ getHours: function () { return h; } })); return on; });")
        day = [datetime.datetime(2026, 1, 1, hour) for hour in range(24)]
        self.assertEqual(self.run_js(code), [[screen.in_night_hours(r, now) for now in day] for r in ranges])


class ImagesTest(unittest.TestCase):
    def test_svgs_are_valid_xml(self):
        # A broken SVG (e.g. "--" inside a comment) just shows as a broken image.
        svgs = list(WEB.glob("*.svg"))
        self.assertTrue(svgs)
        for svg in svgs:
            xml.dom.minidom.parse(str(svg))


if __name__ == "__main__":
    unittest.main()
