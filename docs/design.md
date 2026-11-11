# Design notes

- **Transport**: `tinytuya` (blocking) wrapped in `asyncio.to_thread`, serialised by a lock, persistent socket. Polling every 15 s; writes are applied optimistically then refreshed.
- **DP map**: one module (`dp_map.py`); each spec carries `verified`. Sensor entities expose `dp` / `dp_verified` attributes to ease mapping.
- **Config flow**: LAN scan (UDP) prefills host/device ID/version → manual form (+ local key) → validated by reading status.
- **Planned**: cloud-assisted key retrieval step (Tuya IoT developer project + QR user link, as tinytuya-wizard does) so users need no external app. No vendor app secrets will be embedded.
- **Privacy**: no device IDs, keys or IPs belong in this repo.
