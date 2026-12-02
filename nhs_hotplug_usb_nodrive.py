#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
================================================================================
File:        nhs_hotplug_usb_nodrive.py
Version:     1.2.0
Author:      Ezaul Zillmer
Contact:     ezaulzillmer@gmail.com
Repository:  https://github.com/ezaul/nhs-usb-serial-nodrive
Created:     2026-11-29
Modified:    2026-12-02
License:     MIT License

Description:
    Real-time terminal monitor for NHS Sinusoidal / Line-Interactive / Online
    UPS units via direct USB CDC-ACM serial communication (driverless, without
    requiring NUT daemon or proprietary vendor software).

    Features:
      - Automatic USB hotplug detection and serial port reconnection.
      - Official NHS 3.0 serial protocol framing (Stop, Extended HWINFO 0x83,
        and continuous Status Data packets).
      - Built-in database of 90+ NHS UPS models with factory power ratings,
        inverter efficiency, battery bank specifications, and Peukert/calibrated
        runtime estimation.
      - Visual vertical bar-graph TUI dashboard and physical USB port mapping
        diagram for Raspberry Pi 3 Model B+.
      - Raspberry Pi system panel: board model/revision, LAN status (IP, link
        speed), SoC temperature, RAM usage and estimated power draw.
      - USB port layout selected automatically by board model (Pi 3B+, 3B/2B,
        4B/400, Zero) with a generic fallback that shows the real USB path.

Credits & Protocol Reference:
    Protocol reverse-engineering, model table, and electrical formulas adapted
    from the Network UPS Tools (NUT) `nhs_ser.c` driver by Lucas Willian Bocchi
    and Jim Klimov.

Requirements:
    - Python 3.7+
    - pyserial (`pip install pyserial` or `sudo apt install python3-serial`)

Usage:
    python3 nhs_hotplug_usb_nodrive.py

--------------------------------------------------------------------------------
MIT License

Copyright (c) 2026 Ezaul Zillmer

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
================================================================================
"""

import serial
import time
import os
import glob
import math
import re
import socket
import unicodedata
from datetime import datetime

PORTS_TO_TRY = ['/dev/nobreak_nhs', '/dev/ttyACM0', '/dev/ttyACM1']
BAUD = 2400
ETH_IFACE = 'eth0'

# Raspberry Pi 3 B+ typical supply current (mA): idle and 4 cores at 100% load.
# The Pi has no current sensor, so the power reading is an estimate from CPU load.
PI_IDLE_MA = 459
PI_FULL_MA = 1130

# Official NHS 3.0 Protocol Commands (from nhs_ser.c)
CMD_STOP_SHORT  = bytes([0xFF, 0x09, 0x53, 0x01, 0x00, 0x00, 0x00, 0x5D, 0xFE])
CMD_STOP_LONG   = bytes([0xFF, 0x09, 0x53, 0x81, 0x00, 0x00, 0x00, 0xDD, 0xFE])
CMD_INFO_COMPAT = bytes([0xFF, 0x05, 0x01, 0x06, 0xFE])
CMD_INFO_SHORT  = bytes([0xFF, 0x09, 0x53, 0x03, 0x00, 0x00, 0x00, 0x5F, 0xFE])
CMD_INFO_LONG   = bytes([0xFF, 0x09, 0x53, 0x83, 0x00, 0x00, 0x00, 0xDF, 0xFE])

# ANSI Terminal Colors
GREEN  = "\033[1;32m"
RED    = "\033[1;31m"
YELLOW = "\033[1;33m"
GRAY   = "\033[90m"
BLUE   = "\033[1;34m"
CYAN   = "\033[1;36m"
WHITE  = "\033[0;37m"
ORANGE = "\033[38;5;208m"
BWHITE = "\033[1;97m"
RESET  = "\033[0m"

# Official NHS Model Table (upscode: (desc, VA, watts, eff_inv, ah, runtime_hi, runtime_lo, bat_series))
NHS_MODELS = {
    1:   ("NHS COMPACT PLUS", 1000, 450, 80.0, 7, 300, 840, 1),
    2:   ("NHS COMPACT PLUS SENOIDAL", 1000, 0, 80.0, 0, 0, 0, 1),
    3:   ("NHS COMPACT PLUS RACK", 1000, 0, 80.0, 0, 0, 0, 1),
    4:   ("NHS PREMIUM PDV", 1500, 0, 80.0, 0, 0, 0, 1),
    5:   ("NHS PREMIUM PDV SENOIDAL", 1500, 0, 80.0, 0, 0, 0, 1),
    6:   ("NHS PREMIUM 1500VA", 1500, 750, 80.0, 58, 780, 2820, 1),
    7:   ("NHS PREMIUM 2200VA", 2200, 0, 80.0, 0, 0, 0, 1),
    8:   ("NHS PREMIUM SENOIDAL", 1500, 0, 80.0, 0, 0, 0, 1),
    9:   ("NHS LASER 2600VA", 2600, 0, 80.0, 0, 0, 0, 1),
    10:  ("NHS LASER 3300VA", 3300, 0, 80.0, 0, 0, 0, 1),
    11:  ("NHS LASER 2600VA ISOLADOR", 2600, 1560, 75.0, 58, 1020, 2400, 1),
    12:  ("NHS LASER SENOIDAL", 2600, 1560, 75.0, 58, 1020, 2400, 1),
    13:  ("NHS LASER ON-LINE", 2600, 0, 80.0, 0, 0, 0, 1),
    15:  ("NHS COMPACT PLUS 2003", 1000, 450, 80.0, 7, 300, 840, 1),
    16:  ("COMPACT PLUS SENOIDAL 2003", 1000, 0, 80.0, 0, 0, 0, 1),
    17:  ("COMPACT PLUS RACK 2003", 1000, 0, 80.0, 0, 0, 0, 1),
    18:  ("PREMIUM PDV 2003", 1500, 0, 80.0, 0, 0, 0, 1),
    19:  ("PREMIUM PDV SENOIDAL 2003", 1500, 0, 80.0, 0, 0, 0, 1),
    20:  ("PREMIUM 1500VA 2003", 1500, 750, 80.0, 58, 780, 2820, 1),
    21:  ("PREMIUM 2200VA 2003", 2200, 0, 80.0, 0, 0, 0, 1),
    22:  ("PREMIUM SENOIDAL 2003", 1500, 0, 80.0, 0, 0, 0, 1),
    23:  ("LASER 2600VA 2003", 2600, 0, 80.0, 0, 0, 0, 1),
    24:  ("LASER 3300VA 2003", 3300, 0, 80.0, 0, 0, 0, 1),
    25:  ("LASER 2600VA ISOLADOR 2003", 2600, 0, 80.0, 0, 0, 0, 1),
    26:  ("LASER SENOIDAL 2003", 2600, 1560, 75.0, 58, 1020, 2400, 1),
    27:  ("PDV ONLINE 2003", 1500, 0, 80.0, 0, 0, 0, 1),
    28:  ("LASER ONLINE 2003", 3300, 0, 80.0, 0, 0, 0, 1),
    29:  ("EXPERT ONLINE 2003", 5000, 0, 80.0, 0, 0, 0, 1),
    30:  ("MINI 2", 500, 0, 80.0, 0, 0, 0, 1),
    31:  ("COMPACT PLUS 2", 1000, 450, 80.0, 7, 300, 840, 1),
    32:  ("LASER ON-LINE", 2600, 0, 80.0, 0, 0, 0, 1),
    33:  ("PDV SENOIDAL 1500VA", 1500, 0, 80.0, 0, 0, 0, 1),
    34:  ("PDV SENOIDAL 1000VA", 1000, 0, 80.0, 0, 0, 0, 1),
    36:  ("LASER ONLINE 3750VA", 3750, 0, 80.0, 0, 0, 0, 1),
    37:  ("LASER ONLINE 5000VA", 5000, 4500, 90.0, 9, 240, 660, 1),
    38:  ("PREMIUM SENOIDAL 2000VA", 2000, 1800, 80.0, 7, 360, 840, 1),
    39:  ("LASER SENOIDAL 3500VA", 3500, 3150, 80.0, 7, 420, 900, 1),
    40:  ("PREMIUM PDV 1200VA", 1200, 600, 80.0, 45, 900, 2820, 1),
    41:  ("PREMIUM 1500VA", 1500, 750, 80.0, 58, 780, 2820, 1),
    42:  ("PREMIUM 2200VA", 2200, 0, 80.0, 0, 0, 0, 1),
    43:  ("LASER 2600VA", 2600, 0, 80.0, 0, 0, 0, 1),
    44:  ("LASER 3300VA", 3300, 0, 80.0, 0, 0, 0, 1),
    45:  ("COMPACT PLUS SENOIDAL 700VA", 700, 700, 80.0, 7, 300, 660, 1),
    46:  ("PREMIUM ONLINE 2000VA", 2000, 0, 80.0, 0, 0, 0, 1),
    47:  ("EXPERT ONLINE 10000VA", 10000, 0, 80.0, 0, 0, 0, 1),
    48:  ("LASER SENOIDAL 4200VA", 4200, 3780, 80.0, 9, 300, 840, 1),
    49:  ("NHS COMPACT PLUS EXTENDIDO 1500VA", 1500, 0, 80.0, 0, 0, 0, 1),
    50:  ("LASER ONLINE 6000VA", 6000, 6000, 94.0, 9, 240, 660, 1),
    51:  ("LASER EXT 3300VA", 3300, 1980, 75.0, 45, 1020, 2340, 1),
    52:  ("NHS COMPACT PLUS 1200VA", 1200, 550, 80.0, 7, 0, 0, 1),
    53:  ("LASER SENOIDAL 3000VA GII", 3000, 0, 80.0, 0, 0, 0, 1),
    54:  ("LASER SENOIDAL 3500VA GII", 3500, 3150, 80.0, 7, 420, 900, 1),
    55:  ("LASER SENOIDAL 4200VA GII", 4200, 3780, 80.0, 9, 300, 840, 1),
    56:  ("LASER ONLINE 3000VA", 3000, 0, 80.0, 0, 0, 0, 1),
    57:  ("LASER ONLINE 3750VA", 3750, 0, 80.0, 0, 0, 0, 1),
    58:  ("LASER ONLINE 5000VA", 5000, 4500, 90.0, 9, 240, 660, 1),
    59:  ("LASER ONLINE 6000VA", 6000, 6000, 94.0, 9, 240, 660, 1),
    60:  ("PREMIUM ONLINE 2000VA", 2000, 0, 80.0, 0, 0, 0, 1),
    61:  ("PREMIUM ONLINE 1500VA", 1500, 1050, 94.0, 9, 420, 1080, 1),
    62:  ("PREMIUM ONLINE 1200VA", 1200, 0, 80.0, 0, 0, 0, 1),
    63:  ("COMPACT PLUS II MAX 1400VA", 1400, 0, 80.0, 0, 0, 0, 1),
    64:  ("PREMIUM PDV MAX 2200VA", 2200, 1200, 80.0, 17, 420, 1020, 1),
    65:  ("PREMIUM PDV 3000VA", 3000, 0, 80.0, 0, 0, 0, 1),
    66:  ("PREMIUM SENOIDAL 2200VA GII", 2200, 1980, 80.0, 9, 360, 840, 1),
    67:  ("LASER PRIME SENOIDAL 3200VA GII", 3200, 2880, 80.0, 9, 300, 780, 1),
    68:  ("PREMIUM RACK ONLINE 3000VA", 3000, 2700, 94.0, 9, 300, 780, 1),
    69:  ("PREMIUM ONLINE 3000VA", 3000, 2700, 94.0, 5, 240, 660, 1),
    70:  ("LASER ONLINE 4000VA", 4000, 0, 80.0, 0, 0, 0, 1),
    71:  ("LASER ONLINE 7500VA", 7500, 0, 80.0, 0, 0, 0, 1),
    72:  ("LASER ONLINE BIFASICO 5000VA", 5000, 0, 80.0, 0, 0, 0, 1),
    73:  ("LASER ONLINE BIFASICO 6000VA", 6000, 0, 80.0, 0, 0, 0, 1),
    74:  ("LASER ONLINE BIFASICO 7500VA", 7500, 0, 80.0, 0, 0, 0, 1),
    75:  ("NHS MINI ST", 500, 0, 80.0, 0, 0, 0, 1),
    76:  ("NHS MINI 120", 120, 0, 80.0, 0, 0, 0, 1),
    77:  ("NHS MINI BIVOLT", 500, 0, 80.0, 0, 0, 0, 1),
    78:  ("PDV 600", 600, 250, 80.0, 45, 3600, 8280, 1),
    79:  ("NHS MINI MAX", 500, 0, 80.0, 0, 0, 0, 1),
    80:  ("NHS MINI EXT", 500, 0, 80.0, 0, 0, 0, 1),
    81:  ("NHS AUTONOMY PDV 4T", 4000, 0, 80.0, 0, 0, 0, 1),
    82:  ("NHS AUTONOMY PDV 8T", 8000, 0, 80.0, 0, 0, 0, 1),
    83:  ("NHS COMPACT PLUS RACK 1200VA", 1200, 500, 80.0, 7, 420, 1020, 1),
    84:  ("PDV SENOIDAL ISOLADOR 1500VA", 1500, 1500, 80.0, 7, 420, 960, 1),
    85:  ("NHS PDV RACK 1500VA", 1500, 1350, 80.0, 9, 300, 840, 1),
    86:  ("NHS PDV 1400VA S GII", 1400, 0, 80.0, 0, 0, 0, 1),
    87:  ("PDV SENOIDAL ISOLADOR 1500VA", 1500, 1500, 80.0, 7, 420, 960, 1),
    88:  ("LASER PRIME SENOIDAL ISOLADOR 2000VA", 2000, 0, 80.0, 0, 0, 0, 1),
    89:  ("PREMIUM SENOIDAL 2400VA GII", 2400, 2160, 80.0, 9, 300, 720, 1),
    90:  ("NHS PDV 1400VA S 8T GII", 1400, 0, 80.0, 0, 0, 0, 1),
    91:  ("PREMIUM ONLINE 2000VA", 2000, 0, 80.0, 0, 0, 0, 1),
    92:  ("LASER PRIME ONLINE 2200VA", 2200, 0, 80.0, 0, 0, 0, 1),
    93:  ("PREMIUM RACK ONLINE 2200VA", 2200, 0, 80.0, 0, 0, 0, 1),
    94:  ("PREMIUM SENOIDAL 2400VA GII", 2400, 2160, 80.0, 9, 300, 720, 1),
    95:  ("LASER ONLINE 10000VA", 10000, 0, 80.0, 0, 0, 0, 1),
    96:  ("LASER ONLINE BIFASICO 10000VA", 10000, 0, 80.0, 0, 0, 0, 1),
    97:  ("LASER SENOIDAL 3300VA GII", 3300, 1980, 75.0, 36, 720, 1680, 1),
    98:  ("LASER SENOIDAL 2600VA GII", 2600, 1560, 75.0, 58, 1020, 2400, 1),
    99:  ("PREMIUM SENOIDAL 3000VA GII", 3000, 0, 80.0, 0, 0, 0, 1),
    100: ("PREMIUM SENOIDAL 2200VA GII", 2200, 1980, 80.0, 9, 360, 840, 1),
    101: ("LASER ONLINE BIFASICO 4000VA", 4000, 0, 80.0, 0, 0, 0, 1),
    102: ("LASER ONLINE 12000VA", 12000, 0, 80.0, 0, 0, 0, 1),
    103: ("LASER ONLINE 8000VA", 8000, 6400, 94.0, 9, 240, 600, 1),
    104: ("PDV SENOIDAL ISOLADOR 1000VA", 1000, 1000, 80.0, 7, 420, 960, 1),
    105: ("MINI SENOIDAL 500VA", 500, 0, 80.0, 0, 0, 0, 1),
    106: ("LASER SENOIDAL 5000VA GII", 5000, 4500, 80.0, 9, 240, 660, 1),
    107: ("COMPACT PLUS SENOIDAL 1000VA", 1000, 0, 80.0, 0, 0, 0, 1),
    108: ("QUAD_COM 80A", 0, 0, 80.0, 0, 0, 0, 1),
    109: ("LASER ONLINE 5000VA", 5000, 4500, 90.0, 9, 240, 660, 1),
    113: ("PDV SENOIDAL ISOLADOR 700VA", 700, 0, 80.0, 0, 0, 0, 1),
}

def clear_screen():
    print("\033[H\033[J", end="")

ANSI_RE = re.compile(r"\033\[[0-9;]*m")

def strip_ansi(text):
    return ANSI_RE.sub("", text)

def vis_width(text):
    """Visible width in terminal columns (ANSI removed, wide glyphs like the bolt count as 2)."""
    return sum(2 if unicodedata.east_asian_width(c) in ("W", "F") else 1
               for c in strip_ansi(text))

def pad_right(text, width):
    vis_len = vis_width(text)
    if vis_len > width:
        return strip_ansi(text)[:width]
    return text + (" " * (width - vis_len))

def pad_center(text, width):
    vis_len = vis_width(text)
    if vis_len >= width:
        return text
    left = (width - vis_len) // 2
    right = width - vis_len - left
    return (" " * left) + text + (" " * right)

def get_usb_physical_port(dev_path):
    try:
        real_dev = os.path.basename(os.path.realpath(dev_path))
        sys_path = f"/sys/class/tty/{real_dev}/device"
        if os.path.exists(sys_path):
            usb_interface = os.path.basename(os.path.realpath(sys_path))
            return usb_interface.split(':')[0]
    except Exception:
        pass
    return "Unknown"

def get_bar_line(val, min_v, max_v, row_idx, total_rows=14, invert_warn=False):
    pct = max(0.0, min(1.0, (val - min_v) / (max_v - min_v))) if max_v > min_v else 0.0
    filled_rows = round(pct * total_rows)
    current_level = total_rows - row_idx

    if current_level <= filled_rows:
        return f"{GREEN}████{RESET}"
    else:
        if invert_warn and current_level > total_rows - 4:
            return f"{RED}----{RESET}"
        elif not invert_warn and current_level <= 3:
            return f"{RED}----{RESET}"
        return f"{GRAY}----{RESET}"

def calculate_nut_metrics(vdc_raw, pot_pct, is_battery_mode, hwinfo):
    """Computes official NUT metrics based on nhs_ser.c formulas."""
    model_code = hwinfo.get('model_code', 0)
    num_bat = hwinfo.get('num_batteries', 0)
    desc, va, watts, eff_inv, ah, rt_hi, rt_lo, bat_series = NHS_MODELS.get(
        model_code, ("NHS USB Serial NO Drive", 2600, 1560, 75.0, 58, 1020, 2400, 1)
    )
    if va == 0:
        va = 2600
    pf = (watts / va) if (watts > 0 and va > 0) else 0.9

    # Battery units covered by the voltage reading (BATTERY_FULL_RATIO = 1.05 * 12V)
    bat_units = max(1, round(vdc_raw / (12.0 * 1.05)))
    bat_nominal_read = 12.0 * bat_units

    bank_units = num_bat if (bat_series and num_bat > 0) else bat_units
    if bank_units < bat_units:
        bank_units = bat_units

    bank_volts = (vdc_raw / bat_units) * bank_units
    bank_nominal = 12.0 * bank_units

    # Charge scale: 10.8V (0%) to 13.2V (100%) per 12V battery (nhs_ser.c default)
    bat_empty = bat_nominal_read * 0.90
    bat_full  = bat_nominal_read * 1.10
    bat_pct = ((vdc_raw - bat_empty) * 100.0) / (bat_full - bat_empty)
    bat_pct = max(0.0, min(100.0, bat_pct))

    # Apparent (VA) and Active (W) Power
    pot_va = va * (pot_pct / 100.0)
    pot_w  = pot_va * pf

    # Real Battery Current (A) when discharging on inverter
    bat_current_a = 0.0
    if is_battery_mode and pot_w > 0 and vdc_raw > 0:
        bat_current_a = (pot_w / (eff_inv / 100.0)) / (bank_units * (vdc_raw / bat_units))

    # Calibrated or Peukert Runtime Estimation (seconds)
    full_runtime_sec = 0.0
    if rt_hi > 0 and rt_lo > rt_hi:
        exponent = math.log(rt_lo / rt_hi) / math.log(100.0 / 50.0)
        nominal_rt = rt_hi * math.pow(100.0 / 100.0, exponent)
        eff_load = max(0.10, math.pow(pot_pct / 100.0, exponent))
        full_runtime_sec = nominal_rt / eff_load
    elif pot_w > 0 and ah > 0 and bank_units > 0:
        i_disch = (pot_w / (eff_inv / 100.0)) / (bank_units * 12.0)
        if i_disch > (ah / 20.0):
            rt_hours = 20.0 * math.pow(ah / (i_disch * 20.0), 1.25)
        else:
            rt_hours = ah / i_disch
        full_runtime_sec = rt_hours * 3600.0

    rem_sec = int(round(full_runtime_sec * (bat_pct / 100.0)))
    if rem_sec > 0:
        h = rem_sec // 3600
        m = (rem_sec % 3600) // 60
        s = rem_sec % 60
        runtime_str = f"{h:02d}:{m:02d}:{s:02d}"
    else:
        runtime_str = "--:--:--"

    return {
        'model_name': desc,
        'va': va,
        'pf': pf,
        'ah': ah,
        'bank_units': bank_units,
        'bank_volts': bank_volts,
        'bank_nominal': bank_nominal,
        'bat_pct': bat_pct,
        'pot_va': pot_va,
        'pot_w': pot_w,
        'bat_current_a': bat_current_a,
        'runtime_str': runtime_str,
    }

def render_dashboard(data, phys_port, real_tty, hwinfo):
    # Fixed column widths for perfect alignment (Total = 93 chars)
    W_ESQ = 36
    W_BAT = 20
    W_IN  = 11
    W_OUT = 11
    W_LOD = 11

    border = (
        f"{GREEN}+{'-'*W_ESQ}+{'-'*W_BAT}+{'-'*W_IN}+{'-'*W_OUT}+{'-'*W_LOD}+{RESET}"
    )

    now_str = datetime.now().strftime("%a %b %d %H:%M:%S -03 %Y")
    print(border)
    print(
        f"{GREEN}|{RESET}{pad_center(now_str, W_ESQ)}"
        f"{GREEN}|{RESET}{pad_center('Battery', W_BAT)}"
        f"{GREEN}|{RESET}{pad_center('Input', W_IN)}"
        f"{GREEN}|{RESET}{pad_center('Output', W_OUT)}"
        f"{GREEN}|{RESET}{pad_center('Load', W_LOD)}"
        f"{GREEN}|{RESET}"
    )
    print(border)

    if data:
        vin     = data['vin']
        vout    = data['vout']
        carga   = data['carga']
        temp    = data['temp']
        metrics = calculate_nut_metrics(data['vdc_raw'], carga, data['s_battery_mode'], hwinfo)

        vbat          = metrics['bank_volts']
        bat_pct       = metrics['bat_pct']
        bat_current_a = metrics['bat_current_a']
        runtime_str   = metrics['runtime_str']
        model_display = metrics['model_name']

        if data['s_battery_mode']:
            status_str = f"{RED}ON BATTERY (OB){RESET}"
        elif data['s_charger_on']:
            status_str = "ONLINE / CHARGING"
        else:
            status_str = "ONLINE (OL)"

        chg_txt = "ACTIVE" if data['s_charger_on'] else "FLOAT"
        bat_cfg = f"{metrics['bank_units']}x{metrics['ah']}Ah/{metrics['bank_nominal']:.0f}V" if metrics['ah'] > 0 else f"{metrics['bank_units']}x12V"

        info_esq = [
            f" {GREEN}Model:{RESET} {model_display}",
            f" {GREEN}Status:{RESET} {status_str}",
            f" {GREEN}Runtime:{RESET} {runtime_str}",
            f" {GREEN}UPS temp:{RESET} {temp:.2f} °C",
            f" {GREEN}Battery:{RESET} {vbat:.2f} V, {bat_current_a:.2f} A",
            f" {GREEN}Input:{RESET} {vin:.2f} V",
            f" {GREEN}Output:{RESET} {vout:.2f} V",
            f" {GRAY}{'-'*(W_ESQ-2)}{RESET}",
            f" {GREEN}Power:{RESET} {metrics['pot_w']:.0f}W / {metrics['pot_va']:.0f}VA (PF {metrics['pf']:.2f})",
            f" {GREEN}Vin Min/Max:{RESET} {data['vin_min']:.0f}V / {data['vin_max']:.0f}V",
            f" {GREEN}Chg:{RESET} {chg_txt} ({bat_cfg})",
            f" {GREEN}S/N:{RESET} {hwinfo['serial']}",
            f" {GREEN}Info:{RESET} Code:{hwinfo['model_code']} HW:{hwinfo['hw']} SW:{hwinfo['sw']}",
            f" {GREEN}USB:{RESET} {real_tty} [{GREEN}{phys_port}{RESET}] Flags:0x{data['flags']:02X}"
        ]
    else:
        vin = vout = vbat = carga = bat_pct = 0.0
        info_esq = [
            f" {GREEN}Model:{RESET} NHS USB Serial NO Drive",
            f" {GREEN}Status:{RESET} {RED}DISCONNECTED{RESET}",
            f" {GREEN}Runtime:{RESET} --:--:--",
            f" {GREEN}UPS temp:{RESET} --.-- °C",
            f" {GREEN}Battery:{RESET} --.-- V, --.-- A",
            f" {GREEN}Input:{RESET} --.-- V",
            f" {GREEN}Output:{RESET} --.-- V",
            f" {GRAY}{'-'*(W_ESQ-2)}{RESET}",
            "", "", "",
            f" {GREEN}S/N:{RESET} {hwinfo['serial']}",
            f" {GREEN}Info:{RESET} Code:{hwinfo['model_code']} HW:{hwinfo['hw']} SW:{hwinfo['sw']}",
            f" {GREEN}USB:{RESET} Waiting for cable..."
        ]

    # Sub-header for Battery bars
    print(
        f"{GREEN}|{RESET}{' ' * W_ESQ}"
        f"{GREEN}|{RESET}{pad_center(f'{GREEN}Charge   Voltage{RESET}', W_BAT)}"
        f"{GREEN}|{RESET}{' ' * W_IN}"
        f"{GREEN}|{RESET}{' ' * W_OUT}"
        f"{GREEN}|{RESET}{' ' * W_LOD}"
        f"{GREEN}|{RESET}"
    )

    esc_chg = {0: "100", 3: " 80", 6: " 60", 8: " 40", 11: " 20", 13: "  0"}
    esc_vbt = {0: "34.0", 2: "32.0", 4: "30.0", 6: "28.0", 8: "26.0", 10: "24.0", 12: "21.0", 13: "19.0"}
    esc_vac = {0: "180", 3: "160", 6: "140", 8: "120", 10: "100", 12: " 80", 13: " 60"}
    esc_lod = {0: "125", 3: "100", 6: " 75", 9: " 50", 11: " 25", 13: "  0"}

    for r in range(14):
        b_chg = get_bar_line(bat_pct, 0, 100, r)
        b_vbt = get_bar_line(vbat, 19.0, 34.0, r, invert_warn=True)
        b_vin = get_bar_line(vin, 60.0, 180.0, r)
        b_vou = get_bar_line(vout, 60.0, 180.0, r)
        b_lod = get_bar_line(carga, 0.0, 125.0, r, invert_warn=True)

        l_chg = esc_chg.get(r, "   ")
        l_vbt = esc_vbt.get(r, "    ")
        l_vin = esc_vac.get(r, "   ")
        l_vou = esc_vac.get(r, "   ")
        l_lod = esc_lod.get(r, "   ")

        col_esq = pad_right(info_esq[r], W_ESQ)
        col_bat = f" {b_chg} {YELLOW}{l_chg}{RESET}  {b_vbt} {YELLOW}{l_vbt}{RESET}"      # 20
        col_vin = f" {b_vin} {YELLOW}{l_vin}{RESET}  "      # 11
        col_vou = f" {b_vou} {YELLOW}{l_vou}{RESET}  "      # 11
        col_lod = f" {b_lod} {YELLOW}{l_lod}{RESET}  "      # 11

        print(
            f"{GREEN}|{RESET}{col_esq}"
            f"{GREEN}|{RESET}{col_bat}"
            f"{GREEN}|{RESET}{col_vin}"
            f"{GREEN}|{RESET}{col_vou}"
            f"{GREEN}|{RESET}{col_lod}"
            f"{GREEN}|{RESET}"
        )

    rod_bat = f"{bat_pct:5.1f} %   {vbat:4.1f} VDC"
    rod_vin = f"{vin:5.1f} VAC"
    rod_vou = f"{vout:5.1f} VAC"
    rod_lod = f"{carga:5.1f} %"

    print(
        f"{GREEN}|{RESET}{' ' * W_ESQ}"
        f"{GREEN}|{RESET}{pad_center(rod_bat, W_BAT)}"
        f"{GREEN}|{RESET}{pad_center(rod_vin, W_IN)}"
        f"{GREEN}|{RESET}{pad_center(rod_vou, W_OUT)}"
        f"{GREEN}|{RESET}{pad_center(rod_lod, W_LOD)}"
        f"{GREEN}|{RESET}"
    )
    print(border)

# ------------------------------------------------------------------------------
# Raspberry Pi system information
# ------------------------------------------------------------------------------
FOOTER_TEXT = "Press Ctrl+C to exit | Hotplug USB Serial NHS NO Drive"

def read_file(path, default=None):
    try:
        with open(path, "r") as f:
            return f.read().strip()
    except Exception:
        return default

BOARD_FALLBACK = "RASPBERRY PI 3 MODEL B+"

def get_board_model():
    """Detects the running board: device tree (ARM), then DMI (x86), then fallback."""
    for path in ("/proc/device-tree/model", "/sys/firmware/devicetree/base/model"):
        raw = read_file(path)
        if raw:
            raw = raw.replace("\x00", "").strip()
            if raw:
                return raw.upper()
    vendor = read_file("/sys/class/dmi/id/sys_vendor", "")
    product = read_file("/sys/class/dmi/id/product_name", "")
    dmi = f"{vendor} {product}".strip()
    if dmi:
        return dmi.upper()
    return BOARD_FALLBACK

def get_cpu_temp():
    """SoC temperature in Celsius (None if unavailable)."""
    raw = read_file("/sys/class/thermal/thermal_zone0/temp")
    try:
        return int(raw) / 1000.0
    except (TypeError, ValueError):
        return None

def get_ram_info():
    """Returns (used_mb, total_mb, used_pct) or None."""
    try:
        info = {}
        with open("/proc/meminfo") as f:
            for line in f:
                key, val = line.split(":", 1)
                info[key] = int(val.split()[0])
        total = info["MemTotal"] / 1024.0
        avail = info.get("MemAvailable", info.get("MemFree", 0)) / 1024.0
        used = total - avail
        return used, total, (used * 100.0 / total) if total > 0 else 0.0
    except Exception:
        return None

_cpu_prev = None

def get_cpu_load():
    """Overall CPU load (%) since the previous call (0.0 on the first call)."""
    global _cpu_prev
    try:
        with open("/proc/stat") as f:
            parts = [int(x) for x in f.readline().split()[1:]]
        idle = parts[3] + (parts[4] if len(parts) > 4 else 0)
        total = sum(parts[:8])
    except Exception:
        return 0.0
    prev, _cpu_prev = _cpu_prev, (idle, total)
    if prev is None:
        return 0.0
    d_total = total - prev[1]
    d_idle = idle - prev[0]
    if d_total <= 0:
        return 0.0
    return max(0.0, min(100.0, (d_total - d_idle) * 100.0 / d_total))

def estimate_pi_current_ma(cpu_load):
    """Estimated Pi supply current (mA), linear between idle and full CPU load."""
    return PI_IDLE_MA + (PI_FULL_MA - PI_IDLE_MA) * cpu_load / 100.0

def get_iface_ip(iface):
    """IPv4 address of an interface without external commands (Linux SIOCGIFADDR)."""
    try:
        import fcntl
        import struct
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            packed = fcntl.ioctl(s.fileno(), 0x8915,
                                 struct.pack("256s", iface[:15].encode()))
            return socket.inet_ntoa(packed[20:24])
        finally:
            s.close()
    except Exception:
        return None

def find_eth_iface():
    """First wired interface (eth*/en*), preferring one with link; falls back to ETH_IFACE."""
    try:
        names = sorted(n for n in os.listdir("/sys/class/net")
                       if n.startswith(("eth", "en")) and os.path.isdir(f"/sys/class/net/{n}/device"))
    except Exception:
        names = []
    for n in names:
        if read_file(f"/sys/class/net/{n}/carrier", "0") == "1":
            return n
    return names[0] if names else ETH_IFACE

def get_eth_info(iface=None):
    iface = iface or find_eth_iface()
    info = {"online": False, "ip": "--", "speed": "-- Mbps", "iface": iface}
    base = f"/sys/class/net/{iface}"
    if not os.path.isdir(base):
        return info
    state = read_file(f"{base}/operstate", "down")
    carrier = read_file(f"{base}/carrier", "0")
    info["online"] = (carrier == "1" and state in ("up", "unknown"))
    ip = get_iface_ip(iface)
    if ip:
        info["ip"] = ip
    if info["online"]:
        try:
            spd = int(read_file(f"{base}/speed", "-1"))
        except ValueError:
            spd = -1
        if spd >= 1000:
            info["speed"] = f"{spd / 1000:g} Gbps"
        elif spd > 0:
            info["speed"] = f"{spd} Mbps"
    return info

PI_MODEL = get_board_model()

# ------------------------------------------------------------------------------
# Raspberry Pi panel rendering
# ------------------------------------------------------------------------------
BOX_W = 19  # outer width of every box (LAN and USB)

def _box_edge(color=GREEN):
    return f"{color}+{'-' * (BOX_W - 2)}+{RESET}"

def _box_line(text, color=GREEN):
    return f"{color}|{RESET}{pad_center(text, BOX_W - 2)}{color}|{RESET}"

def usb_box(active_port, port_id):
    """USB box with BLUE borders. The port holding the UPS shows 'Connected' (green);
    the others show 'Disconnected' (orange)."""
    if active_port == port_id:
        color, text = GREEN, "Connected"
    else:
        color, text = ORANGE, "Disconnected"
    return [
        _box_edge(BLUE),
        _box_line(f"{color}{text}{RESET}", BLUE),
        _box_line(f"{color}{port_id}{RESET}", BLUE),
        _box_edge(BLUE),
    ]

def lan_box(eth, usb_path="(1-1.1.1)"):
    """Borders BLUE with link / RED without. Status: [ONLINE] green, [OFFLINE] red. IP bright white."""
    online = eth["online"]
    c = BLUE if online else RED
    status = f"{GREEN}[ONLINE]{RESET}" if online else f"{RED}[OFFLINE]{RESET}"
    ip = f"{BWHITE}{eth['ip']}{RESET}" if online else f"{RED}--{RESET}"
    speed = f"{WHITE}{eth['speed']}{RESET}" if online else f"{RED}--{RESET}"
    return [
        _box_edge(c),
        _box_line(f"{c}LAN Ethernet{RESET}", c),
        _box_line(f"{c}{usb_path}{RESET}", c),
        _box_line(status, c),
        _box_line(ip, c),
        _box_line(speed, c),
        _box_line(f"{CYAN}{eth['iface']}{RESET}", c),
        _box_edge(c),
    ]

# ------------------------------------------------------------------------------
# USB layout profiles per board model
# ------------------------------------------------------------------------------
# cols     : up to 2 columns, each with up to 2 ports (kernel USB path, top -> bottom).
# lan      : text shown under "LAN Ethernet" (None = board has no wired LAN box).
# lan_side : "left" (default) or "right" - where the LAN box is drawn, as on the real board.
# verified : True only when the physical order was confirmed on real hardware.
# Edit the paths below to match your board; the generic view shows the real path.
USB_PROFILES = {
    "pi3bplus": {"verified": True,  "lan": "(1-1.1.1)",  "cols": [["1-1.1.2", "1-1.1.3"], ["1-1.3", "1-1.2"]]},
    "pi3b":     {"verified": True,  "lan": "(1-1.1)",    "cols": [["1-1.2", "1-1.3"], ["1-1.4", "1-1.5"]]},
    "pi4":      {"verified": True,  "lan": "(on-board)", "lan_side": "right", "cols": [["1-1.3", "1-1.4"], ["1-1.1", "1-1.2"]]},
    "zero":     {"verified": False, "lan": None,         "cols": [["1-1"]]},
    "generic":  {"verified": False, "lan": "(on-board)", "cols": []},
}

# First match wins (order matters: "B PLUS" before plain "B").
USB_PROFILE_RULES = [
    (r"RASPBERRY PI 3 MODEL B PLUS", "pi3bplus"),
    (r"RASPBERRY PI [23] MODEL B",   "pi3b"),
    (r"RASPBERRY PI (4 MODEL B|400)", "pi4"),
    (r"RASPBERRY PI ZERO",           "zero"),
]

def select_usb_profile(model):
    for pattern, key in USB_PROFILE_RULES:
        if re.search(pattern, model):
            return key, USB_PROFILES[key]
    return "generic", USB_PROFILES["generic"]

PI_PROFILE_KEY, PI_PROFILE = select_usb_profile(PI_MODEL)

def _blank_box():
    return [" " * BOX_W] * 8

def _center_rows(lines):
    top = (8 - len(lines)) // 2
    return [" " * BOX_W] * top + lines + [" " * BOX_W] * (8 - len(lines) - top)

def build_usb_layout(active_port):
    """Returns (lan_text, [col_a_lines, col_b_lines], hint) for the current board."""
    key, profile = PI_PROFILE_KEY, PI_PROFILE
    known = [pid for col in profile["cols"] for pid in col]
    hint = ""

    if not profile["cols"]:
        hint = "Generic USB view (no layout profile for this board)"
        cols = [[active_port or "--"]]
    elif active_port and active_port not in known:
        hint = f"UPS port {active_port} is not in this board's profile - showing detected path"
        cols = [[active_port]]
    else:
        cols = profile["cols"]
        if not profile["verified"]:
            hint = "USB port order not verified for this board - check the port IDs"

    boxes = []
    for col in cols[:2]:
        lines = []
        for pid in col[:2]:
            lines += usb_box(active_port, pid)
        boxes.append(_center_rows(lines))
    while len(boxes) < 2:
        boxes.append(_blank_box())
    return profile["lan"], boxes, hint, profile.get("lan_side", "left")

def pi_status_lines(temp, ram, current_ma):
    """Right-hand block: CPU temperature, RAM usage and estimated power (8 rows)."""
    if temp is None:
        t_txt, t_col = "--.-°C", CYAN
    else:
        t_txt = f"{temp:.1f}°C"
        t_col = RED if temp >= 80 else YELLOW if temp >= 70 else CYAN

    if ram:
        used, total, pct = ram
        filled = max(0, min(6, round(pct / 100.0 * 6)))
        ram_bar = "[" + "|" * filled + "." * (6 - filled) + "]"
        ram_txt = f"RAM {pct:.0f}%"
        mem_txt = f"{used:.0f}/{total:.0f}MB"
    else:
        ram_bar, ram_txt, mem_txt = "[......]", "RAM --%", "--/--MB"

    pwr_txt = f"{current_ma / 1000.0:.2f}A ({current_ma:.0f}mA)"

    return [
        f"{CYAN}.-[CPU]-.{RESET}  {t_col}{t_txt}{RESET}",
        f"{CYAN}|  [o]  |{RESET}  SoC Temp",
        f"{CYAN}'-------'{RESET}",
        f"{GREEN}{ram_bar}{RESET}  {ram_txt}",
        f"{GREEN}========={RESET}  {mem_txt}",
        "",
        f"{YELLOW}⚡ Pwr: {pwr_txt}{RESET}",
        "",
    ]

def render_pi_panel(active_port):
    W_TOTAL = 93

    def row_box(content):
        return f"{GREEN}|{RESET}{pad_right(content, W_TOTAL)}{GREEN}|{RESET}"

    eth = get_eth_info()
    temp = get_cpu_temp()
    ram = get_ram_info()
    current_ma = estimate_pi_current_ma(get_cpu_load())

    lan_text, (col_a, col_b), hint, lan_side = build_usb_layout(active_port)
    lan   = lan_box(eth, lan_text) if lan_text else _blank_box()
    c0, c1, c2 = (col_a, col_b, lan) if lan_side == "right" else (lan, col_a, col_b)
    right = pi_status_lines(temp, ram, current_ma)

    print(f"{GREEN}|{RESET}{pad_center(f'{ORANGE}{PI_MODEL}{RESET}', W_TOTAL)}{GREEN}|{RESET}")
    print(row_box(pad_center(f"{GRAY}{hint}{RESET}", W_TOTAL) if hint else ""))
    for i in range(8):
        print(row_box(f"  {c0[i]}  {c1[i]}  {c2[i]}    {right[i]}"))
    print(row_box(""))
    print(f"{GREEN}+{'=' * W_TOTAL}+{RESET}")


def find_available_port():
    for p in PORTS_TO_TRY:
        if os.path.exists(p):
            return p
    acms = glob.glob('/dev/ttyACM*')
    return acms[0] if acms else None

def open_serial(port):
    s = serial.Serial()
    s.port = port
    s.baudrate = BAUD
    s.bytesize = serial.EIGHTBITS
    s.parity = serial.PARITY_NONE
    s.stopbits = serial.STOPBITS_ONE
    s.timeout = 0.8
    s.write_timeout = 0.8
    s.xonxoff = False
    s.rtscts = False
    s.dsrdtr = False
    s.dtr = True
    s.rts = True
    s.open()
    return s

def extract_valid_packets(buf):
    """Extracts complete NHS 3.0 frames (0xFF [len] ... [chk] 0xFE) from buffer."""
    packets = []
    i = 0
    while i < len(buf):
        if buf[i] == 0xFF and i + 1 < len(buf):
            pkt_len = buf[i + 1]
            if 18 <= pkt_len <= 60 and i + pkt_len <= len(buf):
                candidate = buf[i : i + pkt_len]
                if candidate[-1] == 0xFE:
                    chk = sum(candidate[1 : pkt_len - 2]) & 0xFF
                    if candidate[pkt_len - 2] == chk:
                        packets.append(candidate)
                        i += pkt_len
                        continue
        i += 1
    return packets

def init_ups_hwinfo(s):
    """Official NUT startup sequence: Stop streams -> Flush -> Request Long Info (0x83)."""
    hwinfo = {
        'ok': False,
        'model_code': 0,
        'hw': '-',
        'sw': '-',
        'num_batteries': 0,
        'serial': 'Waiting...'
    }

    try:
        s.write(CMD_STOP_SHORT)
        time.sleep(0.3)
        s.write(CMD_STOP_LONG)
        time.sleep(0.3)
        s.reset_input_buffer()
    except Exception:
        return hwinfo

    for cmd in (CMD_INFO_LONG, CMD_INFO_SHORT):
        try:
            s.write(cmd)
            raw = bytearray()
            t0 = time.time()
            while time.time() - t0 < 1.2:
                if s.in_waiting > 0:
                    raw.extend(s.read(s.in_waiting))
                    pkts = extract_valid_packets(raw)
                    for p in pkts:
                        if p[2] == 0x53 and len(p) in (18, 50):
                            hwinfo['ok'] = True
                            hwinfo['model_code'] = p[3]
                            hwinfo['hw'] = str(p[4])
                            hwinfo['sw'] = str(p[5])
                            hwinfo['num_batteries'] = p[7]
                            if len(p) == 50:
                                raw_sn = p[16:32].decode('ascii', errors='ignore').strip('\x00').strip()
                                if raw_sn and raw_sn != "----------------":
                                    hwinfo['serial'] = raw_sn
                                else:
                                    hwinfo['serial'] = "Not recorded"
                            else:
                                hwinfo['serial'] = "Short Pkt (18B)"
                            return hwinfo
                time.sleep(0.02)
        except Exception:
            pass

    return hwinfo

def read_data_packet(s, timeout_sec=1.2):
    """Requests compatibility/status packet (21 bytes) and validates checksum."""
    s.reset_input_buffer()
    s.write(CMD_INFO_COMPAT)
    raw = bytearray()
    t0 = time.time()
    while time.time() - t0 < timeout_sec:
        if s.in_waiting > 0:
            raw.extend(s.read(s.in_waiting))
            pkts = extract_valid_packets(raw)
            for p in pkts:
                if len(p) == 21 and p[2] == 0x44:  # 'D'
                    return p
        time.sleep(0.02)
    return None

ser = None
current_port = None
hwinfo_cache = {
    'ok': False,
    'model_code': 0,
    'hw': '-',
    'sw': '-',
    'num_batteries': 0,
    'serial': 'Waiting...'
}

try:
    while True:
        if ser is None or not ser.is_open:
            port = find_available_port()
            if not port:
                clear_screen()
                render_dashboard(None, "None", "N/A", hwinfo_cache)
                render_pi_panel(None)
                print("Waiting for USB connection...")
                print(FOOTER_TEXT)
                time.sleep(0.5)
                continue

            try:
                time.sleep(0.5)
                ser = open_serial(port)
                current_port = port
                hwinfo_cache = init_ups_hwinfo(ser)
            except Exception:
                time.sleep(0.5)
                continue

        try:
            if not os.path.exists(current_port):
                raise OSError("Device removed")

            phys_port = get_usb_physical_port(current_port)
            real_tty = os.path.basename(os.path.realpath(current_port))

            if not hwinfo_cache['ok']:
                hwinfo_cache = init_ups_hwinfo(ser)

            pkt = read_data_packet(ser, 1.2)
            dashboard_data = None

            if pkt and len(pkt) == 21:
                vin     = pkt[3] + (pkt[4] / 100.0)
                vdc_raw = (pkt[5] / 10.0) if pkt[6] == 0 else (pkt[5] + pkt[6] / 100.0)
                carga   = pkt[7]
                vin_min = pkt[8] + (pkt[9] / 100.0)
                vin_max = pkt[10] + (pkt[11] / 100.0)
                vout    = pkt[12] + (pkt[13] / 100.0)
                temp    = pkt[14] + (pkt[15] / 100.0)
                flags   = pkt[17]

                # Inverted status byte bits (nhs_ser.c default)
                s_battery_mode = bool((flags >> 0) & 1)
                s_battery_low  = bool((flags >> 1) & 1)
                s_net_fail     = bool((flags >> 2) & 1)
                s_bypass_on    = bool((flags >> 6) & 1)
                s_charger_on   = bool((flags >> 7) & 1)

                dashboard_data = {
                    'vin': vin,
                    'vin_min': vin_min,
                    'vin_max': vin_max,
                    'vout': vout,
                    'vdc_raw': vdc_raw,
                    'carga': carga,
                    'temp': temp,
                    'flags': flags,
                    's_battery_mode': s_battery_mode,
                    's_battery_low': s_battery_low,
                    's_net_fail': s_net_fail,
                    's_bypass_on': s_bypass_on,
                    's_charger_on': s_charger_on,
                }

            clear_screen()
            render_dashboard(dashboard_data, phys_port, real_tty, hwinfo_cache)
            render_pi_panel(phys_port)
            print(FOOTER_TEXT)
            time.sleep(1.0)

        except Exception:
            try:
                ser.close()
            except Exception:
                pass
            ser = None
            current_port = None
            hwinfo_cache['ok'] = False
            time.sleep(0.5)

except KeyboardInterrupt:
    print("\n[*] Stopping UPS stream and closing monitor...")
    if ser and ser.is_open:
        try:
            ser.write(CMD_STOP_SHORT)
            time.sleep(0.2)
            ser.write(CMD_STOP_LONG)
            time.sleep(0.2)
        except Exception:
            pass
        ser.close()
