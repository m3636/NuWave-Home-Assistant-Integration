# Re-authentication

If the purifier is re-paired in an app (or its local key otherwise changes), the stored key stops working.
Home Assistant then shows a "Reconfigure / Repair" notice for the integration. You do not need to remove it.

1. Open the notice (Settings > Devices & services > NuWave) and choose to re-authenticate.
2. Enter the new local key and check the protocol version (prefilled with the current one). The device id and
   address are shown for reference and are not changed.
3. The key is validated with a real status read. On success the entry is updated and reloaded.

Errors: `invalid_auth` (key or protocol version rejected), `cannot_connect` (purifier unreachable; check power and
network, the address is not edited here).

## How a rejected key is detected

`NuWaveDevice._check` treats tinytuya error code 914 (key missing or wrong length, or 3.4/3.5 session-key
negotiation failed) and 904 (reply could not be decrypted, how a wrong key looks on 3.3) as an auth failure.
Timeouts and connection errors (901, 902, 905) and everything else are plain connection failures. Auth failures
raise `ConfigEntryAuthFailed` (starts reauth; a running connection confirms it with three attempts first); connection failures raise `UpdateFailed`
or `ConfigEntryNotReady` and never start reauth.

Not verified on a real device: the code mapping comes from reading tinytuya 1.20.0 source. A garbled reply (904)
while the key is still correct would also start reauth; entering the same key then succeeds and clears it.

The guided Tuya cloud key fetch is not yet offered from this step.
