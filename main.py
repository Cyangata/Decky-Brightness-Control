"""
Decky Brightness Control v1.0.0 - Backend
Controls external monitor and TV brightness via DDC/CI (ddcutil).
Designed for high resilience on non-Steam Deck Linux/SteamOS/Bazzite devices.
"""

from __future__ import annotations

import asyncio
import glob
import json
import logging
import os
import re
import shutil
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

try:
    import decky  # type: ignore

    LOGGER: logging.Logger = decky.logger
    SETTINGS_DIR = Path(decky.DECKY_PLUGIN_SETTINGS_DIR)
except ImportError:
    LOGGER = logging.getLogger("DeckyBrightnessControl")
    if not LOGGER.handlers:
        logging.basicConfig(level=logging.INFO)
    SETTINGS_DIR = Path(
        os.environ.get(
            "DECKY_PLUGIN_SETTINGS_DIR",
            os.path.join(os.path.expanduser("~"), ".config", "decky-brightness-control"),
        )
    )

PLUGIN_VERSION = "1.0.0"

DEFAULT_SETTINGS: Dict[str, Any] = {
    "inject_in_qam": True,
    "sync_all_displays": True,
    "hide_when_no_displays": True,
    "hide_when_native_brightness": False,
    "step_size": 5,
    "sleep_multiplier": 0.5,
    "min_brightness": 0,
    "max_brightness": 100,
    "show_percentage": True,
    "enabled_displays": {},
}

VALID_STEP_SIZES = (1, 2, 5, 10)
DDCUTIL_SEARCH_PATHS = (
    "/usr/bin/ddcutil",
    "/usr/local/bin/ddcutil",
    "/bin/ddcutil",
    "/usr/sbin/ddcutil",
    "/sbin/ddcutil",
)
MODPROBE_SEARCH_PATHS = (
    "/usr/sbin/modprobe",
    "/sbin/modprobe",
    "/usr/bin/modprobe",
    "/bin/modprobe",
)

# Regex patterns for parsing ddcutil outputs across versions (1.x, 2.x, 3.x)
_RE_DISPLAY_HEADER = re.compile(r"^Display\s+(\d+)\s*$", re.IGNORECASE)
_RE_INVALID_HEADER = re.compile(r"^Invalid\s+display\b", re.IGNORECASE)
_RE_I2C_BUS = re.compile(r"I2C\s+bus:\s*/dev/i2c-(\d+)", re.IGNORECASE)
_RE_DRM_CONNECTOR = re.compile(r"DRM\s+connector:\s*(\S+)", re.IGNORECASE)
_RE_TERSE_MONITOR = re.compile(r"Monitor:\s*(.+?)\s*$", re.IGNORECASE)
_RE_VERBOSE_MFG = re.compile(r"Mfg\s+id:\s*([A-Za-z0-9_-]+)", re.IGNORECASE)
_RE_VERBOSE_MODEL = re.compile(r"Model:\s*(.+?)\s*$", re.IGNORECASE)
_RE_VERBOSE_SERIAL = re.compile(r"Serial\s+number:\s*(.+?)\s*$", re.IGNORECASE)

# Terse getvcp: "VCP 10 C 45 100"
_RE_VCP_TERSE = re.compile(
    r"\bVCP\s+(?:0x)?10\s+[A-Za-z]+\s+(\d+)\s+(\d+)\b", re.IGNORECASE
)
# Verbose getvcp: "VCP code 0x10 (Brightness): current value = 45, max value = 100"
_RE_VCP_VERBOSE = re.compile(
    r"current\s+value\s*=\s*(\d+)\s*,\s*max\s+value\s*=\s*(\d+)", re.IGNORECASE
)
_RE_DDCUTIL_VERSION = re.compile(r"ddcutil\s+(\d+\.\d+(?:\.\d+)?)", re.IGNORECASE)


def build_clean_env() -> Dict[str, str]:
    """
    Build a sanitized subprocess environment.
    Decky Loader runs inside a PyInstaller-frozen binary that modifies LD_LIBRARY_PATH.
    Host binaries like ddcutil MUST run with system shared libraries and C locale.
    """
    env = dict(os.environ)
    orig_ld = env.pop("LD_LIBRARY_PATH_ORIG", None)
    if orig_ld:
        env["LD_LIBRARY_PATH"] = orig_ld
    else:
        env.pop("LD_LIBRARY_PATH", None)
    env["LC_ALL"] = "C"
    env["LANG"] = "C"
    env["LANGUAGE"] = "C"
    return env


def clamp_int(value: Any, low: int, high: int, default: int) -> int:
    try:
        num = int(round(float(value)))
    except (TypeError, ValueError):
        return default
    return max(low, min(high, num))


def clamp_float(value: Any, low: float, high: float, default: float) -> float:
    try:
        num = float(value)
    except (TypeError, ValueError):
        return default
    if num != num:  # NaN guard
        return default
    return max(low, min(high, num))


def raw_to_percent(current_value: int, max_value: int) -> int:
    if max_value <= 0:
        return 0
    clamped = max(0, min(max_value, current_value))
    return clamp_int(round((clamped * 100.0) / max_value), 0, 100, 0)


def percent_to_raw(percent: int, max_value: int) -> int:
    if max_value <= 0:
        return 0
    clamped_pct = clamp_int(percent, 0, 100, 50)
    return clamp_int(round((clamped_pct * max_value) / 100.0), 0, max_value, 0)


def _clean_field(text: str) -> str:
    cleaned = text.strip()
    if cleaned.lower() in ("", "unspecified", "none", "null", "0", "00000000", "unknown"):
        return ""
    return cleaned


def _format_connector_name(drm_connector: str) -> str:
    if not drm_connector:
        return ""
    # Convert "card0-HDMI-A-3" -> "HDMI-A-3"
    return re.sub(r"^card\d+-", "", drm_connector.strip())


def parse_detect_output(stdout: str) -> List[Dict[str, Any]]:
    """
    Parse `ddcutil detect --terse` (and standard `ddcutil detect`) output.
    Cleanly skips `Invalid display` blocks and deduplicates by I2C bus.
    """
    displays: List[Dict[str, Any]] = []
    seen_buses: set[int] = set()
    current: Optional[Dict[str, Any]] = None
    in_invalid = False

    def finalize_current() -> None:
        nonlocal current
        if current is None:
            return
        bus = current.get("bus")
        if isinstance(bus, int) and bus >= 0 and bus not in seen_buses:
            seen_buses.add(bus)
            mfg = _clean_field(current.get("manufacturer", ""))
            model = _clean_field(current.get("model", ""))
            serial = _clean_field(current.get("serial", ""))
            connector = current.get("drm_connector", "").strip()
            short_conn = _format_connector_name(connector)

            if model and mfg and not model.upper().startswith(mfg.upper()):
                name = model if len(model) >= 4 else f"{mfg} {model}"
            elif model:
                name = model
            elif mfg and short_conn:
                name = f"{mfg} ({short_conn})"
            elif short_conn:
                name = f"{short_conn} (Bus {bus})"
            else:
                name = f"Display {current['display_number']} (Bus {bus})"

            if serial:
                display_id = f"{mfg}:{model}:{serial}"
            elif connector:
                display_id = f"{connector}:{mfg}:{model}"
            else:
                display_id = f"bus:{bus}"

            displays.append(
                {
                    "id": display_id,
                    "display_number": current["display_number"],
                    "bus": bus,
                    "name": name,
                    "manufacturer": mfg,
                    "model": model,
                    "serial": serial,
                    "drm_connector": short_conn or connector,
                    "brightness": 50,
                    "raw_value": 50,
                    "max_value": 100,
                    "ddc_supported": True,
                    "error": None,
                }
            )
        current = None

    for raw_line in stdout.splitlines():
        line = raw_line.strip()
        if not line:
            continue

        m_disp = _RE_DISPLAY_HEADER.match(line)
        if m_disp:
            finalize_current()
            in_invalid = False
            current = {
                "display_number": int(m_disp.group(1)),
                "bus": None,
                "drm_connector": "",
                "manufacturer": "",
                "model": "",
                "serial": "",
            }
            continue

        if _RE_INVALID_HEADER.match(line):
            finalize_current()
            in_invalid = True
            continue

        if in_invalid or current is None:
            continue

        m_bus = _RE_I2C_BUS.search(line)
        if m_bus:
            current["bus"] = int(m_bus.group(1))
            continue

        m_conn = _RE_DRM_CONNECTOR.search(line)
        if m_conn:
            current["drm_connector"] = m_conn.group(1).strip()
            continue

        m_mon = _RE_TERSE_MONITOR.search(line)
        if m_mon:
            mon_raw = m_mon.group(1).strip()
            parts = mon_raw.split(":")
            if len(parts) >= 3:
                current["manufacturer"] = parts[0].strip()
                current["model"] = parts[1].strip()
                current["serial"] = ":".join(parts[2:]).strip()
            elif len(parts) == 2:
                current["manufacturer"] = parts[0].strip()
                current["model"] = parts[1].strip()
            else:
                current["model"] = mon_raw
            continue

        m_mfg = _RE_VERBOSE_MFG.search(line)
        if m_mfg and not current["manufacturer"]:
            current["manufacturer"] = m_mfg.group(1).strip()
            continue

        m_model = _RE_VERBOSE_MODEL.search(line)
        if m_model and not current["model"]:
            current["model"] = m_model.group(1).strip()
            continue

        m_serial = _RE_VERBOSE_SERIAL.search(line)
        if m_serial and not current["serial"]:
            current["serial"] = m_serial.group(1).strip()
            continue

    finalize_current()
    return displays


def parse_vcp_brightness(stdout: str) -> Optional[Tuple[int, int]]:
    """
    Parse brightness (VCP 0x10) from `ddcutil getvcp 10 --terse` or verbose output.
    Returns (current_value, max_value) or None if unparseable.
    """
    m = _RE_VCP_TERSE.search(stdout)
    if m:
        cur = int(m.group(1))
        mx = int(m.group(2))
        if mx > 0:
            return (max(0, min(mx, cur)), mx)

    m_verbose = _RE_VCP_VERBOSE.search(stdout)
    if m_verbose:
        cur = int(m_verbose.group(1))
        mx = int(m_verbose.group(2))
        if mx > 0:
            return (max(0, min(mx, cur)), mx)

    return None


def sanitize_settings(raw: Any) -> Dict[str, Any]:
    """Validate and sanitize settings dictionary against defaults and safe bounds."""
    result = dict(DEFAULT_SETTINGS)
    result["enabled_displays"] = {}

    if not isinstance(raw, dict):
        return result

    for bool_key in (
        "inject_in_qam",
        "sync_all_displays",
        "hide_when_no_displays",
        "hide_when_native_brightness",
        "show_percentage",
    ):
        if bool_key in raw and isinstance(raw[bool_key], bool):
            result[bool_key] = raw[bool_key]

    if "step_size" in raw:
        step = clamp_int(raw["step_size"], 1, 25, DEFAULT_SETTINGS["step_size"])
        if step not in VALID_STEP_SIZES:
            # Snap to closest valid step size
            step = min(VALID_STEP_SIZES, key=lambda s: abs(s - step))
        result["step_size"] = step

    if "sleep_multiplier" in raw:
        result["sleep_multiplier"] = round(
            clamp_float(raw["sleep_multiplier"], 0.1, 2.0, DEFAULT_SETTINGS["sleep_multiplier"]),
            2,
        )

    min_b = clamp_int(
        raw.get("min_brightness", DEFAULT_SETTINGS["min_brightness"]),
        0,
        90,
        DEFAULT_SETTINGS["min_brightness"],
    )
    max_b = clamp_int(
        raw.get("max_brightness", DEFAULT_SETTINGS["max_brightness"]),
        10,
        100,
        DEFAULT_SETTINGS["max_brightness"],
    )
    if min_b >= max_b:
        min_b = max(0, max_b - 10)
    result["min_brightness"] = min_b
    result["max_brightness"] = max_b

    enabled_raw = raw.get("enabled_displays")
    if isinstance(enabled_raw, dict):
        cleaned_enabled: Dict[str, bool] = {}
        for k, v in enabled_raw.items():
            if isinstance(k, str) and len(k) <= 256 and isinstance(v, bool):
                cleaned_enabled[k] = v
        result["enabled_displays"] = cleaned_enabled

    return result


class Plugin:
    """Decky Loader backend for Decky Brightness Control."""

    def __init__(self, settings_dir: Optional[Path] = None) -> None:
        self._settings_dir: Path = settings_dir or SETTINGS_DIR
        self._settings_file: Path = self._settings_dir / "settings.json"
        self._settings: Dict[str, Any] = dict(DEFAULT_SETTINGS)
        self._settings["enabled_displays"] = {}

        self._ddcutil_path: Optional[str] = None
        self._ddcutil_version: Optional[str] = None
        self._i2c_modprobe_attempted: bool = False

        self._displays: Dict[int, Dict[str, Any]] = {}
        self._display_order: List[int] = []
        self._last_detect_ts: float = 0.0
        self._last_error: Optional[str] = None

        self._detect_lock: Optional[asyncio.Lock] = None
        self._bus_locks: Dict[int, asyncio.Lock] = {}
        self._pending_targets: Dict[int, int] = {}
        self._bus_events: Dict[int, asyncio.Event] = {}
        self._bus_workers: Dict[int, asyncio.Task[None]] = {}
        self._unloading: bool = False

    def _get_detect_lock(self) -> asyncio.Lock:
        if self._detect_lock is None:
            self._detect_lock = asyncio.Lock()
        return self._detect_lock

    def _get_bus_lock(self, bus: int) -> asyncio.Lock:
        lock = self._bus_locks.get(bus)
        if lock is None:
            lock = asyncio.Lock()
            self._bus_locks[bus] = lock
        return lock

    def _find_ddcutil(self) -> Optional[str]:
        if self._ddcutil_path and os.path.isfile(self._ddcutil_path):
            return self._ddcutil_path
        found = shutil.which("ddcutil")
        if found:
            self._ddcutil_path = found
            return found
        for candidate in DDCUTIL_SEARCH_PATHS:
            if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
                self._ddcutil_path = candidate
                return candidate
        return None

    def _find_modprobe(self) -> Optional[str]:
        found = shutil.which("modprobe")
        if found:
            return found
        for candidate in MODPROBE_SEARCH_PATHS:
            if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
                return candidate
        return None

    def _count_i2c_devices(self) -> int:
        try:
            return len(glob.glob("/dev/i2c-*"))
        except OSError:
            return 0

    def _is_root(self) -> bool:
        return hasattr(os, "geteuid") and os.geteuid() == 0

    async def _run_command(
        self, args: List[str], timeout: float = 8.0
    ) -> Tuple[int, str, str]:
        """Execute a command safely with clean env and guaranteed timeout cleanup."""
        proc: Optional[asyncio.subprocess.Process] = None
        try:
            proc = await asyncio.create_subprocess_exec(
                *args,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=build_clean_env(),
            )
            stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout)
            return (
                proc.returncode if proc.returncode is not None else -1,
                stdout_b.decode("utf-8", errors="replace"),
                stderr_b.decode("utf-8", errors="replace"),
            )
        except asyncio.TimeoutError:
            if proc is not None and proc.returncode is None:
                try:
                    proc.kill()
                    await asyncio.wait_for(proc.wait(), timeout=2.0)
                except Exception:
                    pass
            return (-124, "", f"Command timed out after {timeout}s: {' '.join(args)}")
        except FileNotFoundError as exc:
            return (-127, "", str(exc))
        except asyncio.CancelledError:
            if proc is not None and proc.returncode is None:
                try:
                    proc.kill()
                    await proc.wait()
                except Exception:
                    pass
            raise
        except Exception as exc:
            return (-1, "", str(exc))

    async def _ensure_i2c_dev(self) -> None:
        if self._count_i2c_devices() > 0 or self._i2c_modprobe_attempted:
            return
        self._i2c_modprobe_attempted = True
        if not self._is_root():
            return
        modprobe = self._find_modprobe()
        if not modprobe:
            return
        LOGGER.info("No /dev/i2c-* devices found; attempting `modprobe i2c-dev`")
        rc, _, stderr = await self._run_command([modprobe, "i2c-dev"], timeout=5.0)
        if rc != 0:
            LOGGER.warning("modprobe i2c-dev failed (rc=%s): %s", rc, stderr.strip())

    async def _detect_ddcutil_version(self) -> Optional[str]:
        if self._ddcutil_version:
            return self._ddcutil_version
        binary = self._find_ddcutil()
        if not binary:
            return None
        rc, stdout, _ = await self._run_command([binary, "--version"], timeout=4.0)
        if rc == 0:
            m = _RE_DDCUTIL_VERSION.search(stdout)
            if m:
                self._ddcutil_version = m.group(1)
            else:
                first_line = stdout.strip().splitlines()[0] if stdout.strip() else "unknown"
                self._ddcutil_version = first_line[:64]
        return self._ddcutil_version

    def _load_settings(self) -> None:
        try:
            if self._settings_file.is_file():
                with self._settings_file.open("r", encoding="utf-8") as fp:
                    data = json.load(fp)
                self._settings = sanitize_settings(data)
            else:
                self._settings = sanitize_settings({})
        except Exception as exc:
            LOGGER.warning("Failed to load settings, using defaults: %s", exc)
            self._settings = sanitize_settings({})

    def _save_settings(self) -> None:
        try:
            self._settings_dir.mkdir(parents=True, exist_ok=True)
            tmp_path = self._settings_file.with_suffix(".json.tmp")
            with tmp_path.open("w", encoding="utf-8") as fp:
                json.dump(self._settings, fp, indent=2, sort_keys=True)
                fp.flush()
                os.fsync(fp.fileno())
            os.replace(tmp_path, self._settings_file)
        except Exception as exc:
            LOGGER.error("Failed to save settings: %s", exc)

    def _serialize_displays(self) -> List[Dict[str, Any]]:
        enabled_map = self._settings.get("enabled_displays", {})
        result: List[Dict[str, Any]] = []
        for bus in self._display_order:
            disp = self._displays.get(bus)
            if disp is None:
                continue
            item = dict(disp)
            item["enabled"] = bool(enabled_map.get(item["id"], True))
            result.append(item)
        return result

    async def _query_bus_brightness(self, bus: int) -> Optional[Tuple[int, int]]:
        binary = self._find_ddcutil()
        if not binary:
            return None
        mult = str(self._settings.get("sleep_multiplier", 0.5))
        lock = self._get_bus_lock(bus)
        async with lock:
            cmd = [
                binary,
                "getvcp",
                "10",
                "--bus",
                str(bus),
                "--terse",
                "--sleep-multiplier",
                mult,
            ]
            rc, stdout, stderr = await self._run_command(cmd, timeout=6.0)
            if rc != 0 and ("Unknown option" in stderr or "unrecognized option" in stderr.lower()):
                cmd = [binary, "getvcp", "10", "--bus", str(bus), "--terse"]
                rc, stdout, stderr = await self._run_command(cmd, timeout=6.0)
            if rc == 0:
                parsed = parse_vcp_brightness(stdout)
                if parsed is not None:
                    return parsed

            # Single retry with relaxed sleep multiplier for slow TVs/monitors
            await asyncio.sleep(0.15)
            retry_mult = str(min(2.0, max(1.0, float(mult) * 1.5)))
            cmd_retry = [
                binary,
                "getvcp",
                "10",
                "--bus",
                str(bus),
                "--terse",
                "--sleep-multiplier",
                retry_mult,
            ]
            rc, stdout, stderr = await self._run_command(cmd_retry, timeout=8.0)
            if rc == 0:
                parsed = parse_vcp_brightness(stdout)
                if parsed is not None:
                    return parsed

            LOGGER.warning(
                "getvcp 10 failed on bus %s (rc=%s): %s",
                bus,
                rc,
                (stderr or stdout).strip()[:200],
            )
            return None

    async def _apply_bus_brightness(self, bus: int, percent: int) -> bool:
        binary = self._find_ddcutil()
        if not binary:
            self._last_error = "ddcutil binary not found"
            return False

        disp = self._displays.get(bus)
        if disp is None:
            return False

        max_val = int(disp.get("max_value", 100) or 100)
        raw_val = percent_to_raw(percent, max_val)
        mult = str(self._settings.get("sleep_multiplier", 0.5))
        lock = self._get_bus_lock(bus)

        async with lock:
            cmd = [
                binary,
                "setvcp",
                "10",
                str(raw_val),
                "--bus",
                str(bus),
                "--noverify",
                "--sleep-multiplier",
                mult,
            ]
            rc, stdout, stderr = await self._run_command(cmd, timeout=6.0)
            if rc != 0 and ("Unknown option" in stderr or "unrecognized option" in stderr.lower()):
                cmd = [binary, "setvcp", "10", str(raw_val), "--bus", str(bus), "--noverify"]
                rc, stdout, stderr = await self._run_command(cmd, timeout=6.0)

            if rc == 0:
                disp["raw_value"] = raw_val
                disp["brightness"] = raw_to_percent(raw_val, max_val)
                disp["error"] = None
                self._last_error = None
                return True

            # Only retry if no newer target already superseded this one
            if bus in self._pending_targets:
                return False

            await asyncio.sleep(0.12)
            retry_mult = str(min(2.0, max(1.0, float(mult) * 1.5)))
            cmd_retry = [
                binary,
                "setvcp",
                "10",
                str(raw_val),
                "--bus",
                str(bus),
                "--noverify",
                "--sleep-multiplier",
                retry_mult,
            ]
            rc, stdout, stderr = await self._run_command(cmd_retry, timeout=8.0)
            if rc == 0:
                disp["raw_value"] = raw_val
                disp["brightness"] = raw_to_percent(raw_val, max_val)
                disp["error"] = None
                self._last_error = None
                return True

            err_msg = (stderr or stdout or f"ddcutil exited with code {rc}").strip()[:200]
            disp["error"] = err_msg
            self._last_error = f"Bus {bus}: {err_msg}"
            LOGGER.warning("setvcp 10 %s failed on bus %s: %s", raw_val, bus, err_msg)
            return False

    async def _bus_worker_loop(self, bus: int) -> None:
        event = self._bus_events[bus]
        try:
            while not self._unloading:
                await event.wait()
                event.clear()
                while bus in self._pending_targets and not self._unloading:
                    target_pct = self._pending_targets.pop(bus)
                    try:
                        await self._apply_bus_brightness(bus, target_pct)
                    except asyncio.CancelledError:
                        raise
                    except Exception as exc:
                        LOGGER.error("Unexpected error in bus %s worker: %s", bus, exc)
        except asyncio.CancelledError:
            return

    def _enqueue_bus_brightness(self, bus: int, percent: int) -> bool:
        if self._unloading or bus not in self._displays:
            return False
        disp = self._displays[bus]
        if not disp.get("ddc_supported", True):
            return False

        min_b = int(self._settings.get("min_brightness", 0))
        max_b = int(self._settings.get("max_brightness", 100))
        clamped = clamp_int(percent, min_b, max_b, 50)

        # Optimistic state update for snappy UI sync
        disp["brightness"] = clamped
        disp["raw_value"] = percent_to_raw(clamped, int(disp.get("max_value", 100) or 100))

        self._pending_targets[bus] = clamped
        event = self._bus_events.get(bus)
        if event is None:
            event = asyncio.Event()
            self._bus_events[bus] = event

        worker = self._bus_workers.get(bus)
        if worker is None or worker.done():
            self._bus_workers[bus] = asyncio.create_task(self._bus_worker_loop(bus))

        event.set()
        return True

    async def _flush_bus_workers(self, timeout: float = 3.0) -> None:
        """Wait for all pending brightness targets to finish applying (useful for tests)."""
        deadline = time.monotonic() + timeout
        while self._pending_targets and time.monotonic() < deadline:
            await asyncio.sleep(0.02)
        for bus, lock in list(self._bus_locks.items()):
            if lock.locked():
                remaining = max(0.1, deadline - time.monotonic())
                try:
                    await asyncio.wait_for(lock.acquire(), timeout=remaining)
                    lock.release()
                except asyncio.TimeoutError:
                    pass

    # ------------------------------------------------------------------
    # Public RPC methods callable from the Decky React frontend
    # ------------------------------------------------------------------

    async def refresh_displays(self) -> Dict[str, Any]:
        """Detect connected DDC/CI displays and read their current brightness."""
        async with self._get_detect_lock():
            await self._ensure_i2c_dev()
            binary = self._find_ddcutil()
            if not binary:
                self._displays.clear()
                self._display_order.clear()
                self._last_error = (
                    "ddcutil is not installed. Install `ddcutil` via your system package manager."
                )
                return await self.get_status()

            await self._detect_ddcutil_version()

            mult = str(self._settings.get("sleep_multiplier", 0.5))
            cmd = [binary, "detect", "--terse", "--sleep-multiplier", mult]
            rc, stdout, stderr = await self._run_command(cmd, timeout=15.0)
            if rc != 0 and ("Unknown option" in stderr or "unrecognized option" in stderr.lower()):
                cmd = [binary, "detect", "--terse"]
                rc, stdout, stderr = await self._run_command(cmd, timeout=15.0)

            if rc != 0 and not stdout.strip():
                self._last_error = (
                    stderr.strip() or f"ddcutil detect failed with exit code {rc}"
                )[:240]
                LOGGER.warning("ddcutil detect error: %s", self._last_error)
                return await self.get_status()

            parsed = parse_detect_output(stdout)
            new_displays: Dict[int, Dict[str, Any]] = {}
            new_order: List[int] = []

            for item in parsed:
                bus = item["bus"]
                # Preserve previous cached brightness if getvcp temporarily fails
                prev = self._displays.get(bus)
                vcp = await self._query_bus_brightness(bus)
                if vcp is not None:
                    cur_raw, max_raw = vcp
                    item["raw_value"] = cur_raw
                    item["max_value"] = max_raw
                    item["brightness"] = raw_to_percent(cur_raw, max_raw)
                    item["ddc_supported"] = True
                    item["error"] = None
                elif prev is not None and prev.get("ddc_supported"):
                    item["raw_value"] = prev["raw_value"]
                    item["max_value"] = prev["max_value"]
                    item["brightness"] = prev["brightness"]
                    item["ddc_supported"] = True
                    item["error"] = "Temporary DDC read timeout"
                else:
                    item["ddc_supported"] = False
                    item["error"] = "DDC/CI brightness (VCP 0x10) not supported or disabled in OSD"

                new_displays[bus] = item
                new_order.append(bus)

            self._displays = new_displays
            self._display_order = new_order
            self._last_detect_ts = time.time()
            if parsed:
                self._last_error = None
            elif self._count_i2c_devices() == 0:
                self._last_error = "No /dev/i2c-* devices found. Ensure i2c-dev kernel module is loaded."
            else:
                self._last_error = None

            LOGGER.info("Detected %d DDC/CI display(s)", len(new_order))
            return await self.get_status()

    async def get_status(self) -> Dict[str, Any]:
        """Return full plugin status, detected displays, diagnostics, and settings."""
        binary = self._find_ddcutil()
        if binary and not self._ddcutil_version:
            await self._detect_ddcutil_version()

        return {
            "plugin_version": PLUGIN_VERSION,
            "ddcutil_available": binary is not None,
            "ddcutil_path": binary,
            "ddcutil_version": self._ddcutil_version,
            "i2c_devices_count": self._count_i2c_devices(),
            "is_root": self._is_root(),
            "displays": self._serialize_displays(),
            "settings": dict(self._settings),
            "last_detect_ts": self._last_detect_ts,
            "last_error": self._last_error,
        }

    async def get_brightness(self, bus: int) -> Dict[str, Any]:
        """Read current brightness for a specific I2C bus."""
        try:
            bus_int = int(bus)
        except (TypeError, ValueError):
            return {"ok": False, "error": "Invalid I2C bus"}

        disp = self._displays.get(bus_int)
        if disp is None:
            return {"ok": False, "error": f"Display on bus {bus_int} not found"}

        vcp = await self._query_bus_brightness(bus_int)
        if vcp is None:
            return {"ok": False, "bus": bus_int, "brightness": disp["brightness"], "error": "Read failed"}

        cur_raw, max_raw = vcp
        pct = raw_to_percent(cur_raw, max_raw)
        disp["raw_value"] = cur_raw
        disp["max_value"] = max_raw
        disp["brightness"] = pct
        disp["ddc_supported"] = True
        disp["error"] = None
        return {"ok": True, "bus": bus_int, "brightness": pct, "raw_value": cur_raw, "max_value": max_raw}

    async def set_brightness(self, bus: int, brightness: int) -> Dict[str, Any]:
        """Queue a coalesced brightness update for a single display."""
        try:
            bus_int = int(bus)
        except (TypeError, ValueError):
            return {"ok": False, "error": "Invalid I2C bus"}

        if bus_int not in self._displays:
            return {"ok": False, "error": f"Unknown display bus {bus_int}"}

        ok = self._enqueue_bus_brightness(bus_int, brightness)
        disp = self._displays[bus_int]
        return {
            "ok": ok,
            "bus": bus_int,
            "brightness": disp["brightness"],
        }

    async def set_all_brightness(self, brightness: int) -> Dict[str, Any]:
        """Queue a coalesced brightness update across all enabled DDC-capable displays."""
        enabled_map = self._settings.get("enabled_displays", {})
        updated: List[Dict[str, Any]] = []

        for bus in self._display_order:
            disp = self._displays.get(bus)
            if disp is None or not disp.get("ddc_supported", True):
                continue
            if not bool(enabled_map.get(disp["id"], True)):
                continue
            if self._enqueue_bus_brightness(bus, brightness):
                updated.append({"bus": bus, "brightness": disp["brightness"]})

        return {
            "ok": len(updated) > 0,
            "updated": updated,
        }

    async def update_settings(self, patch: Dict[str, Any]) -> Dict[str, Any]:
        """Merge and persist sanitized settings."""
        if not isinstance(patch, dict):
            return {"ok": False, "settings": dict(self._settings), "error": "Invalid settings payload"}

        merged = dict(self._settings)
        for key, value in patch.items():
            if key == "enabled_displays" and isinstance(value, dict):
                merged_enabled = dict(self._settings.get("enabled_displays", {}))
                for disp_id, enabled in value.items():
                    if isinstance(disp_id, str) and isinstance(enabled, bool):
                        merged_enabled[disp_id] = enabled
                merged["enabled_displays"] = merged_enabled
            elif key in DEFAULT_SETTINGS:
                merged[key] = value

        self._settings = sanitize_settings(merged)
        self._save_settings()
        return {"ok": True, "settings": dict(self._settings)}

    # ------------------------------------------------------------------
    # Decky Loader lifecycle hooks
    # ------------------------------------------------------------------

    async def _main(self) -> None:
        self._unloading = False
        self._load_settings()
        LOGGER.info("Decky Brightness Control v%s starting", PLUGIN_VERSION)
        try:
            await self.refresh_displays()
        except Exception as exc:
            LOGGER.error("Initial display detection failed: %s", exc)

    async def _unload(self) -> None:
        LOGGER.info("Decky Brightness Control unloading")
        self._unloading = True
        self._pending_targets.clear()
        workers = list(self._bus_workers.values())
        for task in workers:
            if not task.done():
                task.cancel()
        if workers:
            await asyncio.gather(*workers, return_exceptions=True)
        self._bus_workers.clear()
        self._bus_events.clear()

    async def _uninstall(self) -> None:
        LOGGER.info("Decky Brightness Control uninstalled")

    async def _migration(self) -> None:
        LOGGER.info("Decky Brightness Control migration check complete")
