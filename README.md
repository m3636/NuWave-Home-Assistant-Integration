# NuWave Air Purifier for Home Assistant

Local-push custom integration for the **NuWave OxyPure 47010** (a Tuya-based Wi-Fi purifier, protocol v3.5 on TCP 6668). HACS-compatible.

## Entities
- **Fan**: power, 6 speeds, *Auto* preset (Manual is implied by setting a speed)
- **Sensors**: air quality, odor level (1-3), timer remaining
- **Switches**: Ultimate Clean, Sleep, Eco
- **Selects**: shut-off timer (0.5-12 h/off), Turbo (0.5-2 h/off)
- **Binary sensors**: clean-filter needed (replace-filter indicator is disabled, unverified)
- Filter-reset buttons are pending: the write path the app uses was not captured.
- Quiet Alarm is app-only (no effect on the device), so it is not exposed.

## Status: alpha
The DP map ([`dp_map.py`](custom_components/nuwave/dp_map.py), the only place ids live) was confirmed by toggle-and-diff on one device; DP110 (replace filter) is unverified.

## Setup
Add via *Settings → Devices & services → Add integration → NuWave Air Purifier*, or accept the card under **Discovered**. You need the purifier's **local key**:

- **Guided setup** fetches it from your own free Tuya IoT developer project. It needs the purifier paired in Smart Life or Tuya Smart instead of NuWave Connect ([steps and caveats](docs/key-setup.md)).
- **Manual entry** if you already have the key.

Home Assistant asks for the new key if it changes ([re-authentication](docs/reauth.md)). Never post your device ID or local key publicly.

## More
- [Discovery](docs/discovery.md)
- [Push updates and the one-local-client limit](docs/push-updates.md)

## Development
`pip install pytest-homeassistant-custom-component tinytuya && pytest`

## License

[MIT](LICENSE). Free to use, modify and redistribute.
