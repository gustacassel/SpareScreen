# Changelog

All notable changes to SpareScreen are listed here.
The format follows [Keep a Changelog](https://keepachangelog.com/) and versions follow
[Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- Settings for units: temperatures in °C or °F, and the clock in 24 h or 12 h.
- Night hours can start and end at any hour, not just three presets.
- PCs with more than one graphics card: all of them are read (NVIDIA, and AMD/Intel where
  available), not just the first. The others show on the Hardware screen with usage and
  temperature, and get heat alerts too.
- If a new version stops working in its first minute, or never gets to work, SpareScreen
  puts the previous one back by itself, says so in the window and doesn't offer that
  version again.
- The SpareScreen window's Status tab says when some data can't be read, and which. The
  full error goes to the terminal or the log, once.
- The previous run's log is kept as `sparescreen.log.1`, so the reason for a crash survives
  the restart.

### Changed

- Each data source is read on its own: a slow one no longer delays the others, and readings
  come at a steady pace.
- With no dashboard or SpareScreen window open, the PC is read every 5 seconds instead of
  every second. Opening one goes back to full speed at once.
- Easier on old phones: only the screen in view is drawn, and only the values that changed.
- Each setting is defined in one place (`config.py`); the phone's settings screen builds
  itself from it.
- After an update, the previous file (`<name>.old`) is kept until the new version has run
  and answered for a minute.

### Fixed

- A hung or failing `nvidia-smi` no longer takes the CPU, RAM and everything else on the
  Hardware screen with it.
- Network speed no longer counts VPN, virtual machine, container and loopback traffic
  twice, and doesn't jump when an adapter connects or disconnects.
- The night clock no longer runs off the side of the screen in portrait.

### Security

- Updates can be checked against a minisign (Ed25519) signature of `SHA256SUMS`; it becomes
  mandatory once the project's public key is built in.
- The build and test workflows use actions pinned by commit, and the executables are built
  with packages pinned by version.
- An update must report exactly the version it was offered as, so an old release can't be
  passed off as a new one.

## [0.18.0] - 2026-12-07

### Added

- A QR code in the SpareScreen window's Phone tab: scan it with the phone's camera and the
  dashboard opens and pairs by itself, without typing the code (still there as a fallback).
  It only shows with Wi-Fi on. Thanks to @BlueScuriattolo.

## [0.17.0] - 2026-11-02

### Changed

- The AI screen gives the room to the tools in use (a session open, or tokens today): one
  used only earlier this week shrinks to a line under the cards, and one not used all week
  isn't shown. Before, an installed but unused Codex or Gemini CLI took as much space as
  the Claude Code you were using.
- Gemini CLI only counts as installed when it has chats: since it stopped serving personal
  Google accounts, a sign-in that failed left its folders behind and an empty card.

### Fixed

- On a short screen (a browser's own bars on a small phone, before going full screen) the
  Hardware cards' temperatures ran over the card titles. Tried on a Galaxy J5 Prime
  (Samsung Internet 7.2), where every screen now shows right.

### Security

- A website open in a browser on the PC could read the dashboard's data, the pairing code
  and the photos, and change settings, by pointing a name of its own at 127.0.0.1 (DNS
  rebinding): requests from this PC were trusted without checking the name they were sent
  to. This PC is now trusted only when it asks for itself as `localhost` (the PC's own
  browser and phones on USB still need no code).
- The SpareScreen window needs a key that only SpareScreen's own launcher knows (tray icon,
  or the address printed in the terminal). A phone on USB reaches the PC as `localhost`
  too, so any app on it could otherwise press the window's buttons (for example point the
  photo folder at Documents and download the pictures).
- The pairing code changes after each pairing and after each lockout, and lockouts grow
  (1, 2, 4... minutes, up to an hour): guessing it over the network stays out of reach.
  The dashboard's settings on the PC no longer show the code (the SpareScreen window does).
- SpareScreen's pages can no longer be shown inside another website's frame
  (clickjacking), and replies no longer name the Python version.
- A malformed request could make the agent read without end before any pairing; stalled
  connections are now dropped after a minute.
- Other websites can no longer read `/whoami`, which let them notice SpareScreen.

## [0.16.1] - 2026-10-28

### Fixed

- The Linux executable didn't start on Ubuntu 22.04, Debian 12 and other systems older than
  Ubuntu 24.04 (it needed glibc 2.38). It's now built on Debian 11 and runs on Ubuntu 20.04,
  Debian 11 and newer (tried on Ubuntu 20.04, 22.04, 24.04, Debian 12 and Fedora 41).
- The update check failed on Fedora (and likely openSUSE and macOS) with a certificate
  error: the executable looked for the trusted certificates where Ubuntu keeps them. It now
  uses the system's own list.

## [0.16.0] - 2026-10-26

### Fixed

- After an update (or any restart of SpareScreen) the page on the phone reloads itself, so
  new screens and buttons show up without a manual refresh. A page that was opened before
  0.12 still needs one reload by hand (or one more restart).

## [0.15.0] - 2026-10-26

### Added

- A Photos screen: the photos in a folder you pick in the SpareScreen window (new
  **Display** tab), subfolders included, one at a time in random order with a fade. New
  photos show up by themselves; each stays 5 s to 1 min (phone settings). Only paired
  devices get them, by id, and big photos are made screen-sized and turned upright on the
  PC (with Pillow).
- A message that scrolls along the bottom of every screen, written in the same tab.

## [0.14.0] - 2026-10-26

### Added

- Previous, play/pause and next buttons on the Music screen, sent to the player on the PC
  (Windows media session, MPRIS on Linux, `media-control` or `nowplaying-cli` on macOS).
  Only the ones the player accepts are active, only paired devices can press them, and a
  press doesn't change screens. They work in `--demo` too.
- Small charts of the last 5 minutes: CPU, GPU and RAM usage faintly behind their cards,
  the CPU and GPU temperatures next to their numbers, and the network speed (download and
  upload) on the PC screen. The PC keeps the history, so a page that was just opened
  starts with the whole chart.

## [0.13.0] - 2026-10-25

### Added

- Gemini CLI on the AI screen: tokens today and this week per model, and the sessions of
  the last 12 hours (working or idle, with the "session finished" alert), read from its
  chat files in `~/.gemini`. Gemini CLI doesn't save its limits, so there are none to show.
  With three tools the AI screen uses a tighter layout so all of them fit.
- When the PC goes to sleep, the phone shows a dim "The PC is asleep" clock instead of
  "Disconnected", and over USB its screen rests right away (with *Phone screen (USB)* on
  Dim or Off). Windows, and Linux with `gdbus` (systemd-logind); macOS still shows
  "Disconnected".

### Fixed

- After the PC woke up, the page could keep waiting on a connection that had silently
  died. It now opens a new one when nothing has come through for 45 seconds (the agent
  sends a ping every 15 seconds when there's no new data).

## [0.12.0] - 2026-10-25

### Added

- Updates from the SpareScreen window: it checks GitHub for a new release (a minute after
  starting, then every 6 hours; "Check for updates" turns it off) and shows it at the top.
  The downloaded executable updates itself with one click: the new file is checked against
  the release's checksums and test-run before it replaces the old one, then SpareScreen
  restarts and the window and the phone's page reload by themselves. From source it says
  to `git pull`.
- Every release now carries a `SHA256SUMS` file for its executables.

## [0.11.0] - 2026-10-25

### Added

- Game art, icons and names beyond Steam: Xbox / Game Pass (splash screen, logo and name
  from the game's MicrosoftGame.config), GOG (the game's own .ico and name), Epic (display
  name from the launcher's manifests), and the window icon for "your games".

### Changed

- The "Disconnected" screen is redone: truly centered on any screen (it could end up in a
  corner on larger phones), black, with a big clock so it stays useful while waiting.
- Under the hood: the dashboard script is split into one file per part (`web/app/`), and
  game detection moved into its own module (`games.py`).
- The Python code is fully typed and checked with mypy in CI (Windows, Linux and macOS
  code paths); shared data shapes in `sparescreen/shapes.py`.

### Fixed

- The SpareScreen window failed in `--demo` mode (its Games tab needed things the demo
  didn't have).

## [0.10.0] - 2026-10-25

### Added

- Credits in the README: every project SpareScreen uses or talks to, with links and licenses.
- Heat alerts: temperatures turn yellow and red relative to each part's own limit (NVIDIA
  through `nvidia-smi`, Intel's TjMax, NVMe warning temperature, Linux hwmon "high", a
  table by family for AMD CPUs), and a part that stays in the red for 30 s raises an alert
  with a chime (setting: Heat alerts).
- Phone screen over USB (setting, off by default): while the PC is locked, or at night
  with night mode on, dim the phone's real brightness or turn its screen off, and put it
  back afterwards (also when SpareScreen closes).

### Changed

- `--demo` keeps its own settings and paired devices (`~/.sparescreen/demo`) instead of
  changing yours.
- The version lives only in `sparescreen/__init__.py`; `packaging/bump.py` starts a release.

## [0.9.0] - 2026-10-25

### Added

- Your games: mark any running program as a game in the SpareScreen window ("It's a
  game"), for games installed outside the store folders, emulators, Minecraft Java...
  And "Not a game" for anything taken for a game by mistake.
- Automatic game detection where FPS is set up (Windows): the full-screen app in front
  counts as a game when PresentMon sees it drawing steadily for a few seconds. It stays
  a game while it runs (also in the background) and shows its window's icon (e.g.
  Minecraft's block instead of Java's cup).

### Changed

- The SpareScreen window has tabs (Phone, Games, Status) instead of one long page, with a
  dot on a tab that needs attention; it jumps to Phone when a device asks to pair.

### Fixed

- Game FPS never showed: PresentMon only writes frame rows to a file (to a pipe it writes
  the header and stops), and `--no_track_display` made it write nothing. It now records
  2-second stretches to a file, read as each one ends (FPS updates every ~2 s).
- Some program names came out with garbage after them (e.g. "NVIDIA App"), from reading
  the .exe description past its end.

## [0.8.0] - 2026-10-25

### Added

- Game FPS on Windows: current FPS, 1% low and frame time over the game art. Turned on
  from the SpareScreen window, which downloads Intel's PresentMon (pinned version,
  checksum verified) and asks Windows once to add the user to "Performance Log Users";
  SpareScreen then runs PresentMon only while a game is open.

## [0.7.0] - 2026-10-25

### Added

- "Disconnected" screen: after 30 seconds without data the dashboard says so (with the
  time of the last data) instead of showing old numbers; it goes away when data returns.
- The PC's name instead of its IP: opened by IP, the page tests the PC's names from the
  phone (`name.local` over mDNS, `name` through the router) and moves to the first that
  works, keeping the pairing, so it survives the router changing the PC's IP. The
  SpareScreen window shows the address that worked.

### Fixed

- Quitting SpareScreen from the tray also closes the SpareScreen window.
- The app icon (the .exe, the tray and the iPhone home screen) was drawn wrong: the dark
  tile showed up small in a corner. Icons are now rendered from the logo by
  `packaging/make_icons.py`, with a multi-size .ico for Windows.

## [0.6.0] - 2026-10-25

### Added

- The SpareScreen window on the PC: phone address and pairing code (big, when a new
  device asks to pair), connected devices (USB phones with battery, the paired Wi-Fi
  device, open dashboards) and checks with fixes: install or open LibreHardwareMonitor
  (turning on its web server), install adb, GPU, Wi-Fi, AI tools, now playing. Opens as an
  app window (Edge/Chrome) when SpareScreen starts and from the tray icon.

### Changed

- One paired Wi-Fi device at a time: pairing a new one disconnects the previous one.
- LibreHardwareMonitor's port is read from its settings instead of assuming 8085.

### Security

- Requests sent by other websites through the PC's browser (POSTs with a foreign
  Origin) and pages reached under another hostname (DNS rebinding) are refused.

## [0.5.1] - 2026-10-24

### Changed

- Game screen: the GPU card shows the fan speed; without store art, the game's icon
  fills the art area (icons are now extracted at 256 px).
- Without LibreHardwareMonitor on Windows, the CPU cards say what to do instead of
  "no temperature sensor": open it, or turn on its web server when it's open.

### Fixed

- Game art with newer Steam versions, which keep the library images in hashed folders.

## [0.5.0] - 2026-10-24

### Added

- Tray icon: double-clicking the Windows executable runs SpareScreen in the background
  with an icon next to the clock (open the dashboard, phone address and pairing code,
  Start with Windows, Quit) instead of a console window that had to stay open. Also in
  `--background` mode (autostart); on Linux/macOS when `pystray` is installed.

### Changed

- The PC screen no longer repeats the game and now playing while they have their own
  screens (game mode on, Music screen on).
- Bigger player name and icon on the Music screen.
- Top apps shows 6 programs instead of 4.
- `--demo` has an album cover and game art (original drawings), and its game comes and
  goes so game mode can be seen.
- Devices set to reduce motion get no animations.

### Fixed

- Starting at login with the Windows executable no longer leaves a console window open.

## [0.4.0] - 2026-10-24

### Added

- Music screen: album cover, title, artist, album, the player and its icon, and the
  progress. It joins the rotation only while something plays. Covers come from the PC
  (Windows media controls, local MPRIS art on Linux, `media-control` on macOS), never
  from the internet.
- Game mode (on by default, in the settings): while a game runs, only a Game screen shows,
  with the game's art (Steam's own library cache), its icon (Windows), the play time and
  GPU/CPU usage, temperature, clock and power, VRAM and RAM.
- Screens added in a new version start on, even with an older saved config.

## [0.3.0] - 2026-10-24

### Added

- Downloadable executables for Windows, Linux and macOS (Apple Silicon), built with
  PyInstaller and attached to every release. No Python needed.
- Start with the PC: `--autostart on|off|status` (Windows Run entry, Linux XDG autostart,
  macOS LaunchAgent; no admin rights) and `--background` (no window, output to
  `~/.sparescreen/sparescreen.log`).
- Settings opened on the PC show the phone address, the pairing code and the version.
- Now playing on the PC screen: title, artist, player and progress from the system's media
  session (Windows media controls, MPRIS on Linux, `media-control`/`nowplaying-cli` on macOS).
- Burn-in protection (the page shifts a few pixels every minute, on by default) and night
  mode (dim, or a wandering clock only, during chosen hours; a tap wakes the dashboard).
- The status line can wrap an existing one: `sparescreen-statusline -- your command`
  (or `SPARESCREEN_STATUSLINE_CMD`), keeping its output while still capturing the limits.
- "In focus" on Linux (X11 via xdotool/xprop, Sway, Hyprland) and macOS (`lsappinfo`).
- CPU temperature on macOS when `smctemp`, `macmon` or `osx-cpu-temp` is installed.
- `--version`, and `sparescreen statusline` as a subcommand (used by the executables).

### Changed

- The command line moved to `sparescreen/cli.py` so it can be bundled; `python -m sparescreen`
  and the `sparescreen` command work as before.
- A busy port now gives a clear message (SpareScreen may already be running).
- Desktops without a battery no longer show a "100%" phone battery.

## [0.2.0] - 2026-10-24

### Added

- Pairing: devices on the network type a 6-digit code once before they get any data or
  can change settings. The PC itself and phones on USB are trusted. New options
  `--no-pairing` and `--reset-pairing`.
- AI screen (formerly "Claude"): one card per AI coding tool installed on the PC.
  Codex CLI support: sessions, tokens and its 5-hour and weekly usage limits, read from
  `~/.codex/sessions`. Saved settings that used the old `claude` screen name keep working.
- Claude Code limits without the terminal: *Settings > Check Claude limits* runs a tiny
  headless `claude -p` request every 10 minutes while Claude Code is in use and reads the
  `rate_limit_event` it reports. Works with the desktop app and IDEs. Off by default.
- Model-specific weekly limits (e.g. "Week · Opus") are shown when Claude Code reports them.
- Phone battery in the top bar: level and temperature over USB (via `adb`), level only over
  Wi-Fi. Turns yellow from 38 °C; from 42 °C or an Android "overheat" report it turns red
  and shows a "Phone battery is hot" alert.

### Changed

- "Fable · week" became "This week" tokens per model, for every tool.

## [0.1.0] - 2026-10-24

First public version.

### Added

- Python agent for Windows, Linux and macOS that serves a dashboard page to any device
  with a browser, over Wi-Fi or USB (`adb reverse`, Android).
- **Hardware screen:** CPU and GPU usage, temperature, power and clock, per-core load,
  VRAM, RAM and swap.
- **Claude screen:** Claude Code 5-hour and weekly limits (through a status line
  command), tokens today, Fable tokens this week, open sessions and an alert with a
  chime when a session finishes.
- **PC screen:** running game, app in focus, top apps, fans, network, disk space and
  drive temperatures.
- GPUs: NVIDIA via `nvidia-smi`; NVIDIA, AMD and Intel via LibreHardwareMonitor on
  Windows; AMD via `amdgpu` on Linux.
- Settings screen on the phone (theme, screens, rotation, alerts, sound, fan names,
  fan on the CPU card), saved on the PC in `~/.sparescreen/config.json`.
- Six themes: Graphite, OLED, Terracotta, Neon, Terminal and Light.
- Works on old browsers (Chrome 49 / iOS 10 and newer).
- `--demo` mode with made-up data, and `--dev` mode that restarts the agent and reloads
  the page while developing.
- Tests (standard library `unittest`) running on GitHub Actions on Windows, Linux and macOS.

[0.18.0]: https://github.com/gustacassel/SpareScreen/releases/tag/v0.18.0
[0.17.0]: https://github.com/gustacassel/SpareScreen/releases/tag/v0.17.0
[0.16.1]: https://github.com/gustacassel/SpareScreen/releases/tag/v0.16.1
[0.16.0]: https://github.com/gustacassel/SpareScreen/releases/tag/v0.16.0
[0.15.0]: https://github.com/gustacassel/SpareScreen/releases/tag/v0.15.0
[0.14.0]: https://github.com/gustacassel/SpareScreen/releases/tag/v0.14.0
[0.13.0]: https://github.com/gustacassel/SpareScreen/releases/tag/v0.13.0
[0.12.0]: https://github.com/gustacassel/SpareScreen/releases/tag/v0.12.0
[0.11.0]: https://github.com/gustacassel/SpareScreen/releases/tag/v0.11.0
[0.10.0]: https://github.com/gustacassel/SpareScreen/releases/tag/v0.10.0
[0.9.0]: https://github.com/gustacassel/SpareScreen/releases/tag/v0.9.0
[0.8.0]: https://github.com/gustacassel/SpareScreen/releases/tag/v0.8.0
[0.7.0]: https://github.com/gustacassel/SpareScreen/releases/tag/v0.7.0
[0.6.0]: https://github.com/gustacassel/SpareScreen/releases/tag/v0.6.0
[0.5.1]: https://github.com/gustacassel/SpareScreen/releases/tag/v0.5.1
[0.5.0]: https://github.com/gustacassel/SpareScreen/releases/tag/v0.5.0
[0.4.0]: https://github.com/gustacassel/SpareScreen/releases/tag/v0.4.0
[0.3.0]: https://github.com/gustacassel/SpareScreen/releases/tag/v0.3.0
[0.2.0]: https://github.com/gustacassel/SpareScreen/releases/tag/v0.2.0
[0.1.0]: https://github.com/gustacassel/SpareScreen/releases/tag/v0.1.0
