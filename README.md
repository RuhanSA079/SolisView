# SolisView

A Python/Kivy touchscreen application for reading live Modbus RTU data from a **Solis S6 Pro (EH1P8K-L-PRO) 8 kW** hybrid inverter and displaying it on an 800×480 display — intended to run on a Raspberry Pi mounted near the inverter or remotely.

--- 
## Disclaimer

I am not responsible for any damages caused directly or indirectly by using this software. Use it at your own risk. Connecting to inverter communication ports carries risk — always use an isolated RS-485 interface, and the appropiate Modbus registers.

---

## Features

- Live Modbus RTU polling (battery voltage, SoC, charge/discharge power, solar generation, house load)
- Battery time-to-full and time-to-empty estimates (based on configurable capacity and a 20% SoC floor)
- Automatic screen dimming after 60 seconds of inactivity (touch to wake)
- Alarm tracking with mute button (Not implemented fully)
- App self-restart if serial port fails on first boot (known Pi quirk -- YMMV)
- Advanced tab: restart app, reboot system, clear alarms (not implemented)

---

## Hardware

| Item | Details |
|---|---|
| Single-board computer | Raspberry Pi (tested on `aarch64` / `armv7l`) |
| Display | 800 × 480 touchscreen (HDMI or DSI) |
| Serial interface | Isolated RS-485 adapter — **use an isolated adapter** to protect against voltage differentials on the inverter bus |
| Serial port | `/dev/ttySC0` at 9600 baud, 8N1 |
| Backlight control | `/sys/class/backlight/10-0045/brightness` |
| Touch input | `/dev/input/event2` |
| Inverter | Solis S6 Pro EH1P8K-L-PRO (Modbus slave address `1`) |

> **Why isolated RS-485?**  
> The inverter's RS-485 ground and your Pi's ground may sit at different potentials. An isolated adapter prevents voltage spikes and ground-loop damage to both the Pi and the inverter.

---

## Software Requirements

**Python 3.9+**

Install dependencies:

```bash
pip install kivy pymodbus python-periphery evdev
```

> `pyserial` is pulled in as a `pymodbus` dependency — no separate install needed.

---

## Required Image Assets

The PNG icons have been removed from this repository due to copyright. You will need to supply your own icons at the following paths (relative to `solisview_base.py`):

| Filename | Used for |
|---|---|
| `solar.png` | Solar input box icon |
| `battery.png` | Battery box icon |
| `inverter-green.png` | Inverter comms OK |
| `inverter-blue.png` | Inverter comms in progress |
| `inverter-yellow.png` | Inverter in alarm |
| `inverter-red.png` | Inverter comms failed |
| `house.png` | House load box icon |
| `computer.png` | System info box icon |
| `alarm-normal.png` | Mute button (normal state) |
| `alarm-mute.png` | Mute button (muted state) |

Any 50×50 PNG will work. Free icons are available from [Material Design Icons](https://materialdesignicons.com/) or [Feather Icons](https://feathericons.com/).

---

## Modbus Register Map

The register map used in this project was obtained directly from Ginlong Solis under NDA and **cannot be shared**. If your inverter model differs, contact Ginlong Solis support and request the read-only Modbus register map PDF for your specific model. Many models share the same map, and some are available publicly online.

**Registers used in this code:**

| Register | Description |
|---|---|
| 33133 | Battery voltage, current, charge/discharge direction |
| 33139 | Battery SoC (from BMS via CAN-Bus) |
| 33079 | House active power |
| 33179 | House energy used today |
| 33057 | Solar power |
| 33163–33167 | Battery kWh charged / discharged today |
| 33035 | Solar energy generated today |

---

## Configuration

Edit the constants near the top of `solisview_base.py`:

```python
modbusPort            = '/dev/ttySC0'   # Serial port for RS-485 adapter
modbusBaudrate        = 9600
evdevEventPath        = "/dev/input/event2"  # Touch input device
displayInactivityTimeout = 15           # (unused, see backlightTask dim threshold)
```

Inside `mainApp`:

```python
BATTERY_CAPACITY = 30.72  # kWh — set to your battery pack's usable capacity
```

Inside `modbusCommsTask`:

```python
self.modbusSlaveAddr = 1  # Modbus slave address of your inverter
```

---

## Running

```bash
python3 solisview_base.py
```

To run automatically on boot, create a systemd service or add to `~/.bashrc`. The app will restart itself if the serial port is unavailable at startup (a known Pi issue on first boot).

---

## Notes

- Icons (PNG files) are not included — see [Required Image Assets](#required-image-assets) above.
- The Modbus register map is under NDA and is not included.
- This project is provided as-is with no guarantee of ongoing maintenance. Pull requests are welcome.
- If your inverter model differs, the register offsets may be different — check your own Modbus map.

---
