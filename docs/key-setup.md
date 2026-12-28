# Getting the local key

The purifier is controlled locally (Tuya protocol on your LAN), which needs three values: the device ID, the local key
and the protocol version. The setup flow offers two ways to provide them.

## Manual entry

Choose "Manual entry" and type the IP address, device ID, local key and protocol version (3.5 for the OxyPure 47010).
Use this whenever you already have the key (for example from `tinytuya` output).

## Guided setup (Tuya IoT account)

Guided setup asks the Tuya cloud for the key using a free developer project that you own, the same method as the
`tinytuya wizard`. Your Access ID and Secret are used once during setup and are **not** stored in Home Assistant; only
the device ID, local key, IP and protocol version end up in the config entry. Home Assistant needs internet access
during setup only.

1. Create an account at <https://iot.tuya.com> and create a Cloud project (Development method: "Smart Home"). Pick the
   data center matching your region; it must match the data center of the app account.
2. Under the project's API Authorization, subscribe to **IoT Core** and **Authorization Token Management** (free
   trial tiers are enough; the trial may need periodic renewal).
3. Under Devices > Link App Account, add an app account: scan the QR code with the **Tuya Smart** or **Smart Life** app.
4. Copy the project's Access ID/Client ID and Access Secret into the guided setup form, pick the purifier, then enter
   its LAN IP (the cloud only knows your public IP; the LAN scan prefills it when it finds the device).

## Important limitation: white-label apps (NuWave Connect)

The NuWave purifier is paired in the white-label **NuWave Connect** app (package `com.nuwave.samrt`), not in Tuya Smart
or Smart Life. Findings from Tuya's documentation and community reports (not tested against the owner's account):

- Tuya's "Link Tuya App Account" step is documented for **Tuya Smart / Smart Life** accounts. "Link My App" is for
  apps you yourself publish through Tuya. There is no documented way for a third party to link someone else's
  white-label app to a developer project.
- Community write-ups of white-label devices (for example the `tuya-localkey-frida` project) report that such devices
  never appear in a Tuya Smart account, so the cloud project and `tinytuya wizard` cannot see them.
- So guided setup **may return no devices** for a NuWave Connect account. If so, the flow says so and offers a retry or
  manual entry. It does not harm anything.

Workarounds, with tradeoffs:

- **Re-pair the purifier in Smart Life** (reset the device, add it in Smart Life, link that account to your project).
  Whether the NuWave firmware accepts pairing through Smart Life is unverified; you also lose control from the NuWave
  Connect app unless you re-pair back, and re-pairing issues a **new** local key.
- **Device sharing** from the NuWave app into Smart Life generally only works between apps on the same Tuya
  platform/account family; do not expect it to work across a white-label boundary.
- **Extract the key from the NuWave Connect app** (rooted phone/emulator, or traffic capture). This works but is
  technical, and is the reason manual entry remains available.

## Troubleshooting

| Message | Meaning |
| --- | --- |
| Access ID or Secret was rejected | Wrong credentials, or wrong data center for the project. |
| Project is not authorised | Subscribe the project to IoT Core and Authorization Token Management. |
| No devices found | The app account is not linked, is on another data center, is linked to two other projects already (limit is two), or is a white-label account (see above). |

UNVERIFIED: request signing is tested against the example in Tuya's signature documentation, but the flow has not been
run against the real Tuya cloud or a real OEM-app account.
