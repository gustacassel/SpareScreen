import contextlib
import io
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sparescreen import sensors

FIXTURES = Path(__file__).parent / "fixtures"
MB = 1024 ** 2


def _lhm_response():
    return io.BytesIO((FIXTURES / "lhm.json").read_bytes())


class NumberParsingTest(unittest.TestCase):
    def test_number_handles_both_decimal_separators(self):
        self.assertEqual(sensors._number("45,3 °C"), 45.3)
        self.assertEqual(sensors._number("45.3 °C"), 45.3)
        self.assertIsNone(sensors._number("[N/A]"))
        self.assertIsNone(sensors._number(None))

    def test_values_with_units(self):
        self.assertEqual(sensors._with_unit("512,0 KB/s", sensors._RATE_UNITS), 512 * 1024)
        self.assertEqual(sensors._with_unit("6144,0 MB", sensors._SIZE_UNITS), 6144 * MB)
        self.assertIsNone(sensors._with_unit("-", sensors._SIZE_UNITS))


class LibreHardwareMonitorTest(unittest.TestCase):
    def read(self):
        with mock.patch.object(sensors.urllib.request, "urlopen", return_value=_lhm_response()):
            return sensors.LibreHardwareMonitor().read()

    def test_cpu(self):
        cpu = self.read()["cpu"]
        self.assertEqual(cpu["temp"], 61.5)  # Tctl/Tdie is preferred over the CCD sensors
        self.assertEqual(cpu["power"], 72.4)
        self.assertEqual(cpu["clock"], 4500.0)
        self.assertEqual(cpu["clock_max"], 5400.0)  # "Effective" clocks are ignored

    def test_prefers_dedicated_gpu_over_integrated(self):
        gpu, integrated = self.read()["gpus"]
        self.assertTrue(integrated["integrated"])
        self.assertEqual(gpu["name"], "Radeon RX 7800 XT")
        self.assertEqual(gpu["percent"], 88.0)
        self.assertEqual(gpu["temp"], 58.0)
        self.assertEqual(gpu["power"], 210.5)
        self.assertEqual(gpu["mem_used"], 6144 * MB)
        self.assertEqual(gpu["mem_total"], 16368 * MB)
        self.assertEqual(gpu["clock"], 2430.0)
        self.assertEqual(gpu["fan"], 42.0)
        self.assertFalse(gpu["integrated"])

    def test_fans_hide_empty_headers_and_keep_gpu_fan(self):
        fans = {f["name"]: f for f in self.read()["fans"]}
        self.assertEqual(set(fans), {"Fan 1", "Fan 3", "GPU"})  # Fan 2 is at 0 rpm
        self.assertIsNone(fans["Fan 1"]["percent"])  # "-" means not controllable
        self.assertEqual(fans["Fan 3"]["percent"], 65.0)
        self.assertTrue(fans["GPU"]["gpu"])
        self.assertEqual(fans["GPU"]["rpm"], 1650.0)

    def test_drives(self):
        (drive,) = self.read()["drives"]
        self.assertEqual(drive["name"], "Example NVMe SSD")
        self.assertEqual(drive["temp"], 39.0)
        self.assertEqual(drive["read"], 1.5 * MB)

    def test_unreachable_server_backs_off(self):
        lhm = sensors.LibreHardwareMonitor()
        with mock.patch.object(sensors.urllib.request, "urlopen", side_effect=OSError) as urlopen:
            self.assertIsNone(lhm.read())
            self.assertIsNone(lhm.read())
        self.assertEqual(urlopen.call_count, 1)  # the second read waits instead of retrying


CARD = "NVIDIA GeForce RTX 4070, 35, 52, 2048, 12282, 80.50, [N/A], 1800, 10501\n"
SECOND = "NVIDIA RTX A2000, 5, 40, 512, 6138, 12.10, 30, 210, 405\n"
LIMITS = """
Attached GPUs                             : 2
GPU 00000000:01:00.0
    Temperature
        GPU Slowdown Temp                 : 95 C

GPU 00000000:41:00.0
    Temperature
        GPU Current T.Limit Temp          : 50 C
"""


class NvidiaGpuTest(unittest.TestCase):
    def setUp(self):
        self.gpu = sensors.NvidiaGpu()
        self.gpu.exe = "nvidia-smi"

    def read(self, cards, limits=""):
        """One reading, with `cards` and `limits` (text, or an error) as nvidia-smi's answers."""
        def run(args, **kwargs):
            answer = limits if "-q" in args else cards
            if isinstance(answer, Exception):
                raise answer
            code, out = answer if isinstance(answer, tuple) else (0, answer)
            return subprocess.CompletedProcess([], code, stdout=out, stderr="")

        with mock.patch.object(sensors.subprocess, "run", side_effect=run) as self.run_mock, \
                contextlib.redirect_stdout(io.StringIO()) as self.printed:
            return self.gpu.read()

    def test_parses_nvidia_smi_output(self):
        (data,) = self.read(CARD)
        self.assertEqual(data["name"], "RTX 4070")
        self.assertEqual(data["percent"], 35.0)
        self.assertEqual(data["mem_total"], 12282 * MB)
        self.assertIsNone(data["fan"])
        self.assertIsNone(data["temp_limit"])
        self.assertEqual(data["mem_clock"], 10501.0)

    def test_every_card_with_its_own_limit(self):
        first, second = self.read(CARD + SECOND, LIMITS)
        self.assertEqual([first["name"], second["name"]], ["RTX 4070", "RTX A2000"])
        self.assertEqual([first["temp_limit"], second["temp_limit"]], [95, 90])

    def test_an_odd_line_does_not_move_the_limits(self):
        (card,) = self.read("Unable to determine the device handle\n" + SECOND, LIMITS)
        self.assertEqual((card["name"], card["temp_limit"]), ("RTX A2000", 90))
        self.assertEqual(self.read("something, else\n"), [])

    def test_limits_that_cannot_be_matched_to_a_card(self):
        self.assertEqual([c["temp_limit"] for c in self.read(CARD + SECOND, "GPU Slowdown Temp : 95 C")], [None, None])

    def test_missing_tool(self):
        self.gpu.exe = None
        self.assertEqual(self.gpu.read(), [])

    def test_a_hung_or_failing_tool_is_left_alone_for_a_while(self):
        for trouble in (subprocess.TimeoutExpired("nvidia-smi", 5), OSError("gone"), (9, "driver not loaded")):
            self.gpu = sensors.NvidiaGpu()
            self.gpu.exe = "nvidia-smi"
            self.assertEqual(self.read(trouble), [])
            self.assertIn("[nvidia-smi] failing:", self.printed.getvalue())
            self.assertEqual(self.read(CARD), [])
            self.run_mock.assert_not_called()
            self.gpu._down_until = 0
            self.assertEqual(len(self.read(CARD)), 1)

    def test_trouble_reading_the_limits_keeps_the_card(self):
        (card,) = self.read(CARD, subprocess.TimeoutExpired("nvidia-smi", 5))
        self.assertEqual(card["percent"], 35.0)
        self.assertEqual(len(self.read(CARD)), 1)
        self.assertEqual(self.run_mock.call_count, 1)  # the limits wait their minute


class LinuxAmdGpuTest(unittest.TestCase):
    def test_reads_amdgpu_sysfs(self):
        with tempfile.TemporaryDirectory() as drm:
            dev = os.path.join(drm, "card0", "device")
            hwmon = os.path.join(dev, "hwmon", "hwmon3")
            os.makedirs(hwmon)
            files = {
                os.path.join(dev, "gpu_busy_percent"): "42\n",
                os.path.join(dev, "mem_info_vram_used"): str(2 * 1024 ** 3),
                os.path.join(dev, "mem_info_vram_total"): str(8 * 1024 ** 3),
                os.path.join(dev, "product_name"): "AMD Radeon RX 6600\n",
                os.path.join(dev, "pp_dpm_sclk"): "0: 500Mhz\n1: 2100Mhz *\n",
                os.path.join(hwmon, "temp1_input"): "55000\n",
                os.path.join(hwmon, "power1_average"): "120000000\n",
                os.path.join(hwmon, "fan1_input"): "1300\n",
            }
            for path, text in files.items():
                with open(path, "w", encoding="utf-8") as f:
                    f.write(text)
            os.makedirs(os.path.join(drm, "card1", "device"))  # another brand's: no gpu_busy_percent
            os.makedirs(os.path.join(drm, "card2", "device"))
            with open(os.path.join(drm, "card2", "device", "gpu_busy_percent"), "w", encoding="utf-8") as f:
                f.write("7\n")
            gpu, second = sensors.linux_amd_gpus(drm)
        self.assertEqual((second["name"], second["percent"]), ("GPU", 7.0))
        self.assertEqual(gpu["name"], "Radeon RX 6600")
        self.assertEqual(gpu["percent"], 42.0)
        self.assertEqual(gpu["temp"], 55.0)
        self.assertEqual(gpu["power"], 120.0)
        self.assertEqual(gpu["clock"], 2100.0)
        self.assertEqual(gpu["fan_rpm"], 1300.0)
        self.assertIsNone(gpu["mem_clock"])  # no pp_dpm_mclk file

    def test_no_amd_card(self):
        with tempfile.TemporaryDirectory() as drm:
            self.assertEqual(sensors.linux_amd_gpus(drm), [])


class SensorsTest(unittest.TestCase):
    def sensors(self, nvidia, **lhm):
        """Sensors with nvidia-smi and LibreHardwareMonitor answering this (or raising it)."""
        def fake(answer):
            return mock.Mock(read=mock.Mock(**{"side_effect" if isinstance(answer, Exception) else "return_value": answer}),
                             hint=None)

        s = sensors.Sensors()
        s.nvidia = fake(nvidia)
        s.lhm = fake(lhm.get("error") or dict({"cpu": {}, "gpus": [], "other_gpus": [], "fans": [], "drives": []}, **lhm))
        return s

    def test_nvidia_smi_wins_over_other_gpu_sources(self):
        radeon = {"name": "Radeon"}
        data = self.sensors([{"name": "from nvidia-smi", "fan": 30.0}, {"name": "second"}],
                            gpus=[{"name": "from LHM"}, radeon], other_gpus=[radeon]).read()
        self.assertEqual(data["gpu"]["name"], "from nvidia-smi")
        self.assertEqual([g["name"] for g in data["gpus"]], ["from nvidia-smi", "second", "Radeon"])
        self.assertEqual([f["name"] for f in data["fans"]], ["GPU"])  # GPU fan added from nvidia-smi
        self.assertIsNone(data["hint"])

    def test_every_card_from_librehardwaremonitor(self):
        data = self.sensors([], gpus=[{"name": "from LHM"}, {"name": "Radeon"}], other_gpus=[{"name": "Radeon"}]).read()
        self.assertEqual(data["gpu"], {"name": "from LHM"})
        self.assertEqual(len(data["gpus"]), 2)

    def test_no_card(self):
        data = self.sensors([]).read()
        self.assertEqual((data["gpu"], data["gpus"]), (None, []))

    def test_one_that_breaks_does_not_take_the_others(self):
        with contextlib.redirect_stdout(io.StringIO()) as printed:
            data = self.sensors(RuntimeError("driver crashed"), cpu={"temp": 50.0}, gpus=[{"name": "from LHM"}]).read()
            self.assertEqual((data["cpu_temp"], data["gpu"]["name"]), (50.0, "from LHM"))
            data = self.sensors([{"name": "RTX"}], error=KeyError("Children")).read()
            self.assertEqual((data["cpu_temp"], data["gpu"]["name"]), (None, "RTX"))
            self.assertEqual(data["hint"], "open LibreHardwareMonitor")
        self.assertIn("driver crashed", printed.getvalue())

    def test_one_that_breaks_on_linux(self):
        with mock.patch.object(sensors.sys, "platform", "linux"), \
                mock.patch.object(sensors.psutil, "cpu_freq", create=True,  # psutil has none on macOS arm64
                                  side_effect=NotImplementedError), \
                mock.patch.object(sensors, "linux_cpu_temp", return_value=44.0), \
                mock.patch.object(sensors, "linux_cpu_limit", return_value=None), \
                mock.patch.object(sensors, "linux_fans", side_effect=OSError("hwmon")), \
                mock.patch.object(sensors, "linux_amd_gpus", return_value=[{"name": "Radeon"}]), \
                contextlib.redirect_stdout(io.StringIO()):
            s = sensors.Sensors()
            s.nvidia = mock.Mock(read=mock.Mock(return_value=[]))
            data = s.read()
        self.assertEqual((data["cpu_temp"], data["cpu_clock"], data["fans"]), (44.0, None, []))
        self.assertEqual(data["gpus"], [{"name": "Radeon"}])

    def test_hint_when_librehardwaremonitor_is_not_running(self):
        s = sensors.Sensors()
        s.lhm = mock.Mock(read=mock.Mock(return_value=None), hint=None)
        s.nvidia = mock.Mock(read=mock.Mock(return_value=[]))
        data = s.read()
        self.assertIsNone(data["cpu_temp"])
        self.assertEqual(data["hint"], "open LibreHardwareMonitor")

    def test_hint_tells_apart_closed_and_web_server_off(self):
        lhm = sensors.LibreHardwareMonitor("http://127.0.0.1:9/data.json")  # nothing listens there
        running = [mock.Mock(info={"name": "LibreHardwareMonitor.exe"})]
        with mock.patch.object(sensors.psutil, "process_iter", return_value=running):
            self.assertIsNone(lhm.read())
        self.assertEqual(lhm.hint, "turn on LibreHardwareMonitor's web server")
        lhm._down_until = 0
        with mock.patch.object(sensors.psutil, "process_iter", return_value=[]):
            lhm.read()
        self.assertEqual(lhm.hint, "open LibreHardwareMonitor")


if __name__ == "__main__":
    unittest.main()
