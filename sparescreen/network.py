"""Download and upload speed, counting each byte once.

psutil lists every interface the system has. Traffic through a VPN, a virtual machine or a
container passes a virtual interface and then the real network card too, and on Linux and
macOS the PC talking to itself (loopback) is counted as well, so adding them all up shows
more than what went through the network. Only real cards that are up are counted:

- Linux: the ones backed by a device in /sys/class/net (a virtual one has none).
- Windows: the ones on a hardware bus, from the registry (their names are translated and
  the user can change them; virtual adapters hang from Windows' own software "buses").
- macOS and others: all but the well-known virtual name prefixes.

When that leaves nothing (a container only has virtual interfaces, a modem may look like
one), everything but loopback counts, and failing that, the total.
"""

from __future__ import annotations

import os
import sys
import time
from typing import Mapping, Optional

import psutil

SYS_NET = "/sys/class/net"
# Windows' software-only device enumerators, and its Wi-Fi Direct / hotspot adapters
# (which go through the Wi-Fi card).
SOFTWARE_BUSES = ("ROOT\\", "SWD\\", "SW\\", "{5D624F94-8850-40C3-A3FA-A4FD2080BAF3}\\")
LOOPBACK = ("lo", "lo0")  # Windows' ("Loopback Pseudo-Interface 1") doesn't count its traffic
VIRTUAL_PREFIXES = ("lo", "tun", "tap", "utun", "wg", "ipsec", "ppp", "gif", "stf", "bridge", "vmnet", "vboxnet",
                    "vnic", "vmenet", "feth", "veth", "docker", "virbr", "epair", "awdl", "llw", "ap", "anpi", "vlan",
                    "bond", "pflog")


def windows_buses() -> dict[str, str]:
    """{interface name: device id, e.g. "PCI\\VEN_..."} from the registry."""
    buses: dict[str, str] = {}
    if sys.platform != "win32":
        return buses
    import winreg

    # The class of network adapters; the same on every Windows.
    path = r"SYSTEM\CurrentControlSet\Control\Network\{4D36E972-E325-11CE-BFC1-08002BE10318}"
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as adapters:
        for i in range(winreg.QueryInfoKey(adapters)[0]):
            try:
                with winreg.OpenKey(adapters, winreg.EnumKey(adapters, i) + r"\Connection") as key:
                    name = str(winreg.QueryValueEx(key, "Name")[0])
                    buses[name] = str(winreg.QueryValueEx(key, "PnPInstanceId")[0])
            except OSError:
                continue  # not an adapter, or one without a device
    return buses


def real_cards(names: set[str]) -> set[str]:
    """The interfaces that are network hardware (see the module docstring)."""
    try:
        if sys.platform == "win32":
            buses = windows_buses()
            return {name for name in names if buses.get(name)
                    and not buses[name].upper().startswith(SOFTWARE_BUSES)}
        if sys.platform.startswith("linux"):
            return {name for name in names if os.path.exists(os.path.join(SYS_NET, name, "device"))}
    except OSError:
        return set()
    return {name for name in names if not name.startswith(VIRTUAL_PREFIXES)}


class NetRates:
    """Bytes per second since the previous call."""

    def __init__(self) -> None:
        self._names: set[str] = set()  # interfaces seen last time, and the real ones among them
        self._real: set[str] = set()
        self._at = time.monotonic()
        self._before = self._counters()

    @staticmethod
    def _counters() -> dict[str, tuple[int, int]]:
        return {name: (c.bytes_recv, c.bytes_sent) for name, c in psutil.net_io_counters(pernic=True).items()}

    def _counted(self, counters: Mapping[str, tuple[int, int]]) -> set[str]:
        names = set(counters)
        if names != self._names:  # only looked up again when one appears or goes away
            self._names, self._real = names, real_cards(names)
        try:
            up = {name for name, stats in psutil.net_if_stats().items() if stats.isup}
        except (OSError, RuntimeError):  # psutil raises both
            up = names
        return (self._real & up) or (names & up).difference(LOOPBACK) or names

    def read(self) -> dict[str, float]:
        now, counters = time.monotonic(), self._counters()
        elapsed = max(now - self._at, 1e-6)
        down = up = 0
        for name in self._counted(counters):
            recv, sent = counters[name]
            # An interface that has just appeared starts from here: its counter may already be
            # high. One that starts over (its driver restarted) never counts as negative.
            recv_before, sent_before = self._before.get(name, (recv, sent))
            down += max(0, recv - recv_before)
            up += max(0, sent - sent_before)
        self._at, self._before = now, counters
        return {"down": down / elapsed, "up": up / elapsed}
