# DHCP discovery

When a Tuya module with OUI `3C:0B:59` joins your network, Home Assistant offers the
NuWave purifier under **Discovered**. Because that OUI is shared by many unrelated Tuya
devices, the integration never trusts the DHCP match alone. It sends a Tuya UDP
discovery request (protocol v3.5, UDP port 7000, fixed public UDP key) to the host and
only continues when the reply's `productKey` is `9oeeyjxwjgp882il`. Anything else is
silently ignored.

- New device: a confirmation card shows host, device ID and protocol version; continuing
  opens the normal form with those prefilled, leaving only the local key to enter.
- Already configured device: the stored IP is updated and the entry reloaded
  automatically when the purifier gets a new DHCP lease.

## Status: UNVERIFIED on hardware

The packet format follows tinytuya 1.20.0 and is only tested against a fake device. To
verify: add the integration, power-cycle the purifier (or renew its DHCP lease) and
check **Settings > Devices & services** for a NuWave card. Enable debug logging for
`custom_components.nuwave.discovery` to see failures. If nothing appears, check that
Home Assistant's host can send/receive UDP 7000 to the purifier (same VLAN, no
firewall); the manual and LAN-scan flows keep working regardless.
