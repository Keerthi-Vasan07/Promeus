# Device ↔ backend protocol

The MCU sends **one JSON object per line** (UART/USB-CDC) or POSTs the same object to `POST /api/sensors/telemetry` (WiFi).

| field | type | notes |
|---|---|---|
| `samples` | float[128] | accelerometer window in g, 1 kHz |
| `rpm`, `rpm_trend` | float | tachometer value and rpm/s |
| `current_a`, `temperature_c`, `load_pct` | float | scalar telemetry |
| `device_label` | `"normal"` \| `"anomaly"` | optional: result computed on the device (authoritative; host reference is stored for cross-checking) |
| `device_score` | float 0..1 | optional anomaly probability |
| `source` | string | e.g. `mcu`, `esp32-01` |
| `is_simulated` | bool | **must be `true` for replayed or generated frames**; real devices send `false` |
| `cycles` | int | optional CPU cycles of one inference; convert with the core clock to measure latency (ignored by the backend) |

`serial_bridge.py` forwards lines from a serial port, file or stdin to the backend. `make_demo_frames.py` produces *simulated* frames for testing the bridge without hardware.
