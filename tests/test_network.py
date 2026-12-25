"""Which interfaces count for the network speed, on each system."""

import os
import tempfile
import unittest
from collections import namedtuple
from unittest import mock

from sparescreen import network

Counters = namedtuple("Counters", "bytes_sent bytes_recv")
Stats = namedtuple("Stats", "isup")


class NetRatesTest(unittest.TestCase):
    def setUp(self):
        self.now = 100.0
        self.nics, self.down, self.real = {}, set(), {"eth0", "wlan0"}
        for patch in (
            mock.patch.object(network.time, "monotonic", side_effect=lambda: self.now),
            mock.patch.object(network.psutil, "net_io_counters", side_effect=lambda pernic: {
                name: Counters(sent, recv) for name, (recv, sent) in self.nics.items()}),
            mock.patch.object(network.psutil, "net_if_stats", side_effect=lambda: {
                name: Stats(name not in self.down) for name in self.nics}),
            mock.patch.object(network, "real_cards", side_effect=lambda names: names & self.real),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def step(self, rates, **nics):
        self.now += 2
        self.nics = {name.replace("_", "-"): value for name, value in nics.items()}
        return rates.read()

    def test_counts_vpn_and_container_traffic_once(self):
        self.nics = {"lo": (0, 0), "eth0": (1000, 1000), "tun0": (500, 500), "docker0": (0, 0)}
        rates = network.NetRates()
        got = self.step(rates, lo=(9000, 9000), eth0=(3000, 1400), tun0=(2300, 800), docker0=(700, 700))
        self.assertEqual(got, {"down": 1000, "up": 200})

    def test_an_interface_that_appears_or_goes_away(self):
        self.nics = {"eth0": (1000, 0)}
        rates = network.NetRates()
        self.assertEqual(self.step(rates, eth0=(1200, 0), wlan0=(5_000_000_000, 0))["down"], 100)
        self.assertEqual(self.step(rates, eth0=(1200, 0), wlan0=(5_000_000_400, 0))["down"], 200)
        self.assertEqual(self.step(rates, eth0=(1200, 0))["down"], 0)
        self.assertEqual(self.step(rates, eth0=(1200, 0), wlan0=(10, 0))["down"], 0)

    def test_a_counter_that_starts_over_is_never_negative(self):
        self.nics = {"eth0": (5000, 5000)}
        self.assertEqual(self.step(network.NetRates(), eth0=(10, 10)), {"down": 0, "up": 0})

    def test_without_a_real_card_up(self):
        self.real = set()
        self.nics = {"lo": (0, 0), "veth7": (0, 0)}  # inside a container
        self.assertEqual(self.step(network.NetRates(), lo=(800, 0), veth7=(200, 0))["down"], 100)
        self.real, self.down = {"eth0"}, {"eth0"}    # the cable is out, a modem's ppp0 carries it all
        self.nics = {"eth0": (0, 0), "ppp0": (0, 0)}
        self.assertEqual(self.step(network.NetRates(), eth0=(0, 0), ppp0=(400, 0))["down"], 200)
        self.real = set()
        self.nics = {"lo": (0, 0)}                   # nothing but loopback: the total, like before
        self.assertEqual(self.step(network.NetRates(), lo=(400, 0))["down"], 200)

    def test_no_interfaces_at_all(self):
        self.assertEqual(network.NetRates().read(), {"down": 0, "up": 0})

    def test_without_interface_states(self):
        self.nics = {"eth0": (0, 0), "tun0": (0, 0)}
        rates = network.NetRates()
        with mock.patch.object(network.psutil, "net_if_stats", side_effect=OSError):
            self.assertEqual(self.step(rates, eth0=(200, 0), tun0=(200, 0))["down"], 100)


class RealCardsTest(unittest.TestCase):
    def test_linux_by_device(self):
        with tempfile.TemporaryDirectory() as sys_net:
            os.makedirs(os.path.join(sys_net, "enp3s0", "device"))
            os.makedirs(os.path.join(sys_net, "br-1a2b"))
            with mock.patch.object(network, "SYS_NET", sys_net), \
                    mock.patch.object(network.sys, "platform", "linux"):
                self.assertEqual(network.real_cards({"lo", "enp3s0", "br-1a2b", "wg0"}), {"enp3s0"})

    def test_windows_by_bus(self):
        buses = {"Ethernet": "PCI\\VEN_10EC", "Rede 2": "USB\\VID_0BDA", "Hyper-V guest": "VMBUS\\{f8615163}",
                 "Phone": "BTH\\MS_BTHPAN", "vEthernet (WSL)": "ROOT\\VMS_MP\\0000", "VPN": "SWD\\WINTUN\\{1}",
                 "Hotspot": "{5d624f94-8850-40c3-a3fa-a4fd2080baf3}\\vwifimp_wfd\\7"}
        with mock.patch.object(network.sys, "platform", "win32"), \
                mock.patch.object(network, "windows_buses", return_value=buses):
            self.assertEqual(network.real_cards(set(buses) | {"Loopback Pseudo-Interface 1"}),
                             {"Ethernet", "Rede 2", "Hyper-V guest", "Phone"})

    def test_windows_without_the_registry(self):
        with mock.patch.object(network.sys, "platform", "win32"), \
                mock.patch.object(network, "windows_buses", side_effect=OSError):
            self.assertEqual(network.real_cards({"Ethernet"}), set())  # NetRates falls back

    def test_macos_by_name(self):
        with mock.patch.object(network.sys, "platform", "darwin"):
            self.assertEqual(network.real_cards({"lo0", "en0", "en5", "utun3", "awdl0", "llw0", "bridge100", "ap1"}),
                             {"en0", "en5"})


if __name__ == "__main__":
    unittest.main()
