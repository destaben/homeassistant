# Custom Integrations and Frontend Plugins

Home Assistant's `custom_components/` and `www/` folders are ignored by Git, except our own
`custom_components/tuya_beacon_p1/`, which lives in this repository. This file is the tracked record of what
runs there, where it comes from, and which version is pinned, so a rebuild installs the same set.

Since Home Assistant 2026.11, HACS is built in as the **Marketplace** (Settings → Marketplace). Items marked
*Marketplace* get update entities under Settings → Updates.

## Pinned Versions

Recorded for Home Assistant `2026.12.2` (the image tag in [docker-compose.yaml](../docker-compose.yaml)).

| Name | Domain / resource | Source repository | Type | Installed through | Version |
|---|---|---|---|---|---|
| Bluetti BT | `bluetti_bt` | `Patrick762/hassio-bluetti-bt` | Integration | Marketplace | `0.2.3` |
| Browser Mod | `browser_mod` | `thomasloven/hass-browser_mod` | Integration | Manual copy | `3.2.3` |
| Dreame Vacuum | `dreame_vacuum` | `Tasshack/dreame-vacuum` | Integration | Marketplace | `v2.0.5` |
| e-data | `edata` | `uvejota/homeassistant-edata` | Integration | Marketplace | `2026.10.5` |
| Meross LAN | `meross_lan` | `krahabb/meross_lan` | Integration | Marketplace | `v6.0.4` |
| Meshtastic | `meshtastic` | `meshtastic/home-assistant` | Integration | Marketplace | `v0.9.0` |
| Moonraker | `moonraker` | `marcolivierarsenault/moonraker-home-assistant` | Integration | Marketplace | `1.15.1` |
| Tapo: Cameras Control | `tapo_control` | `JurajNyiri/HomeAssistant-Tapo-Control` | Integration | Marketplace | `7.4.0` |
| Tuya Beacon P1 | `tuya_beacon_p1` | this repository ([runbook](tuya-beacon-p1.md)) | Integration | Repo copy | `0.3.1` |
| Xiaomi Miot | `xiaomi_miot` | `al-one/hass-xiaomi-miot` | Integration | Marketplace | `v1.1.6` |
| Xiaomi Vacuum Map Card | `/local/community/lovelace-xiaomi-vacuum-map-card/` | `PiotrMachowski/lovelace-xiaomi-vacuum-map-card` | Dashboard plugin | Marketplace | `v2.4.1` |

The Bluetti BT manifest reports `0.2.2`; the Marketplace release is `0.2.3`. Use the release tag.

## Updating

1. Read each release note between the installed and the new version for breaking changes and for the minimum Home
   Assistant version. Upgrade Home Assistant first when a release requires it.
2. Make sure a Home Assistant backup from the same day exists.
3. Install the updates from Settings → Updates (or the Marketplace). Tuya Beacon P1 ("Repo copy") is updated by deploying
   this repository's folder (see its runbook). Items installed by "Manual copy" (Browser Mod)
   have no update entity: download the new release from its source repository, copy it to
   `ha/custom_components/<domain>/`, and keep the old folder until the check in step 4 passes. Then restart Home
   Assistant once.
4. Check that each config entry is loaded, compare the log with the previous run, and look for entities that became
   unavailable or gained a `_2` suffix (a changed unique ID).
5. Update the table above and the Home Assistant version line in the same pull request as any image tag change.

## Restoring

Install the versions in the table. For Marketplace items, use **Add from link** for anything missing from the catalog
and pick the pinned release. Browser Mod setup steps are in the [README](../README.md).

## Tapo 7.4.0 notes (checked 2026-12-22)
- ONVIF events were reworked: detection sensors are created from the topics a camera advertises, and more appear the
  first time a camera reports one (`tapo_control_onvif_event` carries the raw events). Each camera has an
  **ONVIF connection** diagnostic entity with the transport and advertised topics.
- Pet detection arrives only if the camera sends it over ONVIF (`TPSmartEvent` with `IsPet`). The salon C210
  (firmware 1.5.5) advertises motion, people, line crossing, intrusion, tamper and TPSmartEvent, but sent no pet event
  in the first 16 hours (3,061 events: motion and people only) and exposes no pet-detection setting
  (`getPetDetection` unsupported), so no Pet Detection sensor exists. The despacho C200 advertises motion only.
  Charmander keeps being detected by the local cat detector (`faceid.charmander_seen`).

