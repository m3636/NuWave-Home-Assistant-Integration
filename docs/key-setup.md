# Getting the local key

The purifier is controlled locally (Tuya protocol on your LAN), which needs three values: the device ID, the local key
and the protocol version. The setup flow offers two ways to provide them.

## Manual entry

Choose "Manual entry" and type the IP address, device ID, local key and protocol version (3.5 for the OxyPure 47010).
Use this whenever you already have the key (for example from `tinytuya` output).

## Guided setup (Tuya IoT account)

Guided setup asks the Tuya cloud for the key using a free developer project that you own, the same method as the
`tinytuya wizard`. Your Access ID and Secret are used once during setup and are **not** stored in Home Assistant; only
the device ID, local key, IP and protocol version end up in the config entry. Internet access is needed during setup
only.

### 1. Move the purifier to Smart Life

Purifiers ship paired with the white-label **NuWave Connect** app, whose accounts generally cannot be linked to a
developer project. So move the purifier to **Smart Life** (or **Tuya Smart**):

1. Remove the purifier in NuWave Connect.
2. Reset its Wi-Fi (see the purifier's manual) so it enters pairing mode.
3. Add it in Smart Life on a 2.4 GHz network if the app asks for one.

You lose control from NuWave Connect unless you pair it back there, and every re-pair issues a **new** local key (Home
Assistant will then ask you to re-authenticate, and can fetch the new key itself).

**UNVERIFIED:** we have not confirmed that the NuWave firmware accepts pairing through Smart Life, or that its data
points stay the same afterwards. If pairing fails, pair it back in NuWave Connect and use manual entry.

### 2. Create the developer project

1. Create an account at <https://iot.tuya.com> and create a Cloud project (Development method: "Smart Home"). Pick the
   data center matching your region; it must match the data center of the app account.
2. Under the project's API Authorization, subscribe to **IoT Core** and **Authorization Token Management** (free
   trial tiers are enough; the trial may need periodic renewal).
3. Under Devices > Link App Account, add an app account and scan the QR code with Smart Life or Tuya Smart.

### 3. Run guided setup

Enter the project's Access ID/Client ID and Access Secret, pick the purifier, then confirm its LAN IP (the cloud only
knows your public IP; the LAN scan prefills it when it finds the device).

## Troubleshooting

| Message | Meaning |
| --- | --- |
| Access ID or Secret was rejected | Wrong credentials, or wrong data center for the project. |
| Project is not authorised | Subscribe the project to IoT Core and Authorization Token Management. |
| No devices found | The app account is not linked, is on another data center, is linked to two other projects already (limit is two), or the purifier is still paired only in NuWave Connect (see above). |

UNVERIFIED: request signing is tested against the example in Tuya's signature documentation, but the flow has not been
run against the real Tuya cloud or a real OEM-app account.
