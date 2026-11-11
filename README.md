# NuWave Air Purifier for Home Assistant

Local-polling custom integration for the **NuWave OxyPure 47010** (a Tuya-based Wi-Fi purifier, protocol v3.5 on TCP 6668). HACS-compatible.

## Entities
- **Fan**: power, 6 speeds, *Auto* preset (Manual is implied by setting a speed)
- **Sensors**: air quality, odor (best-guess DP, flat so far), timer remaining
- **Switches**: Ultimate Clean, Sleep, Eco
- **Binary sensors**: clean-filter needed (replace-filter indicator is disabled, unverified)
- Disabled raw sensors for the timer and Turbo settings. Timer/Turbo selects and filter-reset buttons are pending: their wire encodings and write path were not captured.
- Quiet Alarm is app-only (no effect on the device), so it is not exposed.

## Status: alpha
The DP map ([`dp_map.py`](custom_components/nuwave/dp_map.py), the only place ids live) was confirmed by toggle-and-diff on one device; DP21 (odor) and DP110 are unverified.

## Setup
Add via *Settings → Devices & services → Add integration → NuWave Air Purifier*.
The flow scans the LAN to prefill IP, device ID and protocol version, then asks for the **local key**.

Getting the local key without a phone app (guided Tuya IoT account / QR link inside the config flow) is the next planned feature; see [docs/design.md](docs/design.md).
Never post your device ID or local key publicly.

## Development
`pip install pytest-homeassistant-custom-component tinytuya && pytest`
