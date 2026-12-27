<p align="center">
  <img src="assets/readme-icon.png" alt="Decky Brightness Control icon" width="128" height="128" />
</p>

<h1 align="center">Decky Brightness Control</h1>

<p align="center">
  A Decky Loader plugin for <strong>SteamOS</strong>, <strong>Bazzite</strong>, and desktop Linux that controls external TV and monitor brightness over <strong>DDC/CI</strong> — injecting the brightness slider directly above the native Volume and Microphone sliders in Steam's Quick Access Menu (QAM), just like on the original Steam Deck.
</p>

<p align="center">
  <img alt="Version" src="https://img.shields.io/badge/version-1.2.1-F5A623" />
  <img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-green" />
  <img alt="Platforms" src="https://img.shields.io/badge/OS-SteamOS%20%7C%20Bazzite%20%7C%20Linux-blue" />
  <img alt="Backend" src="https://img.shields.io/badge/backend-Python%20stdlib-yellow" />
</p>

---

## Overview

On desktop PCs, HTPCs, non-Steam Deck handhelds, and docked Steam Decks connected to an external monitor or TV, Steam hides the built-in Quick Settings brightness slider because no internal backlight device is exposed. **Decky Brightness Control** brings that native experience back without requiring you to dig into the Decky plugin menu every time:

- Injects a native **Brightness** section directly above the **Audio** (Volume & Microphone) sliders inside Steam's **Quick Settings** tab using SteamOS's own `PanelSection`, `SliderField`, and localized section header (`#QuickAccess_Tab_Settings_Section_Brightness_Title`).
- Uses **`ddcutil`** automatically wherever available (such as Bazzite and desktop Linux) and seamlessly falls back to a **built-in pure-Python VESA DDC/CI + EDID `/dev/i2c-*` engine** on systems without `ddcutil` (such as stock SteamOS on a docked Steam Deck).
- Coalesces rapid gamepad slider inputs per I2C bus so controller adjustments stay smooth, never flood the monitor, and always settle on the exact final target brightness.
- Includes a **built-in GitHub Release updater** directly inside the plugin's QAM menu with strict TLS host allowlisting and ZIP integrity verification.

---

## How It Works

```mermaid
flowchart LR
    Steam["Steam Gaming Mode\n(QAM Quick Settings)"] --> Patch["QAM Fiber Patch\n(qamQuickSettingsPatch.tsx)"]
    Patch --> Widget["QAMBrightnessSection\n(Above Volume & Mic)"]
    Widget <--> Store["Coalesced Store\n(store.ts / @decky/api)"]
    Panel["PluginPanel\n(Settings + Updater)"] <--> Store

    Store <--> Backend["Python Backend\n(main.py - stdlib only)"]
    Backend --> Queue["Per-Bus Async Lock\n& Latest-Value Queue"]

    Queue --> DDCUtil["Primary: ddcutil\n(clean env + LC_ALL=C)"]
    Queue --> NativeI2C["Fallback: Native I2C\n(VESA DDC/CI + EDID)"]

    DDCUtil --> Monitor["External Monitor / TV\n(/dev/i2c-* VCP 0x10)"]
    NativeI2C --> Monitor

    Backend -- "HTTPS allowlisted" --> Updater["GitHub Releases\nSelf-Updater"]
```

### Core Components

| Module | Responsibility |
| --- | --- |
| `main.py` | Pure-stdlib Python backend managing display discovery, `ddcutil` execution (with PyInstaller `LD_LIBRARY_PATH` sanitization and `LC_ALL=C`), pure-Python VESA DDC/CI + EDID `/dev/i2c-*` fallback, per-bus `asyncio.Lock` coalescing workers, atomic `0600` settings persistence, and the hardened GitHub Releases self-updater. |
| `src/patches/qamQuickSettingsPatch.tsx` | Locates Steam's QAM tab-panel `React.memo` renderer across `MemoComponent` and React 18/19 `SimpleMemoComponent` fibers (syncing `fiber.type` and `fiber.alternate.type`), identifies the Settings tab language-independently via `#QuickAccess_Tab_Settings_Title`, and injects the Brightness section cleanly above Audio without mutating frozen React props. |
| `src/components/QAMBrightnessSection.tsx` | Native SteamOS brightness section rendered above Volume and Microphone, supporting unified or per-display sliders, auto-refresh when stale, and optional auto-hide when no DDC/CI display or a native backlight slider is present. |
| `src/components/PluginPanel.tsx` | Decky plugin panel exposing direct fallback sliders, display enable/disable toggles, QAM layout options, DDC/CI timing & step tuning, diagnostics, and one-click GitHub Release updates. |
| `src/store.ts` & `src/components/ErrorBoundary.tsx` | Shared reactive state store with 60 ms frontend drag coalescing and a defensive React `ErrorBoundary` ensuring Steam's native QAM never breaks on any error or unload. |

---

## Features (v1.2.1)

### 1. Native Quick Settings (QAM) Injection
- Places the **Brightness** slider directly above the **Volume** and **Microphone** sliders inside Steam's Quick Settings tab.
- Preserves 100% native SteamOS gamepad navigation, focus rings, CSS Loader theme styling, and automatic Steam language localization.
- Gracefully falls back to the Decky plugin tab if a future Steam client update alters the QAM component tree.

### 2. Dual Resilient DDC/CI Backend
- **Primary (`ddcutil`):** Compatible across `ddcutil` 1.x, 2.x, and 3.x with automatic flag fallback, transient I2C retries, and sanitized subprocess environments.
- **Built-in Native I2C Fallback:** Zero-dependency VESA DDC/CI (`0x37`, VCP `0x10`) and EDID (`0x50`) implementation over `/dev/i2c-*` for stock SteamOS devices without `ddcutil`.
- Automatically skips internal laptop/handheld panels (`eDP`, `LVDS`, `DSI`) and `Invalid display` entries, and scales cleanly for monitors whose maximum VCP value differs from `100`.

### 3. Multi-Display & DDC/CI Tuning Controls
- **Unified or Per-Display mode:** Control all enabled external displays with one slider or expose individual sliders per monitor.
- **Gamepad step size:** Choose `1%`, `2%`, `5%`, or `10%` increments per D-pad press.
- **DDC/CI timing multiplier (`0.2x` – `1.5x`):** Tune bus wait timing for faster monitors or stricter TVs.
- **Safe min/max brightness clamping:** Prevent monitors from becoming unreadable at `0%`.

### 4. Built-in GitHub Release Self-Updater
- Check for the latest release directly from the plugin's QAM menu (**Updates → Check for Updates**).
- Download and install new versions with one click (**Install Update**) directly from official GitHub Releases without leaving Gaming Mode.

### 5. Resilience & Diagnostics
- Live diagnostics panel reporting QAM hook state, active DDC backend (`ddcutil` vs. built-in native I2C), detected `/dev/i2c-*` bus count, permissions, and plugin version.

---

## Requirements & Installation

### Requirements
1. **SteamOS**, **Bazzite**, or desktop Linux with **Decky Loader** (v3.0 or newer).
2. **DDC/CI enabled** in your monitor or TV's on-screen display (OSD) menu.
3. **`ddcutil`** *(recommended, optional)*: pre-installed on Bazzite; on stock SteamOS the built-in native `/dev/i2c-*` backend works out of the box with no extra packages required.

### Option A: One-Step Install from URL (Recommended)
1. In Steam Gaming Mode, open **QAM** → **Decky** → **Settings** (gear icon) → enable **Developer Mode**.
2. Open the **Developer** tab → **Install Plugin from URL**.
3. Paste the latest release URL:
   ```text
   https://github.com/Cyangata/Decky-Brightness-Control/releases/latest/download/Decky.Brightness.Control.zip
   ```

### Option B: Install from ZIP
1. Download `Decky.Brightness.Control.zip` from the [**Releases**](https://github.com/Cyangata/Decky-Brightness-Control/releases) page.
2. Open **Decky** → **Developer** → **Install Plugin from ZIP** and select the downloaded archive.

---

## Security & Safety Notes

- **Why `"flags": ["root"]` is used:** Accessing `/dev/i2c-*` and loading `i2c-dev` via `modprobe` requires root privileges on SteamOS and Linux distros without seat-level `i2c` udev ACLs.
- **Strict binary & device hygiene:** System binaries (`ddcutil`, `modprobe`) are resolved from trusted system directories first (rejecting world-writable or non-root-owned executables when running as root), executed exclusively via `create_subprocess_exec` (never `shell=True`), and `/dev/i2c-*` handles enforce integer bounds (`0..255`), `O_NOFOLLOW | O_CLOEXEC`, and character-device verification (`S_ISCHR`).
- **Symlink-safe atomic settings:** `settings.json` is written via `mkstemp` (`O_CREAT | O_EXCL | O_NOFOLLOW`, mode `0600`) and `os.replace`, rejecting symlinks and oversized files.
- **Hardened self-updater:** Fetches exclusively from hardcoded `Cyangata/Decky-Brightness-Control` GitHub HTTPS endpoints with verified TLS and redirect host allowlisting (`github.com`, `objects.githubusercontent.com`, `release-assets.githubusercontent.com`), enforces strict download/extraction size caps, blocks Zip-Slip path traversal and symlink entries, validates `plugin.json` identity and `main.py` AST syntax prior to staging, and atomically replaces plugin files without touching user settings.

---

## Development & Testing

The Python backend uses only the Python standard library (zero pip/C dependencies).

```bash
# Install frontend build dependencies (pnpm v9)
pnpm install --frozen-lockfile

# Type-check and build the Decky frontend bundle
pnpm run typecheck
pnpm run build

# Run frontend and backend unit/security tests
pnpm run test:frontend
pnpm run test:backend

# Build and validate Decky Brightness Control.zip
pnpm run package
```

---

## License

Licensed under the **MIT License** — see [LICENSE](LICENSE).

*Trademark notice:* Steam, SteamOS, and Steam Deck are registered trademarks of Valve Corporation. This is an independent, community-maintained open-source project with no official affiliation with Valve or Decky Loader.
