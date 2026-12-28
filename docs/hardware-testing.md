# Hardware test checklist

The automated tests run against fakes. These need the real purifier. Turn on
[debug logging](troubleshooting.md#debug-logging) first.

## 1. Push updates

1. Leave Home Assistant's controls alone.
2. Press **Sleep** on the unit.
3. Pass: the switch changes within about 2 s and the log shows `Pushed update from purifier` with `'106'`.
   Fail: it changes up to 30 s later, after `Status reply (requested by Home Assistant)`.
4. Repeat with fan speed and power. A press that coincides with a poll can be logged either way, so try twice.

## 2. Connection stability

Leave it running for an hour, then download diagnostics. Pass: `connects` is 1 and `connection_errors` is 0.

## 3. Outage and recovery

Unplug the purifier. Entities should become unavailable after roughly 1.5 to 2 minutes. Plug it back in; they
should return within about a minute without a reload.

## 4. Controls

From Home Assistant, try each fan speed, the Auto preset, Ultimate Clean, Sleep, Eco, the timer and Turbo, and
check the unit does the same.

## 5. Second client

With Home Assistant connected, open the app on the same network and note whether either side loses control.

## 6. Discovery

Restart the purifier and look under *Settings > Devices & services* (a card appears only if the integration is
not already configured). See [discovery.md](discovery.md).

## 7. Smart Life and guided setup

Do this last, because re-pairing changes the local key. Follow [key-setup.md](key-setup.md), then use the repair
notice or *Reconfigure* and choose to fetch the key from your Tuya IoT account.
