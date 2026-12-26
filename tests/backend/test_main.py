import asyncio
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import sys

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import main  # noqa: E402
from main import (  # noqa: E402
    Plugin,
    build_clean_env,
    parse_detect_output,
    parse_vcp_brightness,
    percent_to_raw,
    raw_to_percent,
    sanitize_settings,
)


class TestParsersAndHelpers(unittest.TestCase):
    def test_parse_real_ddcutil_3_terse_output(self):
        sample = """Display 1
   I2C bus:          /dev/i2c-8
   DRM connector:    card0-HDMI-A-3
   drm_connector_id: 544
   Monitor:          GSM:LG HDR 4K:104NTMXEZ739
"""
        displays = parse_detect_output(sample)
        self.assertEqual(len(displays), 1)
        d = displays[0]
        self.assertEqual(d["bus"], 8)
        self.assertEqual(d["display_number"], 1)
        self.assertEqual(d["name"], "LG HDR 4K")
        self.assertEqual(d["manufacturer"], "GSM")
        self.assertEqual(d["model"], "LG HDR 4K")
        self.assertEqual(d["serial"], "104NTMXEZ739")
        self.assertEqual(d["drm_connector"], "HDMI-A-3")
        self.assertEqual(d["id"], "GSM:LG HDR 4K:104NTMXEZ739")

    def test_parse_skips_invalid_displays_and_handles_multiple(self):
        sample = """Invalid display
   I2C bus:          /dev/i2c-2
   DRM connector:    card0-eDP-1
   Monitor:          BOE:Internal Panel:00000000

Display 1
   I2C bus:          /dev/i2c-5
   DRM connector:    card1-DP-1
   Monitor:          DEL:DELL U2723QE:ABCD1234

Invalid display
   I2C bus:          /dev/i2c-6
   DRM connector:    card1-HDMI-A-1
   Monitor:          SAM:Unsupported TV:9999

Display 2
   I2C bus:          /dev/i2c-9
   DRM connector:    card1-HDMI-A-2
   Monitor:          SAM:S95C:Unspecified
"""
        displays = parse_detect_output(sample)
        self.assertEqual(len(displays), 2)
        self.assertEqual(displays[0]["bus"], 5)
        self.assertEqual(displays[0]["name"], "DELL U2723QE")
        self.assertEqual(displays[1]["bus"], 9)
        self.assertEqual(displays[1]["name"], "S95C")
        # Serial was Unspecified -> should fall back to connector-based stable ID
        self.assertEqual(displays[1]["id"], "card1-HDMI-A-2:SAM:S95C")

    def test_parse_deduplicates_buses_and_handles_missing_model(self):
        sample = """Display 1
   I2C bus:          /dev/i2c-4
   DRM connector:    card0-HDMI-A-1
   Monitor:          ::

Display 2
   I2C bus:          /dev/i2c-4
   DRM connector:    card0-HDMI-A-1
   Monitor:          DUP:Duplicate:123
"""
        displays = parse_detect_output(sample)
        self.assertEqual(len(displays), 1)
        self.assertEqual(displays[0]["bus"], 4)
        self.assertEqual(displays[0]["name"], "HDMI-A-1 (Bus 4)")

    def test_parse_vcp_brightness_terse_and_verbose(self):
        self.assertEqual(parse_vcp_brightness("VCP 10 C 45 100\n"), (45, 100))
        self.assertEqual(parse_vcp_brightness("VCP 10 C 128 255"), (128, 255))
        verbose = "VCP code 0x10 (Brightness                    ): current value =    72, max value =   100\n"
        self.assertEqual(parse_vcp_brightness(verbose), (72, 100))
        self.assertIsNone(parse_vcp_brightness("VCP 10 C 0 0"))
        self.assertIsNone(parse_vcp_brightness("DDC communication failed"))

    def test_percent_raw_conversion(self):
        self.assertEqual(raw_to_percent(45, 100), 45)
        self.assertEqual(raw_to_percent(128, 255), 50)
        self.assertEqual(percent_to_raw(50, 255), 128)
        self.assertEqual(percent_to_raw(100, 255), 255)
        self.assertEqual(percent_to_raw(0, 255), 0)
        self.assertEqual(percent_to_raw(150, 100), 100)
        self.assertEqual(percent_to_raw(-10, 100), 0)

    def test_sanitize_settings_guards_all_fields(self):
        bad = {
            "inject_in_qam": "yes",
            "step_size": 7,
            "sleep_multiplier": float("nan"),
            "min_brightness": 95,
            "max_brightness": 50,
            "enabled_displays": {"ok": False, 123: True, "badval": "nope"},
        }
        clean = sanitize_settings(bad)
        self.assertTrue(clean["inject_in_qam"])  # invalid string ignored -> default True
        self.assertEqual(clean["step_size"], 5)  # snapped to closest valid step
        self.assertEqual(clean["sleep_multiplier"], 0.5)
        self.assertLess(clean["min_brightness"], clean["max_brightness"])
        self.assertEqual(clean["enabled_displays"], {"ok": False})

    def test_build_clean_env_sanitizes_ld_library_path(self):
        with patch.dict(
            os.environ,
            {
                "LD_LIBRARY_PATH": "/tmp/_MEI12345",
                "LD_LIBRARY_PATH_ORIG": "/usr/local/lib",
                "LC_ALL": "es_ES.UTF-8",
            },
            clear=False,
        ):
            env = build_clean_env()
            self.assertEqual(env["LD_LIBRARY_PATH"], "/usr/local/lib")
            self.assertNotIn("LD_LIBRARY_PATH_ORIG", env)
            self.assertEqual(env["LC_ALL"], "C")

        with patch.dict(
            os.environ,
            {"LD_LIBRARY_PATH": "/tmp/_MEI12345"},
            clear=False,
        ):
            os.environ.pop("LD_LIBRARY_PATH_ORIG", None)
            env = build_clean_env()
            self.assertNotIn("LD_LIBRARY_PATH", env)


class TestPluginAsyncBehavior(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.plugin = Plugin(settings_dir=Path(self.tmpdir.name))
        self.plugin._ddcutil_path = "/usr/bin/ddcutil"
        self.plugin._ddcutil_version = "3.0.2"

    async def asyncTearDown(self):
        await self.plugin._unload()
        self.tmpdir.cleanup()

    async def test_refresh_and_coalesced_set_brightness(self):
        set_calls = []

        async def fake_run(args, timeout=8.0):
            if "detect" in args:
                return (
                    0,
                    """Display 1
   I2C bus:          /dev/i2c-8
   DRM connector:    card0-HDMI-A-3
   Monitor:          GSM:LG HDR 4K:104NTMXEZ739
""",
                    "",
                )
            if "getvcp" in args:
                return (0, "VCP 10 C 45 100\n", "")
            if "setvcp" in args:
                val = int(args[args.index("10") + 1])
                set_calls.append(val)
                await asyncio.sleep(0.03)  # simulate real I2C latency
                return (0, "", "")
            return (0, "", "")

        self.plugin._run_command = fake_run  # type: ignore[method-assign]
        status = await self.plugin.refresh_displays()
        self.assertEqual(len(status["displays"]), 1)
        self.assertEqual(status["displays"][0]["brightness"], 45)

        # Rapidly push 40 updates like holding D-pad Right
        for v in range(46, 86):
            res = await self.plugin.set_brightness(8, v)
            self.assertTrue(res["ok"])
            self.assertEqual(res["brightness"], v)

        await self.plugin._flush_bus_workers(timeout=3.0)

        # Must coalesce dramatically AND end on exact final target (85)
        self.assertLess(len(set_calls), 10)
        self.assertEqual(set_calls[-1], 85)
        self.assertEqual(self.plugin._displays[8]["brightness"], 85)

    async def test_transient_retry_and_old_ddcutil_flag_fallback(self):
        attempts = {"count": 0}

        async def fake_run(args, timeout=8.0):
            if "detect" in args:
                return (
                    0,
                    "Display 1\n   I2C bus: /dev/i2c-3\n   Monitor: SAM:TV:SER1\n",
                    "",
                )
            if "getvcp" in args:
                if "--sleep-multiplier" in args:
                    return (1, "", "Unknown option: --sleep-multiplier")
                return (0, "VCP 10 C 60 100\n", "")
            if "setvcp" in args:
                attempts["count"] += 1
                if attempts["count"] == 1:
                    return (1, "", "DDCRC_DDC_DATA transient error")
                return (0, "", "")
            return (0, "", "")

        self.plugin._run_command = fake_run  # type: ignore[method-assign]
        status = await self.plugin.refresh_displays()
        self.assertEqual(status["displays"][0]["brightness"], 60)

        await self.plugin.set_brightness(3, 75)
        await self.plugin._flush_bus_workers(timeout=3.0)
        self.assertEqual(attempts["count"], 2)
        self.assertIsNone(self.plugin._displays[3]["error"])

    async def test_multi_display_sync_and_disabled_skip(self):
        set_by_bus = {}

        async def fake_run(args, timeout=8.0):
            if "detect" in args:
                return (
                    0,
                    """Display 1
   I2C bus: /dev/i2c-4
   Monitor: DEL:MonA:AAA

Display 2
   I2C bus: /dev/i2c-7
   Monitor: LG:MonB:BBB

Display 3
   I2C bus: /dev/i2c-9
   Monitor: NO:NoDDC:CCC
""",
                    "",
                )
            if "getvcp" in args:
                bus = int(args[args.index("--bus") + 1])
                if bus == 9:
                    return (1, "", "Unsupported feature")
                return (0, "VCP 10 C 50 100\n", "")
            if "setvcp" in args:
                bus = int(args[args.index("--bus") + 1])
                val = int(args[args.index("10") + 1])
                set_by_bus[bus] = val
                return (0, "", "")
            return (0, "", "")

        self.plugin._run_command = fake_run  # type: ignore[method-assign]
        await self.plugin.refresh_displays()
        self.assertFalse(self.plugin._displays[9]["ddc_supported"])

        # Disable MonB
        await self.plugin.update_settings({"enabled_displays": {"LG:MonB:BBB": False}})
        res = await self.plugin.set_all_brightness(80)
        await self.plugin._flush_bus_workers(timeout=3.0)

        self.assertTrue(res["ok"])
        self.assertEqual(set_by_bus, {4: 80})

    async def test_settings_persistence_and_bounds(self):
        await self.plugin.update_settings(
            {"min_brightness": 10, "max_brightness": 90, "step_size": 10, "inject_in_qam": False}
        )
        # Reload in a fresh Plugin instance
        p2 = Plugin(settings_dir=Path(self.tmpdir.name))
        p2._load_settings()
        self.assertEqual(p2._settings["min_brightness"], 10)
        self.assertEqual(p2._settings["max_brightness"], 90)
        self.assertEqual(p2._settings["step_size"], 10)
        self.assertFalse(p2._settings["inject_in_qam"])

        # Invalid bus rejected cleanly
        res = await self.plugin.set_brightness("not-a-bus", 50)  # type: ignore[arg-type]
        self.assertFalse(res["ok"])

        await p2._unload()

    async def test_live_readonly_ddcutil_if_available(self):
        """Read-only smoke test against real ddcutil on this machine (never writes brightness)."""
        real_plugin = Plugin(settings_dir=Path(self.tmpdir.name))
        try:
            if not real_plugin._find_ddcutil():
                self.skipTest("ddcutil not installed on host")
            status = await real_plugin.refresh_displays()
            self.assertTrue(status["ddcutil_available"])
            self.assertEqual(status["plugin_version"], "1.0.0")
            for disp in status["displays"]:
                if disp["ddc_supported"]:
                    self.assertGreaterEqual(disp["brightness"], 0)
                    self.assertLessEqual(disp["brightness"], 100)
        finally:
            await real_plugin._unload()


if __name__ == "__main__":
    unittest.main()
