# AirTags (FindMy integration)

AirTags are tracked by the custom integration [`malmeloo/hass-FindMy`](https://github.com/malmeloo/hass-FindMy),
pinned to commit `b2e678516bfa76e1663605cadba1a802ae0a2cdc` and copied by hand to `ha/custom_components/findmy/`
(source review and pin: [custom-integrations.md](custom-integrations.md)). Installed on 2026-12-24 with **no config
entries yet**: each AirTag needs its private keys, exported once from Apple.

## What works today (2026-12)

| Feature | State | Why |
|---|---|---|
| Local presence over Bluetooth | Works once a tag's keys are imported | Matching runs inside Home Assistant on the host's Bluetooth adapter; no Apple account and no internet needed |
| Remote location (Find My network) | Broken upstream | Since 2026-10 Apple only gives the Find My token to Mac/iOS anisette identities; `FindMy==0.10.2` uses Android ones and its report fetches answer 401 (FindMy.py#278). The fix is unreleased (FindMy.py PR #279 + Anisette.py PR #6) |
| Exporting keys on a Mac | Hard on macOS 26/27 | `python -m findmy decrypt` cannot read the BeaconStore key there (FindMy.py#177); `stek29/export-findmy` reads it from iCloud Keychain instead |

**Do not add an Apple Account entry** until the upstream fix is released: a failing account makes the tracker,
battery and position entities unavailable and logs in again every 15 minutes. Device entries alone make no network
calls.

## Adding an AirTag

1. Get the tag's FindMy.py JSON (`"type": "accessory"`, with `alignment_date`/`alignment_index`). The JSON written by
   `stek29/export-findmy` is accepted as is. Plist files from other exporters with flat `privateKey` data are not
   (the import fails with "Unknown error").
2. **Settings → Devices & services → Add integration → FindMy → FindMy Device → Rolling (derived)**, give the tag a
   name and upload the JSON. One tag at a time.
3. Bring the tag near the Home Assistant host and check `binary_sensor.<name>_bluetooth_presence` turns `on`
   (attributes `rssi`, `source`, `last_seen`). Away timeout: the entry's options (1-240 minutes).
4. Delete every copy of the JSON once imported: it holds the tag's private keys.

Keep the `device_tracker.findmy_<name>` entity enabled: local matching runs inside it, even though its state stays
`unknown` without remote reports.

Import the JSON **with key alignment**. Without it, local matching derives every key since the pairing date: about
70 s of CPU per year of tag age every 15 minutes until the tag is seen once (upstream #67/#81). That is heavy on the
host's Celeron.

## Coverage

Only the host's own Bluetooth adapter listens (no ESPHome Bluetooth proxies), so detection covers the area around
the server. An ESP32 Bluetooth proxy in another room would extend it.

## Secrets

Tag keys (and any Apple password, if an account is ever added) are stored in plain JSON in
`.storage/core.config_entries` and in every Home Assistant backup. Keep the integration's log level at warning:
its debug logs print keys and positions (upstream #86).

## Remove

Delete the FindMy entries in Settings → Devices & services, remove `ha/custom_components/findmy/`, restart.
