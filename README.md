# NuWave Air Purifier for Home Assistant

Local-push custom integration for the **NuWave OxyPure 47010** (a Tuya-based Wi-Fi purifier, protocol v3.5 on TCP 6668). HACS-compatible. Other NuWave Wi-Fi purifiers may work too: see [Supported models](#supported-models).

## Entities
- **Fan**: power, 6 speeds, *Auto* preset (Manual is implied by setting a speed)
- **Sensors**: air quality (unknown while the purifier is off), odor level (1-3), timer remaining
- **Switches**: Ultimate Clean, Sleep, Eco
- **Selects**: shut-off timer (0.5-12 h/off), Turbo (0.5-2 h/off)
- **Binary sensors**: clean-filter needed (replace-filter indicator is disabled, unverified)
- Filter-reset buttons are pending: the write path the app uses was not captured.
- Quiet Alarm is app-only (no effect on the device), so it is not exposed.

## Status: alpha
The DP map ([`dp_map.py`](custom_components/nuwave/dp_map.py), the only place ids live) was confirmed by toggle-and-diff on one device; DP110 (replace filter) is unverified.

## Supported models
Only the 47010 has been tested on a real unit. The rest is an estimate from NuWave's manuals; the reasoning and sources are in [docs/supported-models.md](docs/supported-models.md).

| Support | Models |
| --- | --- |
| **Full** (tested) | OxyPure Smart 47010 |
| **Likely** (same product, untested) | OxyPure Smart 47011, 47012, 47013 |
| **Partial** (Wi-Fi and NuWave Connect, different design) | OxyPure Smart 47001, OxyPure Zero / E1000 47251, 47261, 47262, Zero E500 47351, 47361, Zero Plus 47602, Forever 47901, Forever Plus 47607 |
| **No** | OxyPure HEPA 47501/47502, OxyPure Portable 47411, HEPA 500 Portable 47401/47402 (no Wi-Fi); NuWave ovens and other kitchen appliances (not purifiers) |

Partial means power and fan speed should work, but some entities may be wrong or empty and features such as Air Flow Angle have no entity. A model other than the 47010 may not show up under *Discovered*; add it with guided or manual setup instead.

**Own a model other than the 47010?** Please [report how it works](https://github.com/m3636/NuWave-Home-Assistant-Integration/issues/new?template=new_model.yml). The form asks for the redacted diagnostics file, which is what's needed to map its data points.

## Install
1. In HACS, open the menu > *Custom repositories*, add `https://github.com/m3636/NuWave-Home-Assistant-Integration` with type *Integration*, and download **NuWave Air Purifier**. Without HACS, copy `custom_components/nuwave` into your `config/custom_components/`.
2. Restart Home Assistant. Do the same after every update.

Needs Home Assistant 2025.2 or newer.

## Setup
Add via *Settings → Devices & services → Add integration → NuWave Air Purifier*, or accept the card under **Discovered**. You need the purifier's **local key**:

- **Guided setup** fetches it from your own free Tuya IoT developer project. It needs the purifier paired in Smart Life or Tuya Smart instead of NuWave Connect ([steps and caveats](docs/key-setup.md)).
- **Manual entry** if you already have the key.

Home Assistant asks for the new key if it changes, and *Reconfigure* on the integration changes the IP address, key or protocol version without removing it. Both can fetch the key from your Tuya IoT project ([details](docs/reauth.md)). Never post your device ID or local key publicly.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| *Could not reach the purifier* | It is powered and on the same network, TCP 6668 is not blocked, and no other local Tuya client holds the connection. |
| *Key or protocol version was rejected* | The key changes on every re-pair. Protocol is 3.5 for the OxyPure 47010. |
| Entities unavailable after the router restarted | The IP may have changed: use *Reconfigure*, or give the purifier a DHCP reservation. |
| Changes made on the unit show up late | Enable debug logging and look for `Pushed update from purifier` ([how](docs/troubleshooting.md)). |

[Debug logging and diagnostics](docs/troubleshooting.md) explains what to collect for a bug report.

## More
- [Supported models](docs/supported-models.md)
- [Troubleshooting, debug logging and diagnostics](docs/troubleshooting.md)
- [Hardware test checklist](docs/hardware-testing.md)
- [Discovery](docs/discovery.md)
- [Push updates and the one-local-client limit](docs/push-updates.md)

## Versions
Releases follow [semantic versioning](https://semver.org) (`vMAJOR.MINOR.PATCH`): patch for fixes, minor for new features, and before 1.0 a minor release may also break something. A change to the integration bumps `version` in `manifest.json`; when it reaches `main` and all checks pass, CI publishes the matching GitHub release, which is what HACS shows.

## Development
`pip install pytest-homeassistant-custom-component tinytuya && pytest`

## License

[MIT](LICENSE). Free to use, modify and redistribute.
