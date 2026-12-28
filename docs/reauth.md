# Re-authentication and reconfigure

If the purifier is re-paired in an app (or its local key otherwise changes), the stored key stops working.
Home Assistant then shows a repair notice for the integration. You do not need to remove it.

You can also start the same steps yourself from **Settings > Devices & services > NuWave Air Purifier >
menu on the entry > Reconfigure**, for example after the purifier's IP address changed.

Both offer two ways:

- **Fetch the key from my Tuya IoT account.** Enter the data center, Access ID and Access Secret of your
  project ([key-setup.md](key-setup.md)). The key is matched by the configured device ID. The credentials are
  used once and not stored.
- **Enter the details myself.** IP address, local key and protocol version. Leave the key blank to keep the
  current one.

The new details are validated with a real status read. The integration releases its own connection first,
because the purifier may serve only one local client. On success the entry is updated and reloaded; on failure
the previous settings keep running.

If the cloud key is fetched but the purifier cannot be reached (say the IP changed too), the manual form opens
so you can fix the address. Leaving the key blank there uses the fetched key.

The device ID is not editable. If re-pairing gave the purifier a new ID, remove the integration and add it
again.

## How a rejected key is detected

`NuWaveDevice._check` treats tinytuya error code 914 (key missing or wrong length, or 3.4/3.5 session-key
negotiation failed) and 904 (reply could not be decrypted, how a wrong key looks on 3.3) as an auth failure.
Timeouts and connection errors (901, 902, 905) and everything else are plain connection failures. Auth failures
raise `ConfigEntryAuthFailed` (starts reauth; a running connection confirms it with three attempts first);
connection failures raise `UpdateFailed` or `ConfigEntryNotReady` and never start reauth.

Not verified on a real device: the code mapping comes from reading tinytuya 1.20.0 source and is exercised
against a simulated purifier. A garbled reply (904) while the key is still correct would also start reauth;
submitting the form with the key left blank then succeeds and clears it.
