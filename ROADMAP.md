# SpareScreen roadmap

Use an old phone (or any device with a browser), connected to the computer over USB or
Wi-Fi, as a programmable side display: Claude Code usage, CPU/GPU usage and
temperature, photos, scrolling text, a clock, and so on.

**Goals:** run on any OS (Windows, Linux, macOS), be free and open source, work with
any phone or device, and be **generic**: nothing tied to the developer's own PC or
phone (see the guideline in [CLAUDE.md](CLAUDE.md)).

## Prior art (researched on 2026-10-24)

| Project | What it does | Why it doesn't cover everything |
|---|---|---|
| Remote System Monitor (Trigone) | Android app + PC server showing sensors over Wi-Fi | Windows-only server, closed source, ads; hardware only |
| AIDA64 RemoteSensor / Remote Panel | AIDA64 serves a sensor page; the phone opens it in a browser or an app over ADB | Paid, Windows only, hardware only |
| HWMonitor PRO (CPUID) | Monitors machines over the network, including on Android | Paid, hardware focused |
| zvocrljen/HWMonitor (GitHub) | Android app + PC service using OpenHardwareMonitor, USB or Wi-Fi | Windows only, hardware only |
| turing-smart-screen-python | Themed system monitor for cheap USB screens (Turing/XuanFang) | Cross-platform, but for specific hardware, not phones. Good theme reference |
| Clawdmeter, ClaudeGauge, TokenMonitor | Show Claude Code usage on ESP32 boards with a screen | Require buying/building hardware |
| Dashkiosk, kiFOSSk, Fully Kiosk | Full-screen (kiosk) browsers for Android | Only display a page; collect nothing from the PC |
| spacedesk, Duet, linux-second-screen | Phone as a second monitor (desktop extension) | Different idea: mirrors/extends the desktop, not a widget dashboard |

**Conclusion:** the pieces exist separately, but there was no open, cross-platform tool
combining generic widgets (hardware + Claude + photos + text) on an old phone, over USB
and with no mandatory app. That's this project's niche.

## Architecture

```
 PC (Windows/Linux/macOS)                         Old phone / any browser
 ┌──────────────────────────────┐                 ┌─────────────────────┐
 │ agent                         │  HTTP +         │ full-screen browser │
 │  ├─ data sources              │  Server-Sent    │ (or a tiny kiosk    │
 │  │   hardware, claude, apps   │  Events         │ app later)          │
 │  ├─ config (~/.sparescreen)   │ ──────────────► │                     │
 │  └─ web server + page         │  USB: adb       │ renders the screens │
 │                               │  reverse        │                     │
 │                               │  Wi-Fi: IP:port │                     │
 └──────────────────────────────┘                 └─────────────────────┘
```

- **Agent on the PC:** collects data and serves the page. Pushes updates through
  Server-Sent Events (PC → phone only, no extra dependency); settings changes go back
  with a simple POST.
- **Phone:** no app needed. It just opens the page in the browser.
  - **USB:** the agent runs `adb reverse tcp:PORT tcp:PORT` and the phone opens
    `http://localhost:PORT`. Works the same on all three OSes, no root. Bonus:
    `localhost` is a secure context, so the Wake Lock API works on newer browsers.
  - **Wi-Fi:** open `http://PC-IP:PORT`. To keep the screen on, use the phone's
    "Stay awake" developer option while charging.

## Old devices

- Minimum target for the page: Chrome 49 / iOS 10 (browsers from ~2016 onward).
- Current test device: Galaxy J5 Prime (Android 8.0, browser older than Chrome 84: no
  flexbox `gap`, no Wake Lock). It's a test device, not the target.
- Consequence: conservative HTML/CSS/JS and testing in portrait and landscape.

## Done so far

- Agent serving the page; CPU/RAM and clock; Wi-Fi.
- Automatic USB with `adb reverse` (detects the phone, sets it up, opens the page).
  Built, but not yet tested on a real phone (needs a micro-USB data cable).
- Three screens that rotate on their own or with a tap: Hardware, Claude, PC.
- Temperatures: NVIDIA via `nvidia-smi`; CPU, fans, drives and AMD/Intel GPUs via
  LibreHardwareMonitor on Windows; hwmon and `amdgpu` on Linux.
- Claude Code: 5-hour and weekly limits through the status line (terminal sessions
  only), tokens today and this week, open sessions, alert when a session finishes.
- Component names, icons, 6 themes (long press switches), settings screen saved on the PC.
- PC screen: running game, app in focus, top apps, fans, network and disks.
- User-defined fan names and CPU-card fan, CPU/GPU clocks, per-core grid.
- `--dev` mode: restarts the agent and reloads the page, without leaving full screen.
- MIT license, public repository, everything in English.
- Pairing: a 6-digit code for new devices on the network; the PC and USB are trusted.
- AI screen: one card per installed tool (Claude Code, Codex), with limits, tokens and
  sessions; Codex limits come straight from its session files.
- Claude Code limits for desktop/IDE users: optional headless check (`claude -p`) every
  10 minutes while Claude Code is in use.
- Phone battery level and temperature in the top bar, with a "battery is hot" alert
  (temperature over USB only).
- Updates: "new version available" in the PC window and one-click update of the executable
  (checksums, test run, swap, restart). Tested end to end on Windows only.

## Gaps, by priority

1. ✅ **Local network security.** Devices must pair with a 6-digit code before they
   get any data or can change settings (done after 0.1.0).
2. ✅ **Install for non-programmers.** Executables per OS on every release and
   `--autostart`. Still to do: code signing, so Windows/macOS stop warning.
   - Today the browser (Edge/Chrome download protection) and then Windows SmartScreen
     warn about the .exe ("not commonly downloaded", several clicks on *Keep*) because it
     is unsigned and every release is a brand-new file with no reputation.
   - Free or cheap options: [SignPath Foundation](https://signpath.org/) (free code
     signing for open source, works from GitHub Actions); Azure Trusted Signing (about
     US$10/month, needs identity verification); a Certum open source certificate.
     Signing gives the file a known publisher; reputation still builds with downloads.
   - Distribution stays on GitHub releases only (decided: no winget, Scoop, Microsoft
     Store, PyPI or Homebrew), so signing is the way to reduce the warnings.
   - macOS: notarization needs a paid Apple Developer account (US$99/year).
3. **Generic AI data.** ✅ "Tokens this week per model", the AI screen with Claude Code,
   Codex and Gemini CLI, and a status line that wraps the user's own. Gemini CLI was built
   from its source code (`chatRecordingService.ts`), not tested with real files yet.
   Still to do: other tools that keep local data, if people ask for them.
   - Since 2026-06-18 Gemini CLI no longer serves personal Google accounts (free, AI Pro,
     Ultra); they're sent to **Antigravity CLI** (`agy`). Gemini CLI still works with paid
     API keys and company licenses. Its card should only show when there are chats: a
     failed sign-in leaves `~/.gemini/tmp`, which today makes an empty card appear.
   - **Antigravity CLI** (looked at 1.4.9 on 2026-10-28; no source code published, so from
     its files): `~/.gemini/antigravity-cli/`.
     - `brain/<id>/.system_generated/logs/transcript.jsonl`: one JSON line per step
       (`step_index`, `source`, `type` USER_INPUT / PLANNER_RESPONSE, `status`,
       `created_at`); answers carry `input_tokens`, `cache_read_tokens`, `output_tokens`.
     - `conversation_summaries.db` (SQLite): per conversation `title`, `workspace_uris`
       (the folder), `last_modified_time`, `status` (`CASCADE_RUN_STATUS_IDLE` when idle;
       the value while working not seen yet), `not_fully_idle`, `killed`.
     - The model ("gemini-3.8-flash-high") only shows inside a binary blob
       (`conversations/<id>.db`, table `gen_metadata`): readable by pattern, best effort.
     - Its quota ("Antigravity Starter Quota") isn't on disk: no limit bars.
     Enough for a card like Codex's (tokens today/week per model, sessions, finished
     alert). To check first: the status value while it works.
4. **Complete macOS and Linux.** ✅ "App in focus" on Linux (X11, Sway, Hyprland) and
   macOS; ✅ CPU temperature on macOS with a free tool. Still to do: fans and GPU on
   macOS, Intel GPUs on Linux, focus on GNOME/KDE Wayland (not allowed by those desktops).
5. **Translations.** The interface is English only; maybe add other languages later.
6. **Test real devices:** iPhone/iPad over Wi-Fi, very old Android, tablets; USB with a
   data cable; AMD and Intel GPUs on real machines; a PC with more than one graphics card;
   network speed with a VPN in use (only real adapters are counted now).
7. **More widgets:** FPS.
   - ✅ **Photos and scrolling text** (the original idea): a Photos screen from a folder
     picked in the PC window, and a message along the bottom of every screen.
   - ✅ **History charts:** the last 5 minutes of usage, temperatures and network speed.
   - ✅ **Now playing:** whatever the PC is playing, from the system's media session,
     and a Music screen with the cover and the player's icon.
   - ✅ **Game mode:** only the game screen while a game runs, with Steam's art and the
     game's icon, FPS on Windows, "my games" / "not a game" lists and automatic detection
     of full-screen games (with PresentMon), art and names from Xbox, GOG and Epic too.
     Still to do: icons on Linux/macOS, FPS on Linux.
8. Optional: a tiny Android app (WebView kiosk, minSdk 23) that opens by itself, full
   screen, screen always on.

## To think about

- **Language:** decided to stay in Python (a C#/.NET port was considered and dropped, 2026-10-25).
- **HTTPS on Wi-Fi.** On the PC and over USB the page is on `localhost`, which browsers
  already treat as secure (and the data never leaves the machine or the cable). Over
  Wi-Fi it's plain HTTP: someone on the same network could read the data and the
  pairing cookie. No easy certificate exists for a LAN address: a self-signed one shows a
  big warning on every visit (and old browsers handle it badly); a real one needs a public
  domain (DNS challenge) or installing our own certificate authority on the phone.
  Options: an opt-in `--https` with a self-signed certificate and its fingerprint shown in
  the PC window to compare on the phone; meanwhile, USB only (`--host 127.0.0.1`) on
  networks you don't trust, as the README says.
- ✅ **Control the music from the phone** (asked for on 2026-10-26; done: previous,
  play/pause and next on the Music screen, through `media.py`'s backends and `POST /media`
  for paired devices). Tested on Windows with a real media session; Linux and macOS
  follow the same tools as reading but weren't tried on real machines.
- ✅ **The phone's page after an update** (seen on 2026-10-26: after updating 0.13 -> 0.14
  the phone kept the old page until reloaded by hand). Cause: the page reloads when the
  agent's `dev` field changes, but agents only sent it in `--dev` mode; since 0.12 pages
  also watched `update.version`, but a page opened under 0.11 or older never reloaded
  (a page opened under 0.14, updated to 0.15, did reload). Fixed: the agent always sends
  `dev`, changing on every start, so any restart reloads the page; even very old pages
  pick it up and reload from the next restart on.
- **Spare the phone's battery** (idea, 2026-10-26): a phone plugged in all the time ages its
  battery. Charge only up to 80%, then stop until it drops to 20%, and start again.
  SpareScreen already reads the level (over USB). What's possible, to check:
  - Many phones have this built in, without root: Samsung "Protect battery" (stops at
    80-85%), Pixel "Charging optimization", others "Optimized/80% charging". Simplest first
    step: detect it and point to it from the PC window, or turn it on over adb where a
    setting allows it (e.g. Samsung's `settings put global protect_battery 1`, to confirm).
  - Stopping the charge itself from Android needs root (writing the kernel's
    `charging_enabled`), so it can't be generic. `dumpsys battery unplug` only pretends.
  - Without touching the phone: switch the power off outside it. A smart plug with a local
    API (Tasmota, Shelly: no cloud, no account), or a USB hub with per-port power switching
    (`uhubctl`, Linux/macOS, some hubs only). Cutting USB power also cuts adb, so it fits a
    phone on Wi-Fi charged from a separate port or charger.
  - Whatever the way: the 20-80% band as a setting, and a "battery saver" status in the
    PC window with what was found for that phone.
- **Security review** (2026-11-02, before 1.0; one pass by hand and one independent):
  fixed DNS rebinding (this PC is trusted only as `localhost`), a key for the PC window
  (apps on a USB phone), pairing code rotation and growing lockouts, framing, unbounded
  reads, `/whoami` readable by any site. Still open, accepted for now:
  - Updates: `SHA256SUMS` comes from the same release, so it proves the download wasn't
    damaged, not who made it. ✅ The check of a minisign (Ed25519) signature is built
    (`signing.py`), and the workflow's actions and build packages are pinned. Still to do:
    create the key offline, put the public key in `update.py` (`PUBLIC_KEY`) and sign each
    release (steps in the README); pin the Linux build image; GitHub's immutable releases
    (needs a draft release first, since files are added after publishing).
  - Someone on the same Wi-Fi answering for the PC's `.local` name could catch the pairing
    when the phone moves to it (same family as plain HTTP on Wi-Fi, documented). A
    challenge in `/whoami` signed with the device's key would close it.
- **Game FPS.** ✅ Windows, with PresentMon (set up from the PC window). Still to do:
  - Linux: MangoHud's log files (when the game runs with MangoHud).
  - macOS: no practical free way for other apps' games.

- ✅ **Screen burn-in** (done: pixel shift every minute, night mode, and over USB the real
  brightness turned down or the screen off while the PC is locked or at night). A dashboard showing the same thing in the same place for hours can
  burn in the screen, like the "always on display" complaints on phones. It's a real
  risk on **AMOLED/OLED** screens (many older Samsung phones); on **LCD** the risk is
  lower (at most temporary image retention), but the backlight ages too.
  Ideas:
  - Shift the content a few pixels every now and then (pixel shift), invisible to the viewer.
  - Screen rotation already helps; avoid bright fixed elements (top bar, titles).
  - Dark theme by default on OLED, lower brightness and a "night mode" that turns the
    screen off or only shows a clock that moves around.
  - Dim or turn off when the PC is idle or locked.
  - A setting to turn this on/off, since it depends on the screen type.

- ✅ **PC suspends or hibernates** (done: `power.py` hears the sleep notice (Windows,
  Linux with `gdbus`) and the phone shows a dim "PC asleep" clock, a USB phone's screen
  rests before the PC sleeps; the page restarts a stream that went silent, so it comes
  back by itself after waking). Tested with a simulated sleep (the real Windows callback,
  then the agent frozen); still to do:
  - A real sleep and hibernation on Windows (Modern Standby laptops may announce it late),
    and on Linux.
  - macOS: `NSWorkspaceWillSleepNotification` needs a native bridge (pyobjc).
  - Rates right after waking (network speed, CPU) are averaged over the gap: one odd
    reading, not worth handling so far.
- ✅ **Update itself** (done: `update.py`; the window shows a newer release and the
  executable updates with one click: `SHA256SUMS`, a `--version` test run, swap with
  `<name>.old`, restart; the phone's page reloads on the new version). Still to do:
  - Linux tried in Docker on 2026-10-28 (Ubuntu 20.04-24.04, Debian 12, Fedora 41): the
    self-update works (exec in place), the phone pairs over Wi-Fi. Found and fixed: the
    executable needed glibc 2.38 (now built on Debian 11) and missed the certificates on
    Fedora (now `ssl_context()`). Still to try on real machines: music, sleep, sensors;
    macOS not tried at all.
  - An "update automatically" option, besides "notify" and off.
  - ✅ Put the old file back by itself if the new version starts but then fails (a watcher
    started from `<name>.old`; tried on packaged Windows and Linux builds, not on macOS).
    Protection starts with the update after the release that ships it.

## Decisions

- Agent language: Python (psutil, quick to build, cross-platform).
- Name: SpareScreen.
- License: MIT.
- Distribution: GitHub only (clone and run); not published on PyPI for now.
- Language: English everywhere (code, docs and interface) for wider reach.

## Sources

- https://www.pcgamesn.com/android/remote-system-monitor
- https://www.tomsguide.com/computing/i-turned-an-old-phone-into-a-system-monitor-for-my-computer-and-the-results-blew-me-away
- https://forum.manjaro.org/t/remote-system-monitor-trigone-pitikapp-remote-dashboard-for-manjaro-android-temps-and-stats-dashboard/143613
- https://forums.aida64.com/topic/2636-remotesensor-lcd-for-smartphones-and-tablets/
- https://forums.aida64.com/topic/2776-display-pc-sensor-values-on-android-device-connected-via-usb-odospace-remote-panel/page/4
- https://cpuid.com/softwares/hwmonitor-pro-android.html
- https://github.com/zvocrljen/HWMonitor
- https://github.com/mathoudebine/turing-smart-screen-python
- https://www.cnx-software.com/2026/05/14/clawdmeter-a-diy-esp32-s3-desk-dashboard-for-claude-code-token-usage-monitoring/
- https://www.hackster.io/dorofino/claudegauge-real-time-ai-usage-monitor-on-esp32-s3-with-a-a82d4b
- https://www.cnx-software.com/2026/08/07/token-monitor-an-esp32-s3-desktop-display-that-tracks-ai-coding-assistant-usage/
- https://dashkiosk.readthedocs.io/en/v2.5.0/android.html
- https://f-droid.org/en/packages/com.shinydiscoballsdev.kifossk/
- https://gittrend.io/repo/brunodles/linux-second-screen
- https://blog.grio.com/2015/07/android-tip-adb-reverse.html
- https://en.wikipedia.org/wiki/Samsung_Galaxy_J5_Prime
- https://9to5google.com/2025/06/26/google-chrome-android-versions-no-longer-supported-2025/
