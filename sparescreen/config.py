"""Page preferences, saved on the PC in ~/.sparescreen/config.json.

SETTINGS below is the only place where a setting is defined: its values, its texts and
its default. It drives both what the agent accepts (`clean`) and the settings screen on
the phone, which builds itself from it (web/app/09-settings.js).

The settings screen sends changes via POST /config; the agent validates, saves and sends
the config back along with the data (`config` field). The answer to that POST also carries
the definitions (`schema`): the page asks for them once, with an empty change, instead of
getting them again every second.
"""

from __future__ import annotations

import json
import os
import re
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .shapes import Json


@dataclass(frozen=True)
class Setting:
    """One row of the settings screen. `kind` says what it holds and which control it gets:

    "choice"     one of `options`, each (value, label); a theme also has its two sample colors
    "list"       one or more of `options`, kept in their order
    "hours"      "start-end", full hours in the phone's local time ("23-7")
    "fan"        the original name of a fan, or None
    "fan_names"  {original name: the user's name for it}
    """

    key: str
    kind: str
    default: Any
    label: str
    options: tuple[tuple[Any, ...], ...] = ()
    note: str = ""  # small text under the label


ON_OFF = ((True, "On"), (False, "Off"))

SETTINGS = (  # in the order the settings screen shows them
    Setting("theme", "choice", "graphite", "Theme", (  # colors: card background, accent
        ("graphite", "Graphite", "#151a20", "#4fa3ff"),
        ("oled", "OLED", "#000000", "#4fa3ff"),
        ("terracotta", "Terracotta", "#27211b", "#d97757"),
        ("neon", "Neon", "#190a3a", "#00f5d4"),
        ("terminal", "Terminal", "#04110a", "#39ff7a"),
        ("light", "Light", "#ffffff", "#2f80ed"))),
    # The game screen isn't here: it only shows in game mode.
    Setting("screens", "list", ["hardware", "ai", "pc", "music", "photos"], "Screens", (
        ("hardware", "Hardware"), ("ai", "AI"), ("pc", "PC"), ("music", "Music"), ("photos", "Photos"))),
    Setting("rotate", "choice", 20, "Switch screens", (  # seconds; 0 = does not switch by itself
        (0, "Off"), (10, "10 s"), (20, "20 s"), (30, "30 s"), (60, "1 min"))),
    Setting("photo_seconds", "choice", 10, "Each photo", (
        (5, "5 s"), (10, "10 s"), (20, "20 s"), (30, "30 s"), (60, "1 min"))),
    # Only how the page writes them: the agent always sends Celsius and epoch times.
    Setting("temp_unit", "choice", "c", "Temperature", (("c", "°C"), ("f", "°F"))),
    Setting("clock", "choice", "24h", "Clock", (("24h", "24 h"), ("12h", "12 h"))),
    Setting("notify", "choice", True, "Claude alerts", ON_OFF),
    Setting("sound", "choice", True, "Alert sound", ON_OFF),
    # Headless check of Claude Code limits, for desktop/IDE users (spends a tiny bit of quota).
    Setting("claude_limits", "choice", False, "Check Claude limits", (
        (False, "Off"), (True, "Every 10 min while in use"))),
    # Alert when the CPU, a GPU or a drive stays near its limit.
    Setting("heat_alerts", "choice", True, "Heat alerts", ON_OFF),
    # While a game runs, show only the game screen.
    Setting("game_mode", "choice", True, "Game mode", ON_OFF),
    # Shift the content a few pixels every minute (protects OLED screens).
    Setting("burn_in", "choice", True, "Burn-in protection", ON_OFF),
    # What the page shows during the night hours.
    Setting("night_mode", "choice", "off", "Night mode", (("off", "Off"), ("dim", "Dim"), ("clock", "Clock only"))),
    Setting("night_hours", "hours", "23-7", "Night hours"),
    # What to do with a USB phone's real screen (see screen.py).
    Setting("usb_screen", "choice", "keep", "Phone screen (USB)", (("keep", "Keep"), ("dim", "Dim"), ("off", "Off")),
            note="PC locked or night"),
    Setting("fan_names", "fan_names", {}, "Fan names"),  # e.g. "Fan 2" -> "Radiator"
    # The user's choice, none by default: each motherboard plugs the cooler into a different header.
    Setting("cpu_fan", "fan", None, "Fan on CPU card"),
    # Ask GitHub now and then for a newer release (see update.py).
    Setting("update_check", "choice", True, "Check for updates", ON_OFF),
)

# What the page needs to build the settings screen (the values themselves are in the config).
SCHEMA: list[Json] = [{"key": s.key, "kind": s.kind, "label": s.label, "options": s.options, "note": s.note}
                      for s in SETTINGS]

SCREENS = tuple(option[0] for s in SETTINGS if s.key == "screens" for option in s.options)
BANNER_MAX = 200  # characters of the scrolling message

DEFAULTS: Json = {s.key: s.default for s in SETTINGS}
DEFAULTS["banner"] = ""  # the scrolling message at the bottom; written in the PC window only

CONFIG_FILE = Path.home() / ".sparescreen" / "config.json"
MAX_GAMES = 100


def clean_games(saved: object) -> Json:
    """The user's own game lists, kept on the PC only (they hold paths with the user name):
    "my_games" [{"exe", "name"}] counts as games, "not_games" [exe] never does."""
    def exe(value: object) -> str | None:
        return value.strip()[:400] if isinstance(value, str) and value.strip() else None

    mine: list[Json] = []
    for game in (saved.get("my_games") if isinstance(saved, dict) else None) or []:
        if isinstance(game, dict) and exe(game.get("exe")):
            name = game["name"] if isinstance(game.get("name"), str) else ""
            mine.append({"exe": exe(game["exe"]), "name": name.strip()[:60]})
    others = [exe(path) for path in (saved.get("not_games") if isinstance(saved, dict) else None) or []]
    return {"my_games": mine[:MAX_GAMES], "not_games": [p for p in others if p][:MAX_GAMES]}


def _valid(setting: Setting, value: Any) -> Any:
    """The value as it should be kept; ValueError if it isn't one this setting takes."""
    if setting.kind == "choice":
        for option in setting.options:
            # True == 1 and False == 0 in Python, but "rotate": false is not "never".
            if option[0] == value and isinstance(option[0], bool) == isinstance(value, bool):
                return option[0]
    elif setting.kind == "list" and isinstance(value, list):
        wanted = ["ai" if v == "claude" else v for v in value]  # the "claude" screen was renamed to "ai"
        chosen = [option[0] for option in setting.options if option[0] in wanted]
        if chosen:  # at least one
            return chosen
    elif setting.kind == "hours" and isinstance(value, str):
        match = re.fullmatch(r"([0-9]{1,2})-([0-9]{1,2})", value)
        if match and int(match[1]) < 24 and int(match[2]) < 24:
            return f"{int(match[1])}-{int(match[2])}"
    elif setting.kind == "fan" and (value is None or isinstance(value, str)):
        return value[:20] if value else None
    elif setting.kind == "fan_names" and isinstance(value, dict):  # empty name = back to the original name
        return {str(fan)[:20]: name.strip()[:16]
                for fan, name in value.items() if isinstance(name, str) and name.strip()}
    raise ValueError(setting.key)


def clean(data: object) -> Json:
    """Keeps only valid keys and values; the rest is ignored."""
    if not isinstance(data, dict):
        return {}
    out: Json = {}
    for setting in SETTINGS:
        if setting.key in data:
            try:
                out[setting.key] = _valid(setting, data[setting.key])
            except ValueError:
                pass
    return out


class ConfigStore:
    """Also works as a data source: the page gets the config on every reading."""

    name = "config"

    def __init__(self, path: Path = CONFIG_FILE) -> None:
        self.path = path
        self._lock = threading.Lock()
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            saved = {}
        self._config = {**DEFAULTS, **clean(saved)}
        self._games = clean_games(saved)
        # The photo folder stays on the PC (a path, with the user name in it): it's not part
        # of the config the page gets, and only the PC window changes it, like the banner.
        folder = saved.get("photos_dir") if isinstance(saved, dict) else None
        self._photos_dir: str | None = folder if isinstance(folder, str) and folder else None
        banner = saved.get("banner") if isinstance(saved, dict) else None
        if isinstance(banner, str):
            self._config["banner"] = banner[:BANNER_MAX]
        # Screens added in a newer version start on: anything the saved file has never
        # seen joins the list (files from before this existed knew the first three).
        known = saved.get("screens_known") if isinstance(saved, dict) else None
        if not isinstance(known, list):
            known = ["hardware", "ai", "claude", "pc"]
        self._config["screens"] = [s for s in SCREENS if s in self._config["screens"] or s not in known]

    def read(self) -> Json:
        with self._lock:
            return dict(self._config)

    def games(self) -> Json:
        with self._lock:
            return {"my_games": [dict(g) for g in self._games["my_games"]],
                    "not_games": list(self._games["not_games"])}

    def set_games(self, my_games: list[Json] | None = None, not_games: list[str] | None = None) -> None:
        """Changed from the PC window only (POST /config ignores these lists)."""
        with self._lock:
            self._games = clean_games({"my_games": self._games["my_games"] if my_games is None else my_games,
                                       "not_games": self._games["not_games"] if not_games is None else not_games})
            self._save()

    def photos_dir(self) -> str | None:
        with self._lock:
            return self._photos_dir

    def set_photos_dir(self, folder: str | None) -> None:
        """From the PC window only (POST /config ignores it)."""
        with self._lock:
            self._photos_dir = folder or None
            self._save()

    def set_banner(self, text: str) -> None:
        """From the PC window only (POST /config ignores it)."""
        with self._lock:
            self._config["banner"] = " ".join(text.split())[:BANNER_MAX]
            self._save()

    def update(self, changes: object) -> Json:
        """Applies the valid changes; answers with the config and what each setting takes."""
        valid = clean(changes)
        with self._lock:
            if valid:  # the page also asks with no changes, just to get the schema
                self._config.update(valid)
                self._save()
            return dict(self._config, schema=SCHEMA)

    def _save(self) -> None:
        """Writes the file; call it holding the lock."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        saved = dict(self._config, screens_known=list(SCREENS), photos_dir=self._photos_dir, **self._games)
        tmp.write_text(json.dumps(saved, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)
