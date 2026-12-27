import asyncio
import io
import json
import os
import stat
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import sys

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import main  # noqa: E402
from main import (  # noqa: E402
    ALLOWED_DOWNLOAD_HOSTS,
    EDID_MAGIC,
    PLUGIN_NAME,
    Plugin,
    build_clean_env,
    build_ddc_get_vcp_packet,
    build_ddc_set_vcp_packet,
    build_verified_ssl_context,
    find_ca_bundle,
    install_staged_update,
    is_newer_version,
    parse_bus_id,
    parse_ddc_vcp_reply,
    parse_detect_output,
    parse_edid,
    parse_semver,
    parse_vcp_brightness,
    percent_to_raw,
    raw_to_percent,
    sanitize_settings,
    validate_and_extract_update_zip,
    validate_https_url,
)


def _make_fake_edid(mfg: str = "GSM", model: str = "LG HDR 4K", serial: str = "104NTMXEZ739") -> bytes:
    buf = bytearray(128)
    buf[0:8] = EDID_MAGIC
    c1 = ord(mfg[0]) - 64
    c2 = ord(mfg[1]) - 64
    c3 = ord(mfg[2]) - 64
    raw_mfg = (c1 << 10) | (c2 << 5) | c3
    buf[8] = (raw_mfg >> 8) & 0xFF
    buf[9] = raw_mfg & 0xFF

    buf[54:59] = bytes([0, 0, 0, 0xFC, 0])
    buf[59:72] = (model + "\n").encode("ascii")[:13].ljust(13, b" ")

    buf[72:77] = bytes([0, 0, 0, 0xFF, 0])
    buf[77:90] = (serial + "\n").encode("ascii")[:13].ljust(13, b" ")
    return bytes(buf)


def _make_ddc_reply(cur: int, max_val: int, vcp: int = 0x10, result: int = 0x00) -> bytes:
    body = [
        0x6E,
        0x88,
        0x02,
        result,
        vcp,
        0x00,
        (max_val >> 8) & 0xFF,
        max_val & 0xFF,
        (cur >> 8) & 0xFF,
        cur & 0xFF,
    ]
    chk = 0x50
    for b in body:
        chk ^= b
    return bytes(body + [chk & 0xFF])


def _make_valid_update_zip(
    version: str = "1.3.0",
    plugin_name: str = PLUGIN_NAME,
    main_py: str = "PLUGIN_VERSION = '1.3.0'\nclass Plugin:\n    pass\n",
    extra_entries: list | None = None,
) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "decky-brightness-control/plugin.json",
            json.dumps({"name": plugin_name, "api_version": 1, "flags": ["root"]}),
        )
        zf.writestr(
            "decky-brightness-control/package.json",
            json.dumps({"name": "decky-brightness-control", "version": version}),
        )
        zf.writestr("decky-brightness-control/main.py", main_py)
        zf.writestr(
            "decky-brightness-control/dist/index.js",
            f'const manifest = {{"name":"{plugin_name}"}};\n' + ("// valid bundle\n" * 10),
        )
        for item in extra_entries or []:
            if isinstance(item, tuple) and len(item) == 2:
                zf.writestr(item[0], item[1])
            elif isinstance(item, tuple) and len(item) == 3:
                zi = zipfile.ZipInfo(item[0])
                zi.external_attr = item[2]
                zf.writestr(zi, item[1])
    return buf.getvalue()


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
        self.assertEqual(d["name"], "LG HDR 4K")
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
        self.assertEqual(displays[1]["bus"], 9)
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
        self.assertEqual(displays[0]["name"], "HDMI-A-1 (Bus 4)")

    def test_parse_vcp_brightness_terse_and_verbose(self):
        self.assertEqual(parse_vcp_brightness("VCP 10 C 45 100\n"), (45, 100))
        self.assertEqual(parse_vcp_brightness("VCP 10 C 128 255"), (128, 255))
        verbose = "VCP code 0x10 (Brightness): current value = 72, max value = 100\n"
        self.assertEqual(parse_vcp_brightness(verbose), (72, 100))
        self.assertIsNone(parse_vcp_brightness("VCP 10 C 0 0"))
        self.assertIsNone(parse_vcp_brightness("DDC communication failed"))

    def test_edid_and_native_ddc_packet_helpers(self):
        edid = _make_fake_edid("GSM", "LG HDR 4K", "104NTMXEZ739")
        self.assertEqual(
            parse_edid(edid), {"manufacturer": "GSM", "model": "LG HDR 4K", "serial": "104NTMXEZ739"}
        )
        self.assertIsNone(parse_edid(b"\x00" * 128))
        self.assertEqual(
            build_ddc_get_vcp_packet(0x10),
            bytes([0x51, 0x82, 0x01, 0x10, 0x6E ^ 0x51 ^ 0x82 ^ 0x01 ^ 0x10]),
        )
        self.assertEqual(
            build_ddc_set_vcp_packet(0x10, 75),
            bytes([0x51, 0x84, 0x03, 0x10, 0x00, 75, 0x6E ^ 0x51 ^ 0x84 ^ 0x03 ^ 0x10 ^ 75]),
        )
        valid_reply = _make_ddc_reply(45, 100)
        self.assertEqual(parse_ddc_vcp_reply(valid_reply), (45, 100))
        self.assertIsNone(parse_ddc_vcp_reply(_make_ddc_reply(45, 100, result=0x01)))
        corrupt = bytearray(valid_reply)
        corrupt[-1] ^= 0xFF
        self.assertIsNone(parse_ddc_vcp_reply(bytes(corrupt)))

    def test_security_input_validation_and_semver(self):
        # Reject booleans (subclass of int in Python!) and out-of-range I2C buses
        self.assertIsNone(parse_bus_id(True))
        self.assertIsNone(parse_bus_id(False))
        self.assertIsNone(parse_bus_id(-1))
        self.assertIsNone(parse_bus_id(256))
        self.assertIsNone(parse_bus_id("8;rm -rf /"))
        self.assertEqual(parse_bus_id(8), 8)
        self.assertEqual(parse_bus_id("8"), 8)

        # SSL context must always enforce strict verification + TLSv1.2+
        ctx = build_verified_ssl_context()
        self.assertTrue(ctx.check_hostname)
        self.assertEqual(ctx.verify_mode, main.ssl.CERT_REQUIRED)
        ca = find_ca_bundle()
        if ca is not None:
            self.assertTrue(os.path.isfile(ca))

        # Semver checks
        self.assertEqual(parse_semver("v1.2.0"), (1, 2, 0))
        self.assertTrue(is_newer_version("v1.2.1", "1.2.0"))
        self.assertTrue(is_newer_version("2.0.0", "1.2.0"))
        self.assertFalse(is_newer_version("1.2.0", "1.2.0"))
        self.assertFalse(is_newer_version("1.1.9", "1.2.0"))

        # URL allowlist security checks
        self.assertEqual(
            validate_https_url("https://github.com/Cyangata/Decky-Brightness-Control", ALLOWED_DOWNLOAD_HOSTS),
            "https://github.com/Cyangata/Decky-Brightness-Control",
        )
        for bad_url in (
            "http://github.com/Cyangata/Decky-Brightness-Control",
            "file:///etc/passwd",
            "https://evil.example.com/release.zip",
            "https://127.0.0.1/release.zip",
            "https://user:pass@github.com/repo",
            "https://github.com/repo\nInjected: header",
        ):
            with self.assertRaises(ValueError):
                validate_https_url(bad_url, ALLOWED_DOWNLOAD_HOSTS)

    def test_update_zip_security_defenses(self):
        with tempfile.TemporaryDirectory() as td:
            staging = Path(td)
            # 1. Zip-Slip path traversal must be rejected
            evil_traversal = _make_valid_update_zip(
                extra_entries=[("decky-brightness-control/../../pwned.txt", "bad")]
            )
            with self.assertRaises(ValueError):
                validate_and_extract_update_zip(evil_traversal, staging / "s1")

            # 2. Symlink entry in ZIP must be rejected
            evil_symlink = _make_valid_update_zip(
                extra_entries=[("decky-brightness-control/link", "/etc/passwd", (stat.S_IFLNK | 0o777) << 16)]
            )
            with self.assertRaises(ValueError):
                validate_and_extract_update_zip(evil_symlink, staging / "s2")

            # 3. Wrong plugin name must be rejected
            wrong_name = _make_valid_update_zip(plugin_name="Some Other Plugin")
            with self.assertRaises(ValueError):
                validate_and_extract_update_zip(wrong_name, staging / "s3")

            # 4. Syntax-broken main.py must be rejected before touching installed files
            broken_py = _make_valid_update_zip(main_py="def broken(:\n    pass\n")
            with self.assertRaises(SyntaxError):
                validate_and_extract_update_zip(broken_py, staging / "s4")

            # 5. Valid archive extracts cleanly and installs atomically into verified target dir
            valid_zip = _make_valid_update_zip(version="1.3.0")
            staged_root, new_ver = validate_and_extract_update_zip(valid_zip, staging / "s5")
            self.assertEqual(new_ver, "1.3.0")

            target_dir = staging / "installed"
            target_dir.mkdir()
            (target_dir / "plugin.json").write_text(
                json.dumps({"name": PLUGIN_NAME, "api_version": 1}), encoding="utf-8"
            )
            updated = install_staged_update(staged_root, target_dir)
            self.assertIn("main.py", updated)
            self.assertIn("dist/index.js", updated)
            self.assertEqual(
                json.loads((target_dir / "package.json").read_text())["version"], "1.3.0"
            )

            # 6. Refuses to overwrite unrelated plugin directory
            unrelated_dir = staging / "unrelated"
            unrelated_dir.mkdir()
            (unrelated_dir / "plugin.json").write_text(
                json.dumps({"name": "Unrelated Plugin", "api_version": 1}), encoding="utf-8"
            )
            with self.assertRaises(ValueError):
                install_staged_update(staged_root, unrelated_dir)

    def test_percent_raw_conversion_and_settings_caps(self):
        self.assertEqual(raw_to_percent(128, 255), 50)
        self.assertEqual(percent_to_raw(50, 255), 128)
        huge_enabled = {f"disp-{i}": True for i in range(150)}
        clean = sanitize_settings(
            {
                "inject_in_qam": "yes",
                "step_size": 7,
                "sleep_multiplier": float("nan"),
                "min_brightness": 95,
                "max_brightness": 50,
                "enabled_displays": huge_enabled,
            }
        )
        self.assertTrue(clean["inject_in_qam"])
        self.assertEqual(clean["step_size"], 5)
        self.assertEqual(len(clean["enabled_displays"]), 64)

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


class TestPluginAsyncBehavior(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.settings_dir = Path(self.tmpdir.name) / "settings"
        self.plugin_dir = Path(self.tmpdir.name) / "plugin"
        self.plugin_dir.mkdir(parents=True)
        (self.plugin_dir / "plugin.json").write_text(
            json.dumps({"name": PLUGIN_NAME, "api_version": 1}), encoding="utf-8"
        )
        self.plugin = Plugin(settings_dir=self.settings_dir, plugin_dir=self.plugin_dir)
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
                await asyncio.sleep(0.03)
                return (0, "", "")
            return (0, "", "")

        self.plugin._run_command = fake_run  # type: ignore[method-assign]
        status = await self.plugin.refresh_displays()
        self.assertEqual(status["backend_mode"], "ddcutil")
        self.assertEqual(status["displays"][0]["brightness"], 45)

        for v in range(46, 86):
            res = await self.plugin.set_brightness(8, v)
            self.assertTrue(res["ok"])

        await self.plugin._flush_bus_workers(timeout=3.0)
        self.assertLess(len(set_calls), 10)
        self.assertEqual(set_calls[-1], 85)

    async def test_settings_file_mode_0600_and_symlink_rejection(self):
        await self.plugin.update_settings({"min_brightness": 10, "max_brightness": 90})
        mode = stat.S_IMODE((self.settings_dir / "settings.json").stat().st_mode)
        self.assertEqual(mode, 0o600)

        # Reject bool bus ID
        res = await self.plugin.set_brightness(True, 50)  # type: ignore[arg-type]
        self.assertFalse(res["ok"])

        # Refuse saving to a symlinked settings.json
        decoy = Path(self.tmpdir.name) / "decoy.txt"
        decoy.write_text("KEEP", encoding="utf-8")
        (self.settings_dir / "settings.json").unlink()
        (self.settings_dir / "settings.json").symlink_to(decoy)
        await self.plugin.update_settings({"step_size": 10})
        self.assertEqual(decoy.read_text(encoding="utf-8"), "KEEP")

    async def test_self_updater_end_to_end_mocked(self):
        valid_zip = _make_valid_update_zip(version="1.3.0")
        release_json = json.dumps(
            {
                "tag_name": "v1.3.0",
                "name": "Decky Brightness Control (v1.3.0)",
                "draft": False,
                "prerelease": False,
                "assets": [
                    {
                        "name": "Decky.Brightness.Control.zip",
                        "size": len(valid_zip),
                        "browser_download_url": "https://github.com/Cyangata/Decky-Brightness-Control/releases/download/v1.3.0/Decky.Brightness.Control.zip",
                    }
                ],
            }
        ).encode("utf-8")

        def fake_get(url, allowed_hosts, max_bytes, timeout=20.0, accept=""):
            if url.endswith("/releases/latest"):
                return release_json
            if url.endswith(".zip"):
                return valid_zip
            raise AssertionError(f"Unexpected URL: {url}")

        with patch.object(main, "https_get_bytes", side_effect=fake_get):
            check = await self.plugin.check_for_updates()
            self.assertTrue(check["ok"])
            self.assertTrue(check["update_available"])
            self.assertEqual(check["latest_version"], "1.3.0")

            installed = await self.plugin.install_latest_update()
            self.assertTrue(installed["ok"])
            self.assertEqual(installed["installed_version"], "1.3.0")
            self.assertTrue(installed["reload_required"])
            self.assertEqual(
                json.loads((self.plugin_dir / "package.json").read_text())["version"], "1.3.0"
            )

    async def test_native_i2c_fallback_when_ddcutil_missing(self):
        native_plugin = Plugin(settings_dir=self.settings_dir, plugin_dir=self.plugin_dir)
        writes = []
        try:
            with (
                patch.object(native_plugin, "_find_ddcutil", return_value=None),
                patch.object(native_plugin, "_list_i2c_buses", return_value=[2, 8]),
                patch.object(
                    main,
                    "_map_drm_connectors_by_bus",
                    return_value={2: "card0-eDP-1", 8: "card0-HDMI-A-3"},
                ),
                patch.object(
                    main,
                    "_native_i2c_read_edid_sync",
                    side_effect=lambda bus: _make_fake_edid("GSM", "LG HDR 4K", "SER8") if bus == 8 else None,
                ),
                patch.object(
                    main,
                    "_native_i2c_get_vcp_sync",
                    side_effect=lambda bus, mult=0.5: (62, 100) if bus == 8 else None,
                ),
                patch.object(
                    main,
                    "_native_i2c_set_vcp_sync",
                    side_effect=lambda bus, val, mult=0.5: (writes.append((bus, val)) or True, ""),
                ),
            ):
                status = await native_plugin.refresh_displays()
                self.assertEqual(status["backend_mode"], "native_i2c")
                self.assertEqual(len(status["displays"]), 1)
                self.assertEqual(status["displays"][0]["brightness"], 62)

                res = await native_plugin.set_brightness(8, 35)
                self.assertTrue(res["ok"])
                await native_plugin._flush_bus_workers(timeout=3.0)
                self.assertEqual(writes, [(8, 35)])
        finally:
            await native_plugin._unload()

    async def test_live_readonly_ddcutil_and_native_i2c_match(self):
        """Read-only smoke test comparing ddcutil and pure-Python native I2C against real hardware."""
        real_plugin = Plugin(settings_dir=self.settings_dir, plugin_dir=self.plugin_dir)
        try:
            if not real_plugin._find_ddcutil():
                self.skipTest("ddcutil not installed on host")
            status_ddc = await real_plugin.refresh_displays()
            self.assertEqual(status_ddc["plugin_version"], "1.2.1")
            self.assertEqual(status_ddc["backend_mode"], "ddcutil")

            native_plugin = Plugin(settings_dir=self.settings_dir, plugin_dir=self.plugin_dir)
            try:
                with patch.object(native_plugin, "_find_ddcutil", return_value=None):
                    status_native = await native_plugin.refresh_displays()
                self.assertEqual(status_native["backend_mode"], "native_i2c")
                ddc_supported = [d for d in status_ddc["displays"] if d["ddc_supported"]]
                native_supported = [d for d in status_native["displays"] if d["ddc_supported"]]
                self.assertEqual(len(native_supported), len(ddc_supported))
                for d_ddc, d_nat in zip(ddc_supported, native_supported):
                    self.assertEqual(d_nat["bus"], d_ddc["bus"])
                    self.assertEqual(d_nat["brightness"], d_ddc["brightness"])
            finally:
                await native_plugin._unload()
        finally:
            await real_plugin._unload()


if __name__ == "__main__":
    unittest.main()
