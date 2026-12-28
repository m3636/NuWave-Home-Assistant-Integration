# Push updates

The integration keeps one persistent local TCP connection (Tuya protocol 3.5, session key negotiated by
tinytuya) to the purifier, so changes are reflected within a second or two instead of waiting for a poll.
This matters for Eco mode (the purifier toggles its own power) and for changes made with the buttons on the unit.

## How it works

- A single background thread owns the tinytuya `Device` (it is not thread-safe). It listens for pushed
  data-point updates, sends a heartbeat every 10 s, and serves writes and status requests from a queue, so
  commands are never interleaved with the receive loop.
- Pushed DPs are delivered to Home Assistant on the event loop and merged into the coordinator data.
- On any socket error it reconnects with exponential backoff (1 s doubling to a 60 s cap). Entities keep their
  last state and become `unavailable` only after the connection has been down for 60 s.
- A rejected local key / protocol version is confirmed with three connection attempts (a busy device can return
  the same error), then retries stop and Home Assistant starts reauthentication. Changing the key creates a fresh connection.
- A fallback poll (30 s after the last update) remains, because pushing is not confirmed on hardware. It is also
  how a purifier that silently lost power is noticed.
- Unloading the entry stops the thread and closes the socket (the join is time limited).

## Limitation: one local client

Tuya devices typically accept only one local connection at a time. While Home Assistant holds it, the phone
app (on the LAN) or another Tuya integration (for example Local Tuya or the core Tuya integration in local
mode) may fail to connect, and if one of them grabs the connection the integration will see errors and
reconnect, possibly fighting for it. Use only one local client per purifier. Cloud control from the phone app is
unaffected.

## Status

UNVERIFIED on real hardware. The behaviour is implemented from the tinytuya 1.20.0 source and tested against
a scripted fake device and a simulated 3.5 purifier (`tests/fake_purifier.py`, real tinytuya on the client
side). The simulator is built from tinytuya's own framing code, so it says nothing about the firmware. Whether the purifier actually pushes DP changes on a persistent 3.5 connection, the
right heartbeat cadence, and how it reacts to a second client still need to be confirmed on the device.
