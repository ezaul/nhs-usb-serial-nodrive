# NHS USB Serial NO Drive Monitor (`nhs_hotplug_usb_nodrive`)

A standalone, lightweight, **driverless** Python terminal monitor for **NHS UPS (Nobreak)** units (Sinusoidal, Line-Interactive, and Online series) connected via USB CDC-ACM (`/dev/ttyACM*`) on Linux and Raspberry Pi.

This tool communicates directly with the UPS using the **NHS 3.0 Serial Protocol**—eliminating the need to install or configure the Network UPS Tools (`nut`) daemon or proprietary vendor software—while featuring automatic **USB hotplug reconnection**, a real-time **ANSI bar-graph TUI dashboard** and a **Raspberry Pi system panel** (network, temperature, memory, power and USB port map).

![NHS UPS monitor](image/nhs_tela_test-USB3-ON.png)

---

## Features

- **Driverless Direct USB Serial Communication:** Talks directly to `/dev/nobreak_nhs` or `/dev/ttyACM*` at `2400 bps, 8N1`.
- **USB Hotplug & Auto-Reconnect:** Safely handles cable disconnections and reconnections without crashing.
- **Auto-Detection of 90+ NHS Models:** Identifies the UPS hardware model code (`HWINFO 0x83`), serial number, firmware/hardware revisions, and loads factory power ratings (`VA`, `Watts`, `Power Factor`, `Inverter Efficiency`, and `Battery Bank` configuration).
- **Calibrated Electrical & Runtime Metrics:** Computes battery bank voltage, charge percentage (`10.8V–13.2V` per 12V unit scale), real inverter discharge current, and remaining battery runtime using factory calibration curves and Peukert's law.
- **Terminal Bar-Graph TUI:** Real-time vertical bar graphs for Battery Charge, Battery Voltage, Input VAC, Output VAC, and Load %.

### Raspberry Pi system panel

Shown below the UPS dashboard:

- **Automatic board identification:** `get_board_model()` reads `/proc/device-tree/model` (falling back to `/sys/firmware/devicetree/base/model`, then DMI on x86) and shows the exact board in **orange** (e.g. `RASPBERRY PI 3 MODEL B PLUS REV 1.3`, Raspberry Pi 4, Raspberry Pi 5...). `RASPBERRY PI 3 MODEL B+` is used only as a fallback.
- **Wired network detection:** the first wired interface (`eth*` / `en*`, preferring the one with link) is detected automatically and shown inside the **LAN Ethernet** box (`1-1.1.1`):
  - **Link up:** blue box, `[ONLINE]` in green, **IPv4 address** in bright white and the **link speed** (`100 Mbps`, `1 Gbps`...) read from `/sys/class/net/<iface>/speed`.
  - **No link / cable unplugged:** the whole box turns **red** with `[OFFLINE]`.
- **Physical USB port diagram:** blue port boxes showing where the UPS is plugged in. The port holding the UPS shows **`Connected`** in green; the other ports show **`Disconnected`** in orange.
- **SoC temperature:** read from the thermal zone (cyan, yellow from 70 °C, red from 80 °C).
- **RAM usage:** percentage bar plus used/total in MB.
- **Estimated power draw:** Raspberry Pi supply current (see note below).
- **Aligned layout:** all rows are padded by visible width (ANSI codes ignored, wide glyphs such as `⚡` counted as two columns) so the borders stay aligned.

> **Note on the `Pwr` reading:** the Raspberry Pi 3 B+ has no current sensor, so the value is an **estimate** interpolated from the CPU load between a typical idle current (`PI_IDLE_MA = 459`) and full load (`PI_FULL_MA = 1130`). Adjust these constants at the top of the script to calibrate it.

---

## Screenshots

The monitor highlights, in green, the Raspberry Pi USB port where the UPS is plugged in (`Connected`); the other ports show `Disconnected` in orange.

| UPS on USB port 1 | UPS on USB port 2 |
|:---:|:---:|
| ![USB1](image/nhs_tela_test-USB1-ON.png) | ![USB2](image/nhs_tela_test-USB2-ON.png) |

| UPS on USB port 3 | UPS on USB port 4 |
|:---:|:---:|
| ![USB3](image/nhs_tela_test-USB3-ON.png) | ![USB4](image/nhs_tela_test-USB4-ON.png) |

| UPS disconnected |
|:---:|
| ![OFF](image/nhs_tela_test-OFF.png) |

---

## Requirements

- **OS:** Linux (Raspberry Pi OS, Debian, Ubuntu, etc.)
- **Python:** Python 3.7 or higher
- **Dependency:** `pyserial`
- **Terminal:** a terminal with ANSI colors (256-color support recommended for the orange title) and a window of at least **95 columns**.

Install `pyserial` via `apt` or `pip`:

```bash
sudo apt update && sudo apt install -y python3-serial
# OR
pip3 install pyserial
```

---

## Mandatory Raspberry Pi USB Host Configuration

On Raspberry Pi OS (Bookworm / Bullseye and newer), configuring the USB controller in host mode via `dwc2` is **mandatory** for stable CDC-ACM serial communication with the NHS UPS:

1. Edit `/boot/firmware/config.txt`:

```bash
sudo nano /boot/firmware/config.txt
```

2. Add the following line under `[all]` (or at the end of the file):

```ini
dtoverlay=dwc2,dr_mode=host
```

3. Save the file and reboot the Raspberry Pi:

```bash
sudo reboot
```

---

## Best Practices: Persistent `udev` Symlink & USB Power Management

The script automatically searches `/dev/nobreak_nhs`, `/dev/ttyACM0`, and `/dev/ttyACM1`. As a **best practice** for production environments, configure a dedicated `udev` rule to:
- Bind your NHS UPS (`0925:1241`) to a persistent `/dev/nobreak_nhs` symlink regardless of which physical USB port is used;
- Prevent `ModemManager` from probing the serial port (`ID_MM_DEVICE_IGNORE="1"`);
- Disable USB autosuspend (`power/control="on"`, `autosuspend_delay_ms="-1"`) to avoid random disconnects;
- Grant access permissions (`GROUP="nut"`, `MODE="0660"`).

1. Create `/etc/udev/rules.d/99-nhs-ser.rules`:

```bash
sudo nano /etc/udev/rules.d/99-nhs-ser.rules
```

2. Add the following rules:

```udev
ACTION=="add|bind|change", SUBSYSTEM=="usb", ATTR{idVendor}=="0925", ATTR{idProduct}=="1241", ENV{ID_MM_DEVICE_IGNORE}="1", TEST=="power/control", ATTR{power/control}="on", ATTR{power/autosuspend_delay_ms}="-1"
ACTION=="add|change", SUBSYSTEM=="tty", ATTRS{idVendor}=="0925", ATTRS{idProduct}=="1241", SYMLINK+="nobreak_nhs", GROUP="nut", MODE="0660"
```

*(Note: Ensure your user belongs to the `nut` or `dialout` group, e.g., `sudo usermod -aG nut,dialout $USER`, and verify your UPS `idVendor` and `idProduct` with `lsusb` if using a different USB interface revision.)*

3. Reload `udev` rules and trigger the device:

```bash
sudo udevadm control --reload-rules && sudo udevadm trigger
```

---

## Quick Start

1. **Clone the repository:**

```bash
git clone https://github.com/ezaul/nhs-usb-serial-nodrive.git
cd nhs-usb-serial-nodrive
```

2. **Grant serial port permissions (if not running as `root`):**

```bash
sudo usermod -aG dialout,nut $USER
# Log out and back in for group changes to take effect
```

3. **Run the monitor:**

```bash
chmod +x nhs_hotplug_usb_nodrive.py
python3 nhs_hotplug_usb_nodrive.py
```

Press `Ctrl+C` at any time to cleanly send stop-stream commands to the UPS and exit.

---

## Configuration

Constants at the top of `nhs_hotplug_usb_nodrive.py`:

| Constant | Default | Description |
|---|---|---|
| `BAUD` | `2400` | Serial speed of the NHS protocol |
| `ETH_IFACE` | `eth0` | Fallback network interface when no `eth*` / `en*` is found |
| `PI_IDLE_MA` | `459` | Typical Raspberry Pi 3 B+ idle current (mA) used by the power estimate |
| `PI_FULL_MA` | `1130` | Typical current (mA) with all 4 cores at 100% |

---

## Limitations

- The USB port diagram and its port paths (`1-1.1.2`, `1-1.1.3`, `1-1.3`, `1-1.2`, LAN on `1-1.1.1`) match the **Raspberry Pi 3 Model B+**. On other boards the board name is detected correctly, but the diagram still uses the Pi 3 B+ layout.
- The `Pwr` value is an estimate, not a measurement.

---

## Changelog

### 1.1.0 — 2026-12-02
- Added the Raspberry Pi system panel: board model, LAN status/IP/speed, SoC temperature, RAM usage and estimated power draw.
- Added `get_board_model()` with device-tree, `/sys/firmware` and DMI detection.
- Added automatic wired interface detection (`eth*` / `en*`) with blue/red LAN box and `[ONLINE]` / `[OFFLINE]` status.
- USB ports now show `Connected` (green) / `Disconnected` (orange) with blue borders.
- Fixed dashboard column widths that pushed the right borders out of alignment.
- Footer now reads `Press Ctrl+C to exit | Hotplug USB Serial NHS NO Drive`.

### 1.0.0 — 2026-11-29
- Initial release: driverless NHS 3.0 serial monitor with hotplug reconnection and bar-graph TUI.

---

## Credits & Acknowledgments

- Protocol framing, model specifications, and battery/runtime calculation formulas are derived from the open-source **`nhs_ser.c`** driver in the [Network UPS Tools (NUT)](https://github.com/networkupstools/nut) project, developed by **Lucas Willian Bocchi** and **Jim Klimov**.

---

## License

This project is licensed under the **MIT License** — see the [LICENSE](LICENSE) file for details.
