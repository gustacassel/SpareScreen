"""Updates: notices when a newer SpareScreen is released and, for the packaged executable,
replaces itself with it (the PC window's "Update" button).

- Checking: a minute after starting and then every 6 hours, one request to GitHub's public
  API for the latest release. Nothing about the user or the PC is sent. The "update_check"
  setting turns it off.
- Installing (packaged executable only): this system's file from the release is downloaded
  next to the running one and checked against the release's SHA256SUMS (itself checked
  against PUBLIC_KEY, once there is one), then run once with --version to be sure it starts
  here. Then the swap: the running file is renamed to <name>.old (Windows lets a running
  .exe be renamed, not overwritten) and the new one takes its place, at the same path, so
  autostart keeps working. SpareScreen then quits and starts again from that path
  (relaunch()).
- Undoing: the new version is on trial until it has run and answered for a minute; then it
  deletes the .old file (Updater.clean_up()). Meanwhile the .old file runs as a watcher
  (watch()): if the new version dies or never gets that far, the watcher puts itself back in
  place and starts. MARKER says which version is on trial or was undone. A loop can't happen:
  only installing an update starts a watcher, it undoes at most once, and a version that was
  undone isn't installed again from the button.
- From a git clone (or pip): only the notice; the code there is never touched.
"""

from __future__ import annotations

import hashlib
import http.client
import json
import os
import re
import signal
import ssl
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, Optional

import psutil

from . import __version__
from .dev import RESTART_ENV
from .shapes import Json
from .signing import minisign_verify

if TYPE_CHECKING:
    from .config import ConfigStore

REPO = "gustacassel/SpareScreen"
LATEST_URL = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES_URL = f"https://github.com/{REPO}/releases/latest"
# The executable each release carries per system (see .github/workflows/release.yml).
ASSETS = {"win32": "sparescreen-windows-x64.exe", "linux": "sparescreen-linux-x64",
          "darwin": "sparescreen-macos-arm64"}
SUMS = "SHA256SUMS"
SIGNATURE = SUMS + ".minisig"
# The maintainer's minisign public key (the "RW..." line of minisign.pub). Empty: releases
# aren't signed yet and only the checksum is checked. Once set, a release without a valid
# signature is refused; see "Signing releases" in the README.
PUBLIC_KEY = ""
FIRST_CHECK = 60  # seconds after starting: not while everything else is starting up
CHECK_EVERY = 6 * 3600

# The trial of a new version. The version before writes the marker and the next one reads
# it, so its fields must keep their meaning: {"state": "trying" or "undone", "from", "to"}
# plus, once undone, "reason". No marker: nothing on trial.
MARKER = Path.home() / ".sparescreen" / "update.json"
HEALTHY_AFTER = 60  # seconds the new version must run before the old file is deleted
WATCH_FOR = 180  # seconds it gets to prove it, slow start included
GRACE = 5  # after it dies: when the PC is shutting down, the watcher goes too and undoes nothing
WATCH_ENV = "SPARESCREEN_UPDATE_WATCH"  # makes the .old file the watcher of this process id
TRIAL_ENV = "SPARESCREEN_UPDATE_TRIAL"  # tells the new version it's the one on trial

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def parse_version(text: object) -> tuple[int, ...]:
    """'v0.11.0' -> (0, 11, 0); anything that isn't a plain version -> ()."""
    match = re.match(r"v?(\d+(?:\.\d+)*)$", text.strip()) if isinstance(text, str) else None
    return tuple(int(part) for part in match.group(1).split(".")) if match else ()


def is_newer(latest: object, current: str) -> bool:
    found = parse_version(latest)
    return bool(found) and found > parse_version(current)


def parse_sums(text: str) -> dict[str, str]:
    """sha256sum's output ("<hex>  <name>", "*<name>" in binary mode) -> {name: hex}."""
    sums = {}
    for line in text.splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) == 2 and re.fullmatch(r"[0-9a-fA-F]{64}", parts[0]):
            sums[parts[1].lstrip("*").strip()] = parts[0].lower()
    return sums


# Where each system keeps its trusted certificates, for HTTPS to GitHub.
CA_BUNDLES = ("/etc/ssl/certs/ca-certificates.crt",  # Debian, Ubuntu, Arch, Alpine
              "/etc/pki/tls/certs/ca-bundle.crt",    # Fedora, RHEL
              "/etc/ssl/ca-bundle.pem",              # openSUSE
              "/etc/ssl/cert.pem")                   # macOS and others


def ssl_context() -> ssl.SSLContext:
    """The packaged executable carries its own OpenSSL, which looks for certificates where
    the machine that built it keeps them (Fedora, for one, keeps them elsewhere and every
    check failed). Point it at this system's own list; Windows uses its certificate store."""
    if sys.platform != "win32" and not os.environ.get("SSL_CERT_FILE"):
        for bundle in CA_BUNDLES:
            if os.path.isfile(bundle):
                return ssl.create_default_context(cafile=bundle)
    return ssl.create_default_context()


def _get(url: str, timeout: float = 15) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": f"SpareScreen/{__version__}",
                                                   "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(request, timeout=timeout, context=ssl_context()) as resp:
        data: bytes = resp.read()
        return data


def read_marker() -> Json:
    try:
        saved = json.loads(MARKER.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return saved if isinstance(saved, dict) else {}


def write_marker(saved: Json) -> None:
    MARKER.parent.mkdir(parents=True, exist_ok=True)
    tmp = MARKER.with_name(MARKER.name + ".tmp")
    tmp.write_text(json.dumps(saved), encoding="utf-8")
    os.replace(tmp, MARKER)


def on_trial(version: object = None) -> bool:
    """A new version (this one, if given) hasn't proven itself yet."""
    saved = read_marker()
    return saved.get("state") == "trying" and version in (None, saved.get("to"))


def end_trial(version: str) -> None:
    """The new version works, or the user closed it: nothing to undo."""
    for _ in range(20):
        if not on_trial(version):
            return
        try:
            MARKER.unlink()
        except OSError:
            time.sleep(0.1)  # Windows: the watcher is reading it right now


def _answers(address: object) -> bool:
    """SpareScreen's own server replies (anything will do) at the address it listens on."""
    if not isinstance(address, tuple):
        return True  # not told where: running for this long is proof enough
    host = "127.0.0.1" if address[0] in ("", "0.0.0.0") else str(address[0])
    for _ in range(3):
        connection = http.client.HTTPConnection(host, address[1], timeout=5)
        try:
            connection.request("GET", "/whoami")
            connection.getresponse()
            return True
        except (OSError, http.client.HTTPException):
            time.sleep(2)
        finally:
            connection.close()
    return False


def _from_clone() -> bool:
    return (Path(__file__).resolve().parent.parent / ".git").exists()


class Updater:
    """Also a data source ("update"): the page reloads itself when the version changes."""

    name = "update"

    def __init__(self, config: Optional[ConfigStore] = None, current: str = __version__,
                 frozen: Optional[bool] = None, executable: Optional[str] = None,
                 platform: Optional[str] = None, latest_url: str = LATEST_URL) -> None:
        self.config = config
        self.current = current
        self.frozen = bool(getattr(sys, "frozen", False)) if frozen is None else frozen
        self.executable = Path(executable or sys.executable)
        self.asset = ASSETS.get(platform or sys.platform)
        self.latest_url = latest_url
        self.latest: Optional[Json] = None  # {"version", "url", "assets": {name: download url}}
        self.checked_at: Optional[float] = None
        self.error: Optional[str] = None
        self.status = "idle"  # idle, checking, downloading, restarting or failed
        self.progress: Optional[int] = None  # % downloaded
        self.relaunch_wanted = False  # set once the new file is in place: see relaunch()
        self.quit: Optional[Callable[[], None]] = None  # stops SpareScreen (set by cli)
        self._lock = threading.Lock()
        # The update that was undone, until something as new as it runs here.
        saved = read_marker()
        self.undone: Optional[Json] = \
            saved if saved.get("state") == "undone" and is_newer(saved.get("to"), current) else None

    # ---- checking ---------------------------------------------------------------

    def enabled(self) -> bool:
        return bool(self.config.read().get("update_check", True)) if self.config else True

    def check(self) -> None:
        """Asks GitHub for the latest release. A failure is kept as `error`, never raised."""
        with self._lock:
            if self.status in ("downloading", "restarting"):
                return
            self.status = "checking"
        try:
            release = json.loads(_get(self.latest_url))
            assets = {a["name"]: a["browser_download_url"] for a in release.get("assets") or []
                      if isinstance(a, dict) and isinstance(a.get("name"), str)
                      and isinstance(a.get("browser_download_url"), str)}
            version = str(release.get("tag_name") or "").lstrip("v")
            if not parse_version(version):
                raise ValueError(f"unexpected release name {release.get('tag_name')!r}")
            self.latest = {"version": version, "url": str(release.get("html_url") or RELEASES_URL),
                           "assets": assets}
            self.error = None
        except (OSError, ValueError, AttributeError, TypeError) as exc:
            self.error = f"Couldn't check for updates: {exc}"
        self.checked_at = time.time()
        with self._lock:
            if self.status == "checking":
                self.status = "idle"

    def check_now(self) -> None:
        """The PC window's "Check now": works even with the automatic check off."""
        threading.Thread(target=self.check, name="update-check-now", daemon=True).start()

    def start(self) -> None:
        def loop() -> None:
            time.sleep(FIRST_CHECK)
            while True:
                due = self.checked_at is None or time.time() - self.checked_at >= CHECK_EVERY
                if self.enabled() and due:
                    self.check()
                time.sleep(60)  # a check turned back on happens within a minute

        threading.Thread(target=loop, name="update-check", daemon=True).start()

    def available(self) -> Optional[str]:
        """The newer version's number, if there is one."""
        latest = self.latest
        return latest["version"] if latest and is_newer(latest["version"], self.current) else None

    def can_install(self) -> bool:
        latest = self.latest
        return (self.frozen and bool(self.available()) and latest is not None
                and self.asset in latest["assets"] and SUMS in latest["assets"]
                and (not PUBLIC_KEY or SIGNATURE in latest["assets"]) and not self._was_undone(latest["version"]))

    def _was_undone(self, version: str) -> bool:
        return self.undone is not None and self.undone["to"] == version

    def undone_message(self) -> str:
        if not self.undone:
            return ""
        return (f"The update to {self.undone['to']} was undone: {self.undone.get('reason') or 'it failed'}, "
                f"so {self.current} was put back.")

    def how(self) -> str:
        """How to get the new version when the button can't do it."""
        if not self.frozen:
            return ("Run git pull in the SpareScreen folder, then restart it." if _from_clone()
                    else "Download it from the release page.")
        latest = self.latest
        if latest is None:
            return ""  # not checked yet, or the check failed: its error says so
        if self.asset not in latest["assets"]:
            return "That release has no file for this system: see the release page."
        if SUMS not in latest["assets"]:
            return "That release has no checksums to verify the download: get it from the release page."
        if PUBLIC_KEY and SIGNATURE not in latest["assets"]:
            return "That release isn't signed (yet), so SpareScreen won't install it."
        if self._was_undone(latest["version"]):
            return self.undone_message() + " Wait for the next version, or download this one to try it again."
        return ""

    def read(self) -> Json:
        return {"version": self.current, "latest": self.available()}

    def state(self) -> Json:
        """For the PC window."""
        latest = self.latest
        # Right after an undone update the window shows it as a problem; once a check has found
        # the release again, how() explains it next to it.
        error = self.error or (self.undone_message() if self.checked_at is None else "") or None
        return {"current": self.current, "latest": self.available(), "url": latest["url"] if latest else RELEASES_URL,
                "enabled": self.enabled(), "checked_at": self.checked_at, "error": error,
                "undone": self.undone["to"] if self.undone else None,
                "status": self.status, "progress": self.progress, "can_install": self.can_install(),
                "how": "" if self.can_install() else self.how()}

    # ---- installing -------------------------------------------------------------

    @property
    def new_file(self) -> Path:
        return self.executable.with_name(self.executable.name + ".new")

    @property
    def old_file(self) -> Path:
        return self.executable.with_name(self.executable.name + ".old")

    def install(self) -> None:
        """Downloads, checks and swaps in the new version on a thread, then quits to restart."""
        with self._lock:
            if not self.can_install() or self.status in ("downloading", "restarting"):
                return
            self.status, self.progress, self.error = "downloading", 0, None
        threading.Thread(target=self._install, name="update-install", daemon=True).start()

    def _install(self) -> None:
        try:
            self._download_and_swap()
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            self.error = str(exc) if isinstance(exc, ValueError) else f"The update failed: {exc}"
            self.status = "failed"
            try:
                self.new_file.unlink()
            except OSError:
                pass
            return
        self.status = "restarting"
        self.relaunch_wanted = True
        if self.quit:
            self.quit()

    def _download_and_swap(self) -> None:
        latest = self.latest
        assert latest is not None and self.asset is not None  # can_install() checked both
        sums = _get(latest["assets"][SUMS])
        if PUBLIC_KEY:
            url = latest["assets"].get(SIGNATURE)
            if not url or not minisign_verify(PUBLIC_KEY, sums, _get(url).decode("utf-8", "replace")):
                raise ValueError("The release isn't signed with SpareScreen's key, so it wasn't installed.")
        expected = parse_sums(sums.decode("utf-8", "replace")).get(self.asset)
        if not expected:
            raise ValueError(f"The release's checksums don't list {self.asset}, so it wasn't installed.")
        self._download(latest["assets"][self.asset], expected)
        if sys.platform != "win32":
            os.chmod(self.new_file, self.executable.stat().st_mode | 0o111)
        # A file that can't run here (another architecture, a too old system) stops here.
        result = subprocess.run([str(self.new_file), "--version"], capture_output=True, text=True, timeout=120,
                                env=dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1"), creationflags=_NO_WINDOW)
        # The whole word: an old (and signed) 0.8.0 offered as "8.0" must not pass.
        if latest["version"] not in result.stdout.split():
            raise ValueError("The new version didn't start on this PC, so it wasn't installed.")
        with self._lock:  # not while clean_up() is deleting the previous update's .old file
            os.replace(self.executable, self.old_file)
            try:
                os.replace(self.new_file, self.executable)
            except OSError:
                os.replace(self.old_file, self.executable)  # put the running one back
                raise
            try:
                write_marker({"state": "trying", "from": self.current, "to": latest["version"]})
            except OSError:
                pass  # no trial then: the update still goes on, only without the way back

    def _download(self, url: str, expected: str) -> None:
        digest = hashlib.sha256()
        request = urllib.request.Request(url, headers={"User-Agent": f"SpareScreen/{__version__}"})
        with urllib.request.urlopen(request, timeout=60, context=ssl_context()) as resp, \
                open(self.new_file, "wb") as out:
            total = int(resp.headers.get("Content-Length") or 0)
            done = 0
            while True:
                chunk = resp.read(256 * 1024)
                if not chunk:
                    break
                out.write(chunk)
                digest.update(chunk)
                done += len(chunk)
                self.progress = min(99, done * 100 // total) if total else None
        if digest.hexdigest() != expected:
            raise ValueError("The download didn't match the release's checksum, so it was discarded.")
        self.progress = 100

    def clean_up(self, address: object = None) -> None:
        """Called once the server is up, at `address`. If an update left the previous version's
        file, deletes it when this one has proven itself: a minute running, and answering."""
        if not self.frozen or not self.old_file.exists():
            return

        def prove() -> None:
            time.sleep(HEALTHY_AFTER)
            if not _answers(address):
                return  # the watcher undoes the update
            end_trial(self.current)
            # On Windows the file stays locked until the watcher has quit: keep trying a while.
            for _ in range(30):
                with self._lock:
                    if on_trial():
                        return  # updated again meanwhile: the .old file is that update's way back
                    try:
                        self.old_file.unlink()
                        return
                    except FileNotFoundError:
                        return
                    except OSError:
                        pass
                time.sleep(2)

        threading.Thread(target=prove, name="update-clean-up", daemon=True).start()


def _spawn(command: list[str], env: dict[str, str]) -> int:
    """Starts a process with no window or terminal that outlives this one; returns its id."""
    flags = _NO_WINDOW | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    return subprocess.Popen(command, env=env, close_fds=True, stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags,
                            start_new_session=sys.platform != "win32").pid


def _in_background(args: list[str]) -> list[str]:
    return args if "--background" in args else args + ["--background"]


def relaunch(extra_env: Optional[dict[str, str]] = None) -> None:
    """Starts the (new) executable at this same path with the same options, and the old one as
    its watcher. Called once SpareScreen has shut down, so the new one finds the port free."""
    exe = sys.executable
    # PYINSTALLER_RESET_ENVIRONMENT: the new one unpacks its own files, not this one's;
    # RESTART_ENV: the phone already has the page open, don't open it again.
    env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1", **{RESTART_ENV: "1"}, **(extra_env or {}))
    args = sys.argv[1:]
    old = exe + ".old"
    trial = os.path.exists(old) and on_trial()

    def start_watcher(pid: int) -> None:
        if trial:
            try:
                _spawn([old] + args, dict(env, **{WATCH_ENV: str(pid)}))
            except OSError:
                pass  # the update goes on, only without the way back

    new_env = dict(env, **{TRIAL_ENV: read_marker()["to"]}) if trial else env
    if sys.platform == "win32":
        # A windowless process in the tray, like the double-clicked .exe ends up as.
        try:
            start_watcher(_spawn([exe] + _in_background(args), new_env))
        except OSError:
            start_watcher(0)  # it can't even be started: the watcher undoes it right away
            raise
    else:
        start_watcher(os.getpid())  # the new one takes over this process, and so its id
        os.execve(exe, [exe] + args, new_env)  # same process, same terminal if there is one


# ---- the new version's trial --------------------------------------------------------


def run(main: Callable[[], Optional[int]]) -> Optional[int]:
    """What the packaged executable runs (packaging/entry.py): main(), or the watcher. While
    on trial, tells "the user closed it" (nothing to undo) from a crash or an error."""
    if WATCH_ENV in os.environ:
        return watch()
    version = os.environ.pop(TRIAL_ENV, None)  # popped: not for the programs SpareScreen starts
    if not version:
        return main()

    if sys.platform != "win32":
        # Stopped with kill, or its terminal closed: also the user's doing.
        def stopped(number: int, frame: Any) -> None:
            end_trial(str(version))
            signal.signal(number, signal.SIG_DFL)
            os.kill(os.getpid(), number)

        signal.signal(signal.SIGTERM, stopped)
        signal.signal(signal.SIGHUP, stopped)
    try:
        code = main()
    except KeyboardInterrupt:
        end_trial(version)
        raise
    if not code:
        end_trial(version)
    return code


def _alive(pid: int, process: Optional[psutil.Process]) -> bool:
    try:
        return process is not None and process.is_running() and process.status() != psutil.STATUS_ZOMBIE
    except psutil.NoSuchProcess:
        return False
    except psutil.Error:
        return psutil.pid_exists(pid)


def watch() -> int:
    """The .old file's job after an update: wait until the new version proves itself, and put
    this one back if it doesn't."""
    try:
        pid = int(os.environ.pop(WATCH_ENV, "0"))
    except ValueError:
        pid = 0
    old, trial = Path(sys.executable), read_marker()
    version = trial.get("to")
    if old.suffix != ".old" or not on_trial():
        return 0
    try:
        process = psutil.Process(pid) if pid > 0 else None
    except psutil.Error:
        process = None
    reason = "it started but never got to work"
    for _ in range(WATCH_FOR):  # counted, not timed: the PC may sleep in between
        if not on_trial(version):
            return 0
        if not _alive(pid, process):
            reason = "it stopped working right after starting"
            time.sleep(GRACE)
            break
        time.sleep(1)
    if not on_trial(version):
        return 0
    return 0 if _undo(old, trial, reason) else 1


def _undo(old: Path, trial: Json, reason: str) -> bool:
    executable = old.with_suffix("")
    try:
        # Written first: if it can't be remembered, it isn't done, so it never happens twice.
        write_marker(dict(trial, state="undone", reason=reason))
    except OSError:
        return False
    _stop_all(executable)
    for _ in range(30):  # Windows may take a moment to let go of the file
        try:
            os.replace(old, executable)
            break
        except OSError:
            time.sleep(1)
    else:
        try:
            write_marker(trial)  # not undone after all: the new version keeps its place and its trial
        except OSError:
            pass
        return False
    # Without a window or terminal: the one it had is gone, or belongs to the shell again.
    env = {name: value for name, value in os.environ.items() if name not in (WATCH_ENV, TRIAL_ENV)}
    _spawn([str(executable)] + _in_background(sys.argv[1:]), dict(env, PYINSTALLER_RESET_ENVIRONMENT="1"))
    return True


def _stop_all(executable: Path) -> None:
    """Ends what still runs from the new file (hung, or half of it left): it holds the port
    and, on Windows, the file."""
    def same(path: Optional[str]) -> bool:
        return bool(path) and os.path.normcase(os.path.realpath(str(path))) == target

    target = os.path.normcase(os.path.realpath(executable))
    found = [p for p in psutil.process_iter(["exe"]) if same(p.info["exe"])]
    for process in found:
        try:
            process.kill()
        except psutil.Error:
            pass
    psutil.wait_procs(found, timeout=10)
