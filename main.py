"""
Decky Brightness Control v1.2.0 - Backend
Controls external monitor and TV brightness via DDC/CI.
Primary backend: ddcutil (when installed, e.g. Bazzite / desktop Linux).
Fallback backend: pure-Python VESA DDC/CI over /dev/i2c-* (zero external
dependencies, works out of the box on stock SteamOS / docked Steam Deck).
Includes a hardened GitHub Releases self-updater with strict host allowlisting,
TLS verification, Zip-Slip/symlink defenses, and atomic file replacement.
"""

from __future__ import annotations

import ast
import asyncio
import fcntl
import glob
import io
import json
import logging
import math
import os
import re
import shutil
import ssl
import stat
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

try:
    import decky  # type: ignore

    LOGGER: logging.Logger = decky.logger
    SETTINGS_DIR = Path(decky.DECKY_PLUGIN_SETTINGS_DIR)
    PLUGIN_DIR = Path(decky.DECKY_PLUGIN_DIR)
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
    PLUGIN_DIR = Path(os.environ.get("DECKY_PLUGIN_DIR", str(Path(__file__).resolve().parent)))

PLUGIN_NAME = "Decky Brightness Control"
PLUGIN_VERSION = "1.2.1"

CA_BUNDLE_CANDIDATES = (
    "/etc/ssl/certs/ca-certificates.crt",
    "/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem",
    "/etc/pki/tls/certs/ca-bundle.crt",
    "/etc/ssl/certs/ca-bundle.crt",
    "/etc/ca-certificates/extracted/tls-ca-bundle.pem",
    "/etc/ssl/ca-bundle.pem",
    "/etc/pki/tls/cert.pem",
)

# GitHub Releases self-updater security constants (strictly hardcoded)
GITHUB_OWNER = "Cyangata"
GITHUB_REPO = "Decky-Brightness-Control"
GITHUB_LATEST_RELEASE_URL = (
    f"https://api.github.com/repos/{GITHUB_OWNER}/{GITHUB_REPO}/releases/latest"
)
GITHUB_DOWNLOAD_PREFIX = (
    f"https://github.com/{GITHUB_OWNER}/{GITHUB_REPO}/releases/download/"
)
ALLOWED_API_HOSTS = frozenset({"api.github.com"})
ALLOWED_DOWNLOAD_HOSTS = frozenset(
    {
        "github.com",
        "objects.githubusercontent.com",
        "release-assets.githubusercontent.com",
        "github-releases.githubusercontent.com",
        "codeload.github.com",
    }
)
MAX_API_RESPONSE_BYTES = 512 * 1024  # 512 KB
MAX_UPDATE_ZIP_BYTES = 10 * 1024 * 1024  # 10 MB compressed
MAX_UPDATE_UNCOMPRESSED_BYTES = 25 * 1024 * 1024  # 25 MB uncompressed
MAX_UPDATE_ZIP_ENTRIES = 200
MAX_SETTINGS_FILE_BYTES = 256 * 1024  # 256 KB
MAX_ENABLED_DISPLAYS = 64

# Linux I2C ioctl constants & VESA DDC/CI addresses
I2C_SLAVE = 0x0703
I2C_SLAVE_FORCE = 0x0706
DDC_EDID_ADDR = 0x50
DDC_CI_ADDR = 0x37
DDC_VCP_BRIGHTNESS = 0x10
EDID_MAGIC = b"\x00\xff\xff\xff\xff\xff\xff\x00"
INTERNAL_CONNECTOR_PREFIXES = ("edp", "lvds", "dsi")
MAX_I2C_BUS = 255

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
    "/usr/sbin/ddcutil",
    "/bin/ddcutil",
    "/sbin/ddcutil",
    "/usr/local/bin/ddcutil",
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

_RE_VCP_TERSE = re.compile(
    r"\bVCP\s+(?:0x)?10\s+[A-Za-z]+\s+(\d+)\s+(\d+)\b", re.IGNORECASE
)
_RE_VCP_VERBOSE = re.compile(
    r"current\s+value\s*=\s*(\d+)\s*,\s*max\s+value\s*=\s*(\d+)", re.IGNORECASE
)
_RE_DDCUTIL_VERSION = re.compile(r"ddcutil\s+(\d+\.\d+(?:\.\d+)?)", re.IGNORECASE)
_RE_SEMVER = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)(?:[-+].*)?$")
_RE_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")


def sanitize_text(text: Any, max_len: int = 200) -> str:
    """Strip ASCII control characters and bound string length for safe logging/UI."""
    if not isinstance(text, str):
        return ""
    cleaned = _RE_CONTROL_CHARS.sub(" ", text).strip()
    return cleaned[:max_len]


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
    if isinstance(value, bool):
        return default
    try:
        num_f = float(value)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(num_f):
        return default
    return max(low, min(high, int(round(num_f))))


def clamp_float(value: Any, low: float, high: float, default: float) -> float:
    if isinstance(value, bool):
        return default
    try:
        num = float(value)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(num):
        return default
    return max(low, min(high, num))


def parse_bus_id(bus: Any) -> Optional[int]:
    """Strictly parse a Linux I2C bus integer (0..255), rejecting bools/NaNs."""
    if isinstance(bus, bool):
        return None
    if isinstance(bus, int):
        return bus if 0 <= bus <= MAX_I2C_BUS else None
    if isinstance(bus, str) and bus.isdigit():
        val = int(bus)
        return val if 0 <= val <= MAX_I2C_BUS else None
    return None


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


def parse_semver(version: Any) -> Optional[Tuple[int, int, int]]:
    if not isinstance(version, str):
        return None
    m = _RE_SEMVER.match(version.strip())
    if not m:
        return None
    return (int(m.group(1)), int(m.group(2)), int(m.group(3)))


def is_newer_version(latest: str, current: str) -> bool:
    v_latest = parse_semver(latest)
    v_current = parse_semver(current)
    if v_latest is None or v_current is None:
        return False
    return v_latest > v_current


def _is_trusted_executable(path: str, require_root_owner: bool) -> bool:
    """Verify binary exists, is a regular executable file, and is not world-writable."""
    try:
        resolved = os.path.realpath(path)
        st = os.stat(resolved)
        if not stat.S_ISREG(st.st_mode):
            return False
        if not os.access(resolved, os.X_OK):
            return False
        if st.st_mode & stat.S_IWOTH:
            return False
        if require_root_owner and st.st_uid != 0:
            return False
        return True
    except OSError:
        return False


def _clean_field(text: str) -> str:
    cleaned = sanitize_text(text, max_len=128)
    if cleaned.lower() in ("", "unspecified", "none", "null", "0", "00000000", "unknown"):
        return ""
    return cleaned


def _format_connector_name(drm_connector: str) -> str:
    if not drm_connector:
        return ""
    return re.sub(r"^card\d+-", "", sanitize_text(drm_connector, 64))


def _is_internal_connector(drm_connector: str) -> bool:
    short = _format_connector_name(drm_connector).lower()
    return any(short.startswith(prefix) for prefix in INTERNAL_CONNECTOR_PREFIXES)


def _build_display_entry(
    display_number: int,
    bus: int,
    drm_connector: str,
    manufacturer: str,
    model: str,
    serial: str,
) -> Dict[str, Any]:
    mfg = _clean_field(manufacturer)
    mdl = _clean_field(model)
    ser = _clean_field(serial)
    connector = sanitize_text(drm_connector, 64)
    short_conn = _format_connector_name(connector)

    if mdl and mfg and not mdl.upper().startswith(mfg.upper()):
        name = mdl if len(mdl) >= 4 else f"{mfg} {mdl}"
    elif mdl:
        name = mdl
    elif mfg and short_conn:
        name = f"{mfg} ({short_conn})"
    elif short_conn:
        name = f"{short_conn} (Bus {bus})"
    else:
        name = f"Display {display_number} (Bus {bus})"

    if ser:
        display_id = f"{mfg}:{mdl}:{ser}"
    elif connector:
        display_id = f"{connector}:{mfg}:{mdl}"
    else:
        display_id = f"bus:{bus}"

    return {
        "id": display_id,
        "display_number": display_number,
        "bus": bus,
        "name": name,
        "manufacturer": mfg,
        "model": mdl,
        "serial": ser,
        "drm_connector": short_conn or connector,
        "brightness": 50,
        "raw_value": 50,
        "max_value": 100,
        "ddc_supported": True,
        "error": None,
    }


# ------------------------------------------------------------------
# Pure-Python VESA DDC/CI & EDID protocol helpers (zero dependencies)
# ------------------------------------------------------------------


def parse_edid(data: bytes) -> Optional[Dict[str, str]]:
    """
    Parse 128-byte EDID block to extract manufacturer PNP ID, monitor name, and serial.
    Returns None if data does not start with the standard EDID magic header.
    """
    if not isinstance(data, (bytes, bytearray)) or len(data) < 128:
        return None
    if bytes(data[:8]) != EDID_MAGIC:
        return None

    mfg_raw = (data[8] << 8) | data[9]
    c1 = ((mfg_raw >> 10) & 0x1F) + 64
    c2 = ((mfg_raw >> 5) & 0x1F) + 64
    c3 = (mfg_raw & 0x1F) + 64
    manufacturer = "".join(chr(c) for c in (c1, c2, c3) if 65 <= c <= 90)

    model = ""
    serial = ""
    for offset in (54, 72, 90, 108):
        block = data[offset : offset + 18]
        if block[0] == 0 and block[1] == 0 and block[2] == 0:
            tag = block[3]
            text = (
                block[5:18]
                .split(b"\x0a", 1)[0]
                .split(b"\x00", 1)[0]
                .decode("ascii", errors="ignore")
                .strip()
            )
            if tag == 0xFC and text and not model:
                model = text
            elif tag == 0xFF and text and not serial:
                serial = text

    if not serial:
        serial_num = int.from_bytes(data[12:16], "little")
        if serial_num > 0:
            serial = str(serial_num)

    return {
        "manufacturer": manufacturer,
        "model": model,
        "serial": serial,
    }


def build_ddc_get_vcp_packet(vcp_code: int = DDC_VCP_BRIGHTNESS) -> bytes:
    """Build a VESA DDC/CI Get VCP Feature request packet."""
    payload = [0x51, 0x82, 0x01, vcp_code & 0xFF]
    chk = DDC_CI_ADDR << 1  # 0x6E
    for b in payload:
        chk ^= b
    return bytes(payload + [chk & 0xFF])


def build_ddc_set_vcp_packet(vcp_code: int, value: int) -> bytes:
    """Build a VESA DDC/CI Set VCP Feature request packet."""
    val = max(0, min(0xFFFF, int(value)))
    payload = [0x51, 0x84, 0x03, vcp_code & 0xFF, (val >> 8) & 0xFF, val & 0xFF]
    chk = DDC_CI_ADDR << 1  # 0x6E
    for b in payload:
        chk ^= b
    return bytes(payload + [chk & 0xFF])


def parse_ddc_vcp_reply(
    reply: bytes, expected_vcp: int = DDC_VCP_BRIGHTNESS
) -> Optional[Tuple[int, int]]:
    """
    Parse a VESA DDC/CI Get VCP Feature Reply packet.
    Format: [0x6E, 0x88, 0x02, result_code, vcp_code, vcp_type, max_hi, max_lo, cur_hi, cur_lo, chk]
    Returns (current_value, max_value) or None if invalid/unsupported.
    """
    if not isinstance(reply, (bytes, bytearray)) or len(reply) < 11:
        return None
    if reply[0] != 0x6E:
        return None
    length = reply[1] & 0x7F
    if length < 8 or len(reply) < length + 3:
        return None
    if reply[2] != 0x02:
        return None
    if reply[3] != 0x00:
        return None
    if reply[4] != (expected_vcp & 0xFF):
        return None

    chk_idx = length + 2
    calc_50 = 0x50
    for b in reply[:chk_idx]:
        calc_50 ^= b
    calc_6f = 0x6F
    for b in reply[:chk_idx]:
        calc_6f ^= b
    if reply[chk_idx] not in (calc_50 & 0xFF, calc_6f & 0xFF):
        return None

    max_val = (reply[6] << 8) | reply[7]
    cur_val = (reply[8] << 8) | reply[9]
    if max_val <= 0:
        return None
    return (max(0, min(max_val, cur_val)), max_val)


def _open_i2c_device(bus: int) -> int:
    """Safely open /dev/i2c-<bus>, rejecting symlinks and non-character devices."""
    bus_id = parse_bus_id(bus)
    if bus_id is None:
        raise ValueError(f"Invalid I2C bus ID: {bus!r}")
    dev_path = f"/dev/i2c-{bus_id}"
    flags = os.O_RDWR | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
    fd = os.open(dev_path, flags)
    try:
        st = os.fstat(fd)
        if not stat.S_ISCHR(st.st_mode):
            raise OSError(f"{dev_path} is not a character device")
        return fd
    except Exception:
        os.close(fd)
        raise


def _i2c_set_slave(fd: int, addr: int) -> None:
    try:
        fcntl.ioctl(fd, I2C_SLAVE, addr)
    except OSError:
        fcntl.ioctl(fd, I2C_SLAVE_FORCE, addr)


def _map_drm_connectors_by_bus() -> Dict[int, str]:
    """Map /dev/i2c-<bus> numbers to their DRM connector name via /sys/class/drm."""
    mapping: Dict[int, str] = {}
    try:
        for conn_dir in sorted(glob.glob("/sys/class/drm/card*-*")):
            conn_name = os.path.basename(conn_dir)
            ddc_link = os.path.join(conn_dir, "ddc")
            if os.path.exists(ddc_link):
                target = os.path.basename(os.path.realpath(ddc_link))
                m = re.fullmatch(r"i2c-(\d+)", target)
                if m:
                    mapping[int(m.group(1))] = conn_name
                    continue
            for sub in glob.glob(os.path.join(conn_dir, "i2c-*")):
                m = re.fullmatch(r"i2c-(\d+)", os.path.basename(sub))
                if m:
                    mapping[int(m.group(1))] = conn_name
                    break
    except OSError:
        pass
    return mapping


def _native_i2c_read_edid_sync(bus: int) -> Optional[bytes]:
    fd = -1
    try:
        fd = _open_i2c_device(bus)
        _i2c_set_slave(fd, DDC_EDID_ADDR)
        os.write(fd, b"\x00")
        data = os.read(fd, 128)
        if len(data) >= 128 and data[:8] == EDID_MAGIC:
            return data[:128]
        return None
    except (OSError, ValueError):
        return None
    finally:
        if fd >= 0:
            try:
                os.close(fd)
            except OSError:
                pass


def _native_i2c_get_vcp_sync(
    bus: int, sleep_multiplier: float = 0.5
) -> Optional[Tuple[int, int]]:
    packet = build_ddc_get_vcp_packet(DDC_VCP_BRIGHTNESS)
    wait_s = max(0.04, 0.06 * sleep_multiplier)

    for attempt in range(2):
        fd = -1
        try:
            fd = _open_i2c_device(bus)
            _i2c_set_slave(fd, DDC_CI_ADDR)
            os.write(fd, packet)
            time.sleep(wait_s * (1.0 if attempt == 0 else 1.8))
            reply = os.read(fd, 12)
            parsed = parse_ddc_vcp_reply(reply, DDC_VCP_BRIGHTNESS)
            if parsed is not None:
                return parsed
        except (OSError, ValueError):
            pass
        finally:
            if fd >= 0:
                try:
                    os.close(fd)
                except OSError:
                    pass
        if attempt == 0:
            time.sleep(0.08)
    return None


def _native_i2c_set_vcp_sync(
    bus: int, raw_value: int, sleep_multiplier: float = 0.5
) -> Tuple[bool, str]:
    packet = build_ddc_set_vcp_packet(DDC_VCP_BRIGHTNESS, raw_value)
    wait_s = max(0.04, 0.05 * sleep_multiplier)
    last_err = ""

    for attempt in range(2):
        fd = -1
        try:
            fd = _open_i2c_device(bus)
            _i2c_set_slave(fd, DDC_CI_ADDR)
            os.write(fd, packet)
            time.sleep(wait_s)
            return (True, "")
        except (OSError, ValueError) as exc:
            last_err = str(exc)
        finally:
            if fd >= 0:
                try:
                    os.close(fd)
                except OSError:
                    pass
        if attempt == 0:
            time.sleep(0.1)
    return (False, last_err or f"I2C write failed on bus {bus}")


# ------------------------------------------------------------------
# Hardened GitHub Releases self-updater helpers
# ------------------------------------------------------------------


def validate_https_url(url: str, allowed_hosts: Iterable[str]) -> str:
    """Enforce HTTPS, strict hostname allowlist, and no userinfo/control chars."""
    if not isinstance(url, str) or not url or _RE_CONTROL_CHARS.search(url):
        raise ValueError("Invalid URL")
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != "https":
        raise ValueError(f"Blocked non-HTTPS URL scheme: {parsed.scheme!r}")
    if parsed.username or parsed.password:
        raise ValueError("Blocked URL containing credentials")
    host = (parsed.hostname or "").lower()
    allowed_set = {h.lower() for h in allowed_hosts}
    if host not in allowed_set:
        raise ValueError(f"Blocked untrusted host: {host!r}")
    return url


class _AllowlistedRedirectHandler(urllib.request.HTTPRedirectHandler):
    def __init__(self, allowed_hosts: Iterable[str]) -> None:
        super().__init__()
        self._allowed_hosts = frozenset(h.lower() for h in allowed_hosts)

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[override]
        resolved = urllib.parse.urljoin(req.full_url, newurl)
        validate_https_url(resolved, self._allowed_hosts)
        return super().redirect_request(req, fp, code, msg, headers, resolved)


def find_ca_bundle() -> Optional[str]:
    """
    Locate a valid PEM CA certificate bundle across Linux distros (Bazzite/Fedora,
    SteamOS/Arch, Debian/Ubuntu, openSUSE). Necessary because Decky Loader's
    PyInstaller-frozen OpenSSL often points to a non-existent build-host CA path.
    """
    candidates: List[str] = []
    env_ca = os.environ.get("SSL_CERT_FILE", "").strip()
    if env_ca:
        candidates.append(env_ca)
    candidates.extend(CA_BUNDLE_CANDIDATES)
    try:
        import certifi  # type: ignore

        c_path = certifi.where()
        if isinstance(c_path, str) and c_path:
            candidates.append(c_path)
    except Exception:
        pass

    seen: set[str] = set()
    for path in candidates:
        try:
            real = os.path.realpath(path)
            if real in seen or not os.path.isfile(real):
                continue
            seen.add(real)
            st = os.stat(real)
            # Must be a non-empty real CA bundle (> 2 KB) containing PEM certs
            if st.st_size < 2048:
                continue
            with open(real, "rb") as fp:
                head = fp.read(4096)
            if b"BEGIN CERTIFICATE" in head:
                return real
        except OSError:
            continue
    return None


def build_verified_ssl_context() -> ssl.SSLContext:
    """Create a strictly verified TLS 1.2+ SSLContext using the discovered CA bundle."""
    cafile = find_ca_bundle()
    ctx = ssl.create_default_context(cafile=cafile) if cafile else ssl.create_default_context()
    ctx.check_hostname = True
    ctx.verify_mode = ssl.CERT_REQUIRED
    if hasattr(ssl, "TLSVersion"):
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    return ctx


def https_get_bytes(
    url: str,
    allowed_hosts: Iterable[str],
    max_bytes: int,
    timeout: float = 20.0,
    accept: str = "application/octet-stream",
) -> bytes:
    """Download bytes over verified TLS with strict host allowlisting on redirects and size caps."""
    validate_https_url(url, allowed_hosts)
    ctx = build_verified_ssl_context()
    opener = urllib.request.build_opener(
        _AllowlistedRedirectHandler(allowed_hosts),
        urllib.request.HTTPSHandler(context=ctx),
    )
    req = urllib.request.Request(
        url,
        headers={
            "Accept": accept,
            "User-Agent": f"Decky-Brightness-Control/{PLUGIN_VERSION}",
            "X-GitHub-Api-Version": "2022-11-28",
        },
        method="GET",
    )
    with opener.open(req, timeout=timeout) as resp:
        final_url = resp.geturl()
        validate_https_url(final_url, allowed_hosts)
        chunks: List[bytes] = []
        total = 0
        while True:
            chunk = resp.read(65536)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                raise ValueError(f"Download exceeded safety limit ({max_bytes} bytes)")
            chunks.append(chunk)
        return b"".join(chunks)


def validate_and_extract_update_zip(zip_bytes: bytes, staging_dir: Path) -> Tuple[Path, str]:
    """
    Strictly validate an update ZIP archive (Zip-Slip, symlink, zip-bomb, manifest,
    and Python AST checks) and extract it cleanly into `staging_dir`.
    Returns (extracted_plugin_root, new_version).
    """
    if len(zip_bytes) > MAX_UPDATE_ZIP_BYTES:
        raise ValueError("Update archive exceeds maximum allowed size")

    staging_root = staging_dir.resolve()
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        bad = zf.testzip()
        if bad is not None:
            raise ValueError(f"Corrupted ZIP archive entry: {bad}")

        infos = zf.infolist()
        if not infos or len(infos) > MAX_UPDATE_ZIP_ENTRIES:
            raise ValueError("Update archive contains invalid number of entries")

        top_dirs: set[str] = set()
        total_uncompressed = 0

        for info in infos:
            name = info.filename
            if not name or "\x00" in name or "\\" in name or name.startswith("/"):
                raise ValueError(f"Unsafe ZIP entry path: {name!r}")

            # Reject symlinks, FIFOs, and special device files stored in Unix mode bits
            unix_mode = (info.external_attr >> 16) & 0xFFFF
            if unix_mode != 0:
                if stat.S_ISLNK(unix_mode) or stat.S_ISCHR(unix_mode) or stat.S_ISBLK(unix_mode) or stat.S_ISFIFO(unix_mode):
                    raise ValueError(f"Unsafe special/symlink entry in ZIP: {name!r}")

            parts = Path(name).parts
            if not parts or any(p in ("", ".", "..") or ":" in p for p in parts):
                raise ValueError(f"Path traversal detected in ZIP entry: {name!r}")

            top_dirs.add(parts[0])
            if len(top_dirs) > 1:
                raise ValueError("Update ZIP must contain a single top-level plugin folder")

            total_uncompressed += max(0, info.file_size)
            if total_uncompressed > MAX_UPDATE_UNCOMPRESSED_BYTES:
                raise ValueError("Uncompressed update archive exceeds safety limit")

        top_folder = next(iter(top_dirs))

        for info in infos:
            rel_path = Path(info.filename)
            dest = (staging_root / rel_path).resolve()
            if staging_root not in dest.parents and dest != staging_root:
                raise ValueError(f"ZIP entry escapes staging directory: {info.filename!r}")

            if info.is_dir():
                dest.mkdir(parents=True, exist_ok=True)
                continue

            dest.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info, "r") as src, dest.open("wb") as dst:
                remaining = MAX_UPDATE_UNCOMPRESSED_BYTES
                while True:
                    buf = src.read(65536)
                    if not buf:
                        break
                    remaining -= len(buf)
                    if remaining < 0:
                        raise ValueError("ZIP entry expanded beyond allowed size limit")
                    dst.write(buf)
            os.chmod(dest, 0o644)

    plugin_root = (staging_root / top_folder).resolve()
    required_files = ("plugin.json", "package.json", "main.py", "dist/index.js")
    for rel in required_files:
        fpath = plugin_root / rel
        if not fpath.is_file() or fpath.is_symlink():
            raise ValueError(f"Update package missing required file: {rel}")

    plugin_meta = json.loads((plugin_root / "plugin.json").read_text(encoding="utf-8"))
    if plugin_meta.get("name") != PLUGIN_NAME:
        raise ValueError(f"Unexpected plugin name in update: {plugin_meta.get('name')!r}")
    if plugin_meta.get("api_version") != 1:
        raise ValueError(f"Unsupported api_version in update: {plugin_meta.get('api_version')!r}")

    pkg_meta = json.loads((plugin_root / "package.json").read_text(encoding="utf-8"))
    new_version = str(pkg_meta.get("version", "")).strip()
    if parse_semver(new_version) is None:
        raise ValueError(f"Invalid package.json version in update: {new_version!r}")

    # Validate main.py syntax before touching installed files
    main_src = (plugin_root / "main.py").read_text(encoding="utf-8")
    ast.parse(main_src, filename="main.py")

    dist_js = (plugin_root / "dist/index.js").read_text(encoding="utf-8")
    if len(dist_js) < 100 or PLUGIN_NAME not in dist_js:
        raise ValueError("Invalid dist/index.js bundle in update")

    return (plugin_root, new_version)


def install_staged_update(staged_plugin_dir: Path, target_plugin_dir: Path) -> List[str]:
    """
    Atomically install validated files from `staged_plugin_dir` into `target_plugin_dir`.
    Never touches DECKY_PLUGIN_SETTINGS_DIR or follows symlinks inside target.
    """
    if not target_plugin_dir.exists() or target_plugin_dir.is_symlink() or not target_plugin_dir.is_dir():
        raise ValueError("Target plugin directory is invalid")

    existing_manifest = target_plugin_dir / "plugin.json"
    if not existing_manifest.is_file() or existing_manifest.is_symlink():
        raise ValueError("Target directory does not contain a valid plugin.json")
    existing_meta = json.loads(existing_manifest.read_text(encoding="utf-8"))
    if existing_meta.get("name") != PLUGIN_NAME:
        raise ValueError("Refusing to overwrite unrelated plugin directory")

    target_root = target_plugin_dir.resolve()
    installed_files: List[str] = []

    for src_path in sorted(staged_plugin_dir.rglob("*")):
        rel = src_path.relative_to(staged_plugin_dir)
        dest_path = (target_root / rel).resolve()
        if target_root not in dest_path.parents:
            raise ValueError(f"Refusing to write outside plugin directory: {rel}")

        if src_path.is_dir():
            if dest_path.is_symlink():
                raise ValueError(f"Refusing to follow symlink directory: {dest_path}")
            dest_path.mkdir(parents=True, exist_ok=True)
            os.chmod(dest_path, 0o755)
            continue

        if dest_path.is_symlink():
            raise ValueError(f"Refusing to overwrite symlink file: {dest_path}")

        dest_path.parent.mkdir(parents=True, exist_ok=True)
        data = src_path.read_bytes()
        fd, tmp_name = tempfile.mkstemp(dir=str(dest_path.parent), prefix=".update.", suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as fp:
                fp.write(data)
                fp.flush()
                os.fsync(fp.fileno())
            os.chmod(tmp_name, 0o644)
            os.replace(tmp_name, dest_path)
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise
        installed_files.append(str(rel))

    return installed_files


# ------------------------------------------------------------------
# ddcutil output parsers
# ------------------------------------------------------------------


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
        bus = parse_bus_id(current.get("bus"))
        if bus is not None and bus not in seen_buses:
            seen_buses.add(bus)
            displays.append(
                _build_display_entry(
                    display_number=current["display_number"],
                    bus=bus,
                    drm_connector=current.get("drm_connector", ""),
                    manufacturer=current.get("manufacturer", ""),
                    model=current.get("model", ""),
                    serial=current.get("serial", ""),
                )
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
            if len(cleaned_enabled) >= MAX_ENABLED_DISPLAYS:
                break
            if isinstance(k, str) and isinstance(v, bool):
                clean_key = sanitize_text(k, max_len=256)
                if clean_key:
                    cleaned_enabled[clean_key] = v
        result["enabled_displays"] = cleaned_enabled

    return result


class Plugin:
    """Decky Loader backend for Decky Brightness Control."""

    def __init__(
        self,
        settings_dir: Optional[Path] = None,
        plugin_dir: Optional[Path] = None,
    ) -> None:
        self._settings_dir: Path = settings_dir or SETTINGS_DIR
        self._plugin_dir: Path = plugin_dir or PLUGIN_DIR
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
        self._latest_release_cache: Optional[Dict[str, Any]] = None

        self._detect_lock: Optional[asyncio.Lock] = None
        self._update_lock: Optional[asyncio.Lock] = None
        self._bus_locks: Dict[int, asyncio.Lock] = {}
        self._pending_targets: Dict[int, int] = {}
        self._bus_events: Dict[int, asyncio.Event] = {}
        self._bus_workers: Dict[int, asyncio.Task[None]] = {}
        self._unloading: bool = False

    def _get_detect_lock(self) -> asyncio.Lock:
        if self._detect_lock is None:
            self._detect_lock = asyncio.Lock()
        return self._detect_lock

    def _get_update_lock(self) -> asyncio.Lock:
        if self._update_lock is None:
            self._update_lock = asyncio.Lock()
        return self._update_lock

    def _get_bus_lock(self, bus: int) -> asyncio.Lock:
        lock = self._bus_locks.get(bus)
        if lock is None:
            lock = asyncio.Lock()
            self._bus_locks[bus] = lock
        return lock

    def _is_root(self) -> bool:
        return hasattr(os, "geteuid") and os.geteuid() == 0

    def _find_ddcutil(self) -> Optional[str]:
        require_root = self._is_root()
        if self._ddcutil_path and _is_trusted_executable(self._ddcutil_path, require_root):
            return self._ddcutil_path
        # Trusted absolute system paths FIRST to prevent PATH hijacking when running as root
        for candidate in DDCUTIL_SEARCH_PATHS:
            if _is_trusted_executable(candidate, require_root):
                self._ddcutil_path = os.path.realpath(candidate)
                return self._ddcutil_path
        if not require_root:
            found = shutil.which("ddcutil")
            if found and _is_trusted_executable(found, False):
                self._ddcutil_path = os.path.realpath(found)
                return self._ddcutil_path
        return None

    def _find_modprobe(self) -> Optional[str]:
        require_root = self._is_root()
        for candidate in MODPROBE_SEARCH_PATHS:
            if _is_trusted_executable(candidate, require_root):
                return os.path.realpath(candidate)
        return None

    def _list_i2c_buses(self) -> List[int]:
        buses: List[int] = []
        try:
            for dev in glob.glob("/dev/i2c-*"):
                m = re.search(r"/dev/i2c-(\d+)$", dev)
                if m:
                    bus_id = parse_bus_id(int(m.group(1)))
                    if bus_id is not None:
                        buses.append(bus_id)
        except OSError:
            pass
        return sorted(set(buses))

    def _count_i2c_devices(self) -> int:
        return len(self._list_i2c_buses())

    def _get_backend_mode(self) -> str:
        if self._find_ddcutil():
            return "ddcutil"
        if self._count_i2c_devices() > 0:
            return "native_i2c"
        return "none"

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
            return (-124, "", f"Command timed out after {timeout}s")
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
            LOGGER.warning("modprobe i2c-dev failed (rc=%s): %s", rc, sanitize_text(stderr))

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
                self._ddcutil_version = sanitize_text(first_line, 64)
        return self._ddcutil_version

    def _load_settings(self) -> None:
        try:
            if self._settings_dir.is_symlink() or self._settings_file.is_symlink():
                LOGGER.warning("Refusing to load settings from symlink path")
                self._settings = sanitize_settings({})
                return
            if self._settings_file.is_file():
                st = self._settings_file.stat()
                if st.st_size > MAX_SETTINGS_FILE_BYTES:
                    LOGGER.warning("Settings file exceeds size cap; using defaults")
                    self._settings = sanitize_settings({})
                    return
                with self._settings_file.open("r", encoding="utf-8") as fp:
                    data = json.load(fp)
                self._settings = sanitize_settings(data)
            else:
                self._settings = sanitize_settings({})
        except Exception as exc:
            LOGGER.warning("Failed to load settings, using defaults: %s", exc)
            self._settings = sanitize_settings({})

    def _save_settings(self) -> None:
        tmp_name: Optional[str] = None
        try:
            if self._settings_dir.is_symlink() or self._settings_file.is_symlink():
                LOGGER.error("Refusing to save settings to symlink path")
                return
            self._settings_dir.mkdir(parents=True, exist_ok=True)
            fd, tmp_name = tempfile.mkstemp(
                dir=str(self._settings_dir), prefix=".settings.", suffix=".tmp"
            )
            with os.fdopen(fd, "w", encoding="utf-8") as fp:
                json.dump(self._settings, fp, indent=2, sort_keys=True)
                fp.flush()
                os.fsync(fp.fileno())
            os.chmod(tmp_name, 0o600)
            os.replace(tmp_name, self._settings_file)
            tmp_name = None
        except Exception as exc:
            LOGGER.error("Failed to save settings: %s", exc)
            if tmp_name:
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass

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

    async def _native_i2c_detect_displays(self) -> List[Dict[str, Any]]:
        """
        Pure-Python DDC/CI display discovery over /dev/i2c-*.
        Used automatically when `ddcutil` is unavailable (e.g. stock SteamOS).
        """
        buses = self._list_i2c_buses()
        if not buses:
            return []
        drm_map = await asyncio.to_thread(_map_drm_connectors_by_bus)
        mult = float(self._settings.get("sleep_multiplier", 0.5))
        found: List[Dict[str, Any]] = []
        disp_num = 0

        for bus in buses:
            connector = drm_map.get(bus, "")
            if connector and _is_internal_connector(connector):
                continue

            lock = self._get_bus_lock(bus)
            async with lock:
                edid_raw = await asyncio.to_thread(_native_i2c_read_edid_sync, bus)
                if edid_raw is None:
                    continue
                edid_info = parse_edid(edid_raw)
                if edid_info is None:
                    continue

                vcp = await asyncio.to_thread(_native_i2c_get_vcp_sync, bus, mult)
                disp_num += 1
                entry = _build_display_entry(
                    display_number=disp_num,
                    bus=bus,
                    drm_connector=connector,
                    manufacturer=edid_info["manufacturer"],
                    model=edid_info["model"],
                    serial=edid_info["serial"],
                )
                if vcp is not None:
                    cur_raw, max_raw = vcp
                    entry["raw_value"] = cur_raw
                    entry["max_value"] = max_raw
                    entry["brightness"] = raw_to_percent(cur_raw, max_raw)
                    entry["ddc_supported"] = True
                    entry["error"] = None
                else:
                    entry["ddc_supported"] = False
                    entry["error"] = "DDC/CI brightness (VCP 0x10) not supported or disabled in OSD"
                found.append(entry)

        return found

    async def _query_bus_brightness(self, bus: int) -> Optional[Tuple[int, int]]:
        binary = self._find_ddcutil()
        mult = float(self._settings.get("sleep_multiplier", 0.5))
        lock = self._get_bus_lock(bus)

        if not binary:
            async with lock:
                return await asyncio.to_thread(_native_i2c_get_vcp_sync, bus, mult)

        async with lock:
            cmd = [
                binary,
                "getvcp",
                "10",
                "--bus",
                str(bus),
                "--terse",
                "--sleep-multiplier",
                str(mult),
            ]
            rc, stdout, stderr = await self._run_command(cmd, timeout=6.0)
            if rc != 0 and ("Unknown option" in stderr or "unrecognized option" in stderr.lower()):
                cmd = [binary, "getvcp", "10", "--bus", str(bus), "--terse"]
                rc, stdout, stderr = await self._run_command(cmd, timeout=6.0)
            if rc == 0:
                parsed = parse_vcp_brightness(stdout)
                if parsed is not None:
                    return parsed

            await asyncio.sleep(0.15)
            retry_mult = str(min(2.0, max(1.0, mult * 1.5)))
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
                sanitize_text(stderr or stdout),
            )
            return None

    async def _apply_bus_brightness(self, bus: int, percent: int) -> bool:
        disp = self._displays.get(bus)
        if disp is None:
            return False

        max_val = int(disp.get("max_value", 100) or 100)
        raw_val = percent_to_raw(percent, max_val)
        mult = float(self._settings.get("sleep_multiplier", 0.5))
        binary = self._find_ddcutil()
        lock = self._get_bus_lock(bus)

        if not binary:
            async with lock:
                ok, err_msg = await asyncio.to_thread(
                    _native_i2c_set_vcp_sync, bus, raw_val, mult
                )
            if ok:
                disp["raw_value"] = raw_val
                disp["brightness"] = raw_to_percent(raw_val, max_val)
                disp["error"] = None
                self._last_error = None
                return True
            clean_err = sanitize_text(err_msg)
            disp["error"] = clean_err
            self._last_error = f"Bus {bus}: {clean_err}"
            LOGGER.warning("native I2C setvcp 10 %s failed on bus %s: %s", raw_val, bus, clean_err)
            return False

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
                str(mult),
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

            if bus in self._pending_targets:
                return False

            await asyncio.sleep(0.12)
            retry_mult = str(min(2.0, max(1.0, mult * 1.5)))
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

            err_msg = sanitize_text(stderr or stdout or f"ddcutil exited with code {rc}")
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

    def _enqueue_bus_brightness(self, bus: int, percent: Any) -> bool:
        if self._unloading or bus not in self._displays:
            return False
        disp = self._displays[bus]
        if not disp.get("ddc_supported", True):
            return False

        min_b = int(self._settings.get("min_brightness", 0))
        max_b = int(self._settings.get("max_brightness", 100))
        clamped = clamp_int(percent, min_b, max_b, disp.get("brightness", 50))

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
                if self._count_i2c_devices() == 0:
                    self._displays.clear()
                    self._display_order.clear()
                    self._last_error = (
                        "No /dev/i2c-* devices found and ddcutil is not installed. "
                        "Ensure i2c-dev kernel module is available."
                    )
                    return await self.get_status()

                discovered = await self._native_i2c_detect_displays()
                new_displays: Dict[int, Dict[str, Any]] = {}
                new_order: List[int] = []
                for item in discovered:
                    bus = item["bus"]
                    prev = self._displays.get(bus)
                    if not item["ddc_supported"] and prev is not None and prev.get("ddc_supported"):
                        item["raw_value"] = prev["raw_value"]
                        item["max_value"] = prev["max_value"]
                        item["brightness"] = prev["brightness"]
                        item["ddc_supported"] = True
                        item["error"] = "Temporary DDC read timeout"
                    new_displays[bus] = item
                    new_order.append(bus)

                self._displays = new_displays
                self._display_order = new_order
                self._last_detect_ts = time.time()
                self._last_error = None
                LOGGER.info(
                    "Detected %d display(s) via native I2C DDC/CI backend", len(new_order)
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
                self._last_error = sanitize_text(
                    stderr or f"ddcutil detect failed with exit code {rc}", 240
                )
                LOGGER.warning("ddcutil detect error: %s", self._last_error)
                return await self.get_status()

            parsed = parse_detect_output(stdout)
            new_displays = {}
            new_order = []

            for item in parsed:
                bus = item["bus"]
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

            LOGGER.info("Detected %d DDC/CI display(s) via ddcutil", len(new_order))
            return await self.get_status()

    async def get_status(self) -> Dict[str, Any]:
        """Return full plugin status, detected displays, diagnostics, and settings."""
        binary = self._find_ddcutil()
        if binary and not self._ddcutil_version:
            await self._detect_ddcutil_version()

        return {
            "plugin_version": PLUGIN_VERSION,
            "backend_mode": self._get_backend_mode(),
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
        bus_int = parse_bus_id(bus)
        if bus_int is None:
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
        bus_int = parse_bus_id(bus)
        if bus_int is None:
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
    # Hardened GitHub Releases self-updater RPC methods
    # ------------------------------------------------------------------

    def _fetch_latest_release_sync(self) -> Dict[str, Any]:
        raw_bytes = https_get_bytes(
            GITHUB_LATEST_RELEASE_URL,
            allowed_hosts=ALLOWED_API_HOSTS,
            max_bytes=MAX_API_RESPONSE_BYTES,
            timeout=15.0,
            accept="application/vnd.github+json",
        )
        data = json.loads(raw_bytes.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("Unexpected GitHub release response")
        if data.get("draft") or data.get("prerelease"):
            raise ValueError("Latest release is not a stable release")

        tag = sanitize_text(str(data.get("tag_name", "")), 64)
        parsed_ver = parse_semver(tag)
        if parsed_ver is None:
            raise ValueError(f"Unparseable release tag: {tag!r}")

        normalized_ver = f"{parsed_ver[0]}.{parsed_ver[1]}.{parsed_ver[2]}"
        assets = data.get("assets") or []
        download_url = ""
        asset_name = ""
        asset_size = 0
        for asset in assets:
            if not isinstance(asset, dict):
                continue
            name = str(asset.get("name", ""))
            url = str(asset.get("browser_download_url", ""))
            if name.lower().endswith(".zip") and url.startswith(GITHUB_DOWNLOAD_PREFIX):
                validate_https_url(url, ALLOWED_DOWNLOAD_HOSTS)
                download_url = url
                asset_name = sanitize_text(name, 128)
                asset_size = int(asset.get("size") or 0)
                break

        if not download_url:
            raise ValueError("No valid ZIP asset found on latest GitHub release")

        return {
            "ok": True,
            "current_version": PLUGIN_VERSION,
            "latest_version": normalized_ver,
            "tag_name": tag,
            "release_name": sanitize_text(str(data.get("name") or tag), 128),
            "release_url": f"https://github.com/{GITHUB_OWNER}/{GITHUB_REPO}/releases/tag/{tag}",
            "download_url": download_url,
            "asset_name": asset_name,
            "asset_size": asset_size,
            "update_available": is_newer_version(normalized_ver, PLUGIN_VERSION),
            "error": None,
        }

    async def check_for_updates(self) -> Dict[str, Any]:
        """Query GitHub Releases API to check whether a newer stable version exists."""
        try:
            info = await asyncio.to_thread(self._fetch_latest_release_sync)
            self._latest_release_cache = info
            return dict(info)
        except urllib.error.HTTPError as exc:
            err = f"GitHub API HTTP {exc.code}"
        except urllib.error.URLError as exc:
            err = f"Network error: {sanitize_text(str(exc.reason), 120)}"
        except Exception as exc:
            err = sanitize_text(str(exc), 160)
        LOGGER.warning("Update check failed: %s", err)
        return {
            "ok": False,
            "current_version": PLUGIN_VERSION,
            "latest_version": None,
            "tag_name": None,
            "release_name": None,
            "release_url": f"https://github.com/{GITHUB_OWNER}/{GITHUB_REPO}/releases",
            "download_url": None,
            "asset_name": None,
            "asset_size": 0,
            "update_available": False,
            "error": err,
        }

    def _download_and_install_sync(self, download_url: str, expected_version: str) -> Dict[str, Any]:
        if not download_url.startswith(GITHUB_DOWNLOAD_PREFIX):
            raise ValueError("Download URL does not match official repository releases")
        validate_https_url(download_url, ALLOWED_DOWNLOAD_HOSTS)

        zip_bytes = https_get_bytes(
            download_url,
            allowed_hosts=ALLOWED_DOWNLOAD_HOSTS,
            max_bytes=MAX_UPDATE_ZIP_BYTES,
            timeout=30.0,
            accept="application/octet-stream",
        )

        staging_base = Path(tempfile.mkdtemp(prefix="dbc-update-"))
        try:
            os.chmod(staging_base, 0o700)
            staged_root, archive_version = validate_and_extract_update_zip(zip_bytes, staging_base)
            if parse_semver(archive_version) != parse_semver(expected_version):
                raise ValueError(
                    f"Archive version ({archive_version}) does not match release ({expected_version})"
                )
            installed_files = install_staged_update(staged_root, self._plugin_dir)
            return {
                "ok": True,
                "installed_version": archive_version,
                "files_updated": len(installed_files),
                "reload_required": True,
                "error": None,
            }
        finally:
            shutil.rmtree(staging_base, ignore_errors=True)

    async def install_latest_update(self) -> Dict[str, Any]:
        """Download, verify, and atomically install the latest GitHub release."""
        async with self._get_update_lock():
            info = await self.check_for_updates()
            if not info.get("ok"):
                return {
                    "ok": False,
                    "installed_version": None,
                    "files_updated": 0,
                    "reload_required": False,
                    "error": info.get("error") or "Update check failed",
                }
            if not info.get("update_available"):
                return {
                    "ok": True,
                    "installed_version": PLUGIN_VERSION,
                    "files_updated": 0,
                    "reload_required": False,
                    "already_up_to_date": True,
                    "error": None,
                }
            download_url = str(info.get("download_url") or "")
            expected_version = str(info.get("latest_version") or "")
            try:
                result = await asyncio.to_thread(
                    self._download_and_install_sync, download_url, expected_version
                )
                LOGGER.info(
                    "Installed Decky Brightness Control v%s (%d files updated)",
                    result["installed_version"],
                    result["files_updated"],
                )
                return result
            except Exception as exc:
                err = sanitize_text(str(exc), 200)
                LOGGER.error("Self-update failed: %s", err)
                return {
                    "ok": False,
                    "installed_version": None,
                    "files_updated": 0,
                    "reload_required": False,
                    "error": err,
                }

    # ------------------------------------------------------------------
    # Decky Loader lifecycle hooks
    # ------------------------------------------------------------------

    async def _main(self) -> None:
        self._unloading = False
        self._load_settings()
        LOGGER.info(
            "Decky Brightness Control v%s starting (backend=%s)",
            PLUGIN_VERSION,
            self._get_backend_mode(),
        )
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
