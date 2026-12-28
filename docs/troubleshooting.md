# Troubleshooting

## Debug logging

**Settings > Devices & services > NuWave Air Purifier > Enable debug logging.** Reproduce the problem, then
choose *Disable debug logging* to download the log. Or set it permanently in `configuration.yaml`:

```yaml
logger:
  logs:
    custom_components.nuwave: debug
```

Messages that tell you where a value came from:

| Log message | Meaning |
| --- | --- |
| `Pushed update from purifier: {...}` | The purifier sent this on its own (or as the report after a write). |
| `Status reply (requested by Home Assistant): {...}` | Answer to the fallback poll or the read-back 2 s after a write. |
| `NuWave connected; status reply: {...}` | Full status read after (re)connecting. |
| `Wrote: {...}` | Home Assistant sent a command. |
| `Reply to write: {...}` | What the purifier reported straight after that command. |
| `NuWave connection error (...); retrying in N s` | The link dropped; backoff doubles up to 60 s. |

Keys are data point ids, listed in [`dp_map.py`](../custom_components/nuwave/dp_map.py).

These messages do not include the local key or device ID. Discovery messages include the purifier's LAN IP. **Do not enable debug logging for
`tinytuya` and share the result:** the library's debug output can contain your local key.

## Diagnostics

**Settings > Devices & services > NuWave Air Purifier > menu on the entry > Download diagnostics.** The file
has the integration and tinytuya versions, the current data points, and connection counters: `connects`,
`connection_errors`, `pushed_updates`, `status_replies`, `writes`, `seconds_since_last_push` and `last_error`.
Counters restart when the integration reloads. IP address, device ID and local key are redacted; still read the
file before posting it publicly. If setup failed, it holds only the versions and the setup error.
