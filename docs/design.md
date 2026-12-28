# Design notes

- **Transport**: one worker thread owns a persistent `tinytuya` connection; pushed updates plus a 120 s fallback poll ([push-updates.md](push-updates.md)).
- **DP map**: one module (`dp_map.py`); each spec carries `verified`. Sensor entities expose `dp` / `dp_verified` attributes to ease mapping.
- **Config flow**: guided (user's own Tuya IoT project, [key-setup.md](key-setup.md)) or manual; DHCP discovery confirmed by UDP product key; reauth. No vendor app secrets are embedded.
- **Privacy**: no device IDs, keys or IPs belong in this repo.
