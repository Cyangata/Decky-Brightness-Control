# Decky Brightness Control (v1.1.0)

![Decky Brightness Control](assets/banner.jpg)

A **Decky Loader** plugin to control the brightness of external TVs, monitors, and displays over **DDC/CI** on non-Steam Deck devices and docked Steam Decks, placing the brightness slider **directly above the Volume and Microphone sliders in Steam's Quick Access Menu (QAM)** — just like on the original Steam Deck.

---

## Features

- **Native Quick Settings (QAM) integration:** Injects the **Brightness** section right above the native **Audio** (Volume & Microphone) sliders inside Steam's Quick Settings tab instead of burying it only inside the Decky plugins menu.
- **100% native gamepad & theme support:** Uses SteamOS's own `PanelSection`, `SliderField`, and localized section title, preserving native D-pad/stick navigation and CSS Loader theme compatibility.
- **Dual resilient DDC/CI backend:**
  - **Primary (`ddcutil`):** Used automatically whenever `ddcutil` is installed (e.g. Bazzite and desktop Linux), with automatic `LD_LIBRARY_PATH`/`LC_ALL=C` sanitization and compatibility across `ddcutil` 1.x, 2.x, and 3.x.
  - **Built-in Native I2C Fallback (zero external dependencies):** Pure-Python VESA DDC/CI + EDID communication directly over `/dev/i2c-*` when `ddcutil` is not installed (such as stock SteamOS on a docked Steam Deck).
  - Per-bus I2C locking, latest-value coalescing queue for smooth controller adjustment, automatic retries on transient I2C errors, and automatic skipping of internal/non-DDC panels.
- **Multi-display support:** Use a single unified slider across all enabled external displays or separate sliders per monitor.
- **Safe & fault-tolerant:** Wrapped in a dedicated React `ErrorBoundary` with clean teardown on `onDismantle` so it never disrupts Steam's native Quick Access Menu.

---

## Requirements

1. **Decky Loader** (v3.0 or newer).
2. **DDC/CI enabled** in your monitor or TV's on-screen display (OSD) menu.
3. **`ddcutil`** *(recommended, optional in v1.1.0+)*:
   - Pre-installed on **Bazzite**.
   - On **stock SteamOS**, the built-in native `/dev/i2c-*` backend works out of the box with no extra packages required.
   - Optional manual install on other distros: `sudo pacman -S ddcutil` / `sudo dnf install ddcutil` / `sudo apt install ddcutil`.

---

## Installation

1. Go to the **[Releases](https://github.com/Cyangata/Decky-Brightness-Control/releases)** page and download **`Decky.Brightness.Control.zip`** (or `Decky Brightness Control.zip`) from the latest release.
2. In Gaming Mode / Big Picture Mode, open the **Decky Loader** menu (plug icon).
3. Open **Settings** (gear icon) and enable **Developer Mode**.
4. In the **Developer** tab, select **Install Plugin from ZIP**.
5. Pick the downloaded `.zip` file and confirm.

---

## Usage

1. Open Steam's **Quick Access Menu (QAM)** (`...` or `Steam + A` / `Guide + A`) and navigate to the **Quick Settings** tab (gear icon).
2. The **Brightness** slider appears directly **above the Volume and Microphone sliders**.
3. Adjust brightness with your controller D-pad or joystick just like on a Steam Deck.

### Additional Settings (Optional)

Open **Decky Brightness Control** from the Decky plugins list to configure:

- **Show above Volume & Mic (QAM):** Toggle native Quick Settings injection on or off.
- **Unified slider:** Control all enabled external displays with one slider, or show an individual slider per display.
- **Auto-hide if no displays / Hide if native slider exists:** Keep Quick Settings clean when no DDC/CI monitor is connected or when Steam already displays a built-in brightness slider.
- **Slider step size (`1%`, `2%`, `5%`, `10%`):** Brightness increment per controller press.
- **DDC/CI timing (`0.2x`–`1.5x`):** Increase if a slower TV or monitor drops commands or flickers.
- **Minimum & Maximum brightness:** Clamp the usable brightness range (for example, `5%`–`100%` if your monitor gets too dark at `0%`).
- **Rescan Displays & Diagnostics:** Refresh hot-plugged monitors and inspect active DDC backend (`ddcutil` or built-in native I2C), `/dev/i2c-*` count, and QAM hook status.

---

## Troubleshooting

- **No displays detected:** Check your monitor/TV OSD settings to confirm **DDC/CI** is set to **On**, then press **Rescan Displays** in the plugin panel.
- **Sluggish or skipped updates on a TV:** Increase **DDC/CI timing** to `Safe (1.0x)` or `Strict / TVs (1.5x)`.

---

## Building from Source (pnpm v9)

```bash
pnpm install --frozen-lockfile
pnpm run typecheck
pnpm run build
pnpm run test:frontend
pnpm run test:backend
pnpm run package
```

This builds, tests, and packages a verified `Decky Brightness Control.zip` archive.

## License

MIT — see [LICENSE](LICENSE).
