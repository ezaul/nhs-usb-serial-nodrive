# NHS USB Serial NO Drive Monitor (`nhs_hotplug_usb_nodrive`)

A standalone, lightweight, **driverless** Python terminal monitor for **NHS UPS (Nobreak)** units (Sinusoidal, Line-Interactive, and Online series) connected via USB CDC-ACM (`/dev/ttyACM*`) on Linux and Raspberry Pi.

This tool communicates directly with the UPS using the **NHS 3.0 Serial Protocol**—eliminating the need to install or configure the Network UPS Tools (`nut`) daemon or proprietary vendor software—while featuring automatic **USB hotplug reconnection** and a real-time **ANSI bar-graph TUI dashboard**.

---

## Features

- **Driverless Direct USB Serial Communication:** Talks directly to `/dev/nobreak_nhs` or `/dev/ttyACM*` at `2400 bps, 8N1`.
- **USB Hotplug & Auto-Reconnect:** Safely handles cable disconnections and reconnections without crashing.
- **Auto-Detection of 90+ NHS Models:** Identifies the UPS hardware model code (`HWINFO 0x83`), serial number, firmware/hardware revisions, and loads factory power ratings (`VA`, `Watts`, `Power Factor`, `Inverter Efficiency`, and `Battery Bank` configuration).
- **Calibrated Electrical & Runtime Metrics:** Computes battery bank voltage, charge percentage (`10.8V–13.2V` per 12V unit scale), real inverter discharge current, and remaining battery runtime using factory calibration curves and Peukert's law.
- **Terminal Bar-Graph TUI & Raspberry Pi USB Port Diagram:** Displays real-time vertical bar graphs for Battery Charge, Battery Voltage, Input VAC, Output VAC, and Load %, plus a physical USB port diagram highlighting which port the UPS is plugged into on a **Raspberry Pi 3 Model B+**.

---

## Requirements

- **OS:** Linux (Raspberry Pi OS, Debian, Ubuntu, etc.)
- **Python:** Python 3.7 or higher
- **Dependency:** `pyserial`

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

## Credits & Acknowledgments

- Protocol framing, model specifications, and battery/runtime calculation formulas are derived from the open-source **`nhs_ser.c`** driver in the [Network UPS Tools (NUT)](https://github.com/networkupstools/nut) project, developed by **Lucas Willian Bocchi** and **Jim Klimov**.

---

## License

This project is licensed under the **MIT License** — see the [LICENSE](LICENSE) file for details.
