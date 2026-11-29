# NHS USB Serial NO Drive Monitor (`nhs_hotplug_usb_nodrive`)

A standalone, lightweight, **driverless** Python terminal monitor for **NHS UPS (Nobreak)** units (Sinusoidal, Line-Interactive, and Online series) connected via USB CDC-ACM (`/dev/ttyACM*`) on Linux and Raspberry Pi.

This tool communicates directly with the UPS using the **NHS 3.0 Serial Protocol**—eliminating the need to install or configure the Network UPS Tools (`nut`) daemon or proprietary vendor software—while featuring automatic **USB hotplug reconnection** and a real-time **ANSI bar-graph TUI dashboard**.

---

## Features

- **Driverless Direct USB Serial Communication:** Talks directly to `/dev/ttyACM0` (or custom udev symlink `/dev/nobreak_nhs`) at `2400 bps, 8N1`.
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

## Quick Start

1. **Clone the repository:**

```bash
git clone https://github.com/ezaul/nhs-usb-serial-nodrive.git
cd nhs-usb-serial-nodrive
```

2. **Grant serial port permissions (if not running as `root`):**

```bash
sudo usermod -aG dialout $USER
# Log out and back in for group changes to take effect
```

3. **Run the monitor:**

```bash
chmod +x nhs_hotplug_usb_nodrive.py
python3 nhs_hotplug_usb_nodrive.py
```

Press `Ctrl+C` at any time to cleanly send stop-stream commands to the UPS and exit.

---

## Optional: Persistent `udev` Symlink (`/dev/nobreak_nhs`)

The script automatically searches `/dev/nobreak_nhs`, `/dev/ttyACM0`, and `/dev/ttyACM1`. To bind your NHS UPS to a persistent device name regardless of which USB port you use:

1. Create `/etc/udev/rules.d/99-nhs-ups.rules`:

```udev
SUBSYSTEM=="tty", ATTRS{idVendor}=="04d8", ATTRS{idProduct}=="000a", SYMLINK+="nobreak_nhs", MODE="0666"
```

*(Note: Verify your UPS `idVendor` and `idProduct` with `lsusb` if needed.)*

2. Reload `udev` rules:

```bash
sudo udevadm control --reload-rules && sudo udevadm trigger
```

---

## Credits & Acknowledgments

- Protocol framing, model specifications, and battery/runtime calculation formulas are derived from the open-source **`nhs_ser.c`** driver in the [Network UPS Tools (NUT)](https://github.com/networkupstools/nut) project, developed by **Lucas Willian Bocchi** and **Jim Klimov**.

---

## License

This project is licensed under the **MIT License** — see the [LICENSE](LICENSE) file for details.
