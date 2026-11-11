# NuWave Air Purifier for Home Assistant

Local-polling custom integration for the **NuWave OxyPure 47010** (a Tuya-based Wi-Fi purifier, protocol v3.5 on TCP 6668). HACS-compatible.

## Entities
- **Fan**: power, speed, presets *Auto* and *Ultimate Clean*
- **Sensors**: air quality, odor, filter remaining (clean / replace)
- **Switches**: Turbo, Sleep, Eco, Quiet alarm
- **Select**: shut-off timer
- **Buttons**: reset clean filter / replace filter

## Status: alpha
Only the fan-speed data point is confirmed on hardware. All other DPs in
[`dp_map.py`](custom_components/nuwave/dp_map.py) are **unverified drafts** and
will be corrected after a live mapping session. That file is the only place DP ids live.

## Setup
Add via *Settings → Devices & services → Add integration → NuWave Air Purifier*.
The flow scans the LAN to prefill IP, device ID and protocol version, then asks for the **local key**.

Getting the local key without a phone app (guided Tuya IoT account / QR link inside the config flow) is the next planned feature; see [docs/design.md](docs/design.md).
Never post your device ID or local key publicly.

## Development
`pip install pytest-homeassistant-custom-component tinytuya && pytest`
