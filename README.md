# Decky Brightness Control (v1.0.0)

A **Decky Loader** plugin to control the brightness of external TVs, monitors, and displays over **DDC/CI (`ddcutil`)** on non-Steam Deck devices (desktop Linux, HTPC, Bazzite, SteamOS, ChimeraOS, etc.), placing the brightness slider **directly above the Volume and Microphone sliders in Steam's Quick Access Menu (QAM)** — just like on the original Steam Deck.

---

## Features

- **Native Quick Settings (QAM) integration:** Injects the **Brightness** section right above the native **Audio** (Volume & Microphone) sliders inside Steam's Quick Settings tab instead of burying it only inside the Decky plugins menu.
- **100% native gamepad & theme support:** Uses SteamOS's own `PanelSection`, `SliderField`, and localized section title, preserving native D-pad/stick navigation and CSS Loader theme compatibility.
- **Resilient DDC/CI backend (`ddcutil`):**
  - Per-bus I2C locking and latest-value coalescing queue so rapid controller adjustments stay smooth without flooding the I2C bus and always settle on your exact final brightness value.
  - Automatic `LD_LIBRARY_PATH` and `LC_ALL=C` sanitization to avoid conflicts with Decky Loader's bundled runtime libraries and non-English system locales.
  - Automatic retries on transient I2C errors and compatibility across `ddcutil` 1.x, 2.x, and 3.x.
  - Cleanly skips non-DDC displays (`Invalid display`) and supports monitors whose VCP brightness scale differs from 0–100.
- **Multi-display support:** Use a single unified slider across all enabled external displays or separate sliders per monitor.
- **Safe & fault-tolerant:** Wrapped in a dedicated React `ErrorBoundary` with clean teardown on `onDismantle` so it never disrupts Steam's native Quick Access Menu.

---

## Requirements

1. **Decky Loader** (v3.0 or newer).
2. **`ddcutil`** installed on your system:
   - **Bazzite:** Pre-installed by default.
   - **Arch / SteamOS / CachyOS:** `sudo pacman -S ddcutil`
   - **Fedora:** `sudo dnf install ddcutil`
   - **Ubuntu / Debian:** `sudo apt install ddcutil`
3. **DDC/CI enabled** in your monitor or TV's on-screen display (OSD) menu.

---

## Installation

1. Go to the **[Releases](https://github.com/Cyangata/Decky-Brightness-Control/releases)** page and download **`Decky Brightness Control.zip`** from the latest release.
2. In Gaming Mode / Big Picture Mode, open the **Decky Loader** menu (plug icon).
3. Open **Settings** (gear icon) and enable **Developer Mode**.
4. In the **Developer** tab, select **Install Plugin from ZIP**.
5. Pick **`Decky Brightness Control.zip`** and confirm.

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
- **Rescan Displays & Diagnostics:** Refresh hot-plugged monitors and inspect `ddcutil`, `/dev/i2c-*`, and QAM hook status.

---

## Troubleshooting

- **No displays detected:** Check your monitor/TV OSD settings to confirm **DDC/CI** is set to **On**, then press **Rescan Displays** in the plugin panel.
- **Sluggish or skipped updates on a TV:** Increase **DDC/CI timing** to `Safe (1.0x)` or `Strict / TVs (1.5x)`.

---

## Building from Source

```bash
npm install
npm run typecheck
npm run build
npm run test:frontend
npm run test:backend
npm run package
```

This builds, tests, and packages a verified `Decky Brightness Control.zip` archive.

## License

MIT — see [LICENSE](LICENSE).
