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
| Automation Backtest | `automation_backtest` | `Thonno/ha-automation-backtest` | Integration | Manual copy (not in the Marketplace catalog) | `v2.1.0` |
| Automation Suggestions | `automation_suggestions` | `Danm72/home-assistant-automation-suggestions` | Integration | Manual copy (not in the Marketplace catalog) | `v1.6.0` |
| Meross LAN | `meross_lan` | `krahabb/meross_lan` | Integration | Marketplace | `v6.0.4` |
| Meshtastic | `meshtastic` | `meshtastic/home-assistant` | Integration | Marketplace | `v0.10.1` |
| Moonraker | `moonraker` | `marcolivierarsenault/moonraker-home-assistant` | Integration | Marketplace | `1.16.0` |
| Privacy Data Map | `privacy_data_map` | `molehome/ha-privacy-data-map` | Integration | Manual copy (not in the Marketplace catalog) | `v0.1.0` |
| Spook | `spook` | `frenck/spook` | Integration | Marketplace | `v6.1.0` |
| Tapo: Cameras Control | `tapo_control` | `JurajNyiri/HomeAssistant-Tapo-Control` | Integration | Marketplace | `7.4.0` |
| Tuya Beacon P1 | `tuya_beacon_p1` | this repository ([runbook](tuya-beacon-p1.md)) | Integration | Repo copy | `0.4.0` |
| Xiaomi Miot | `xiaomi_miot` | `al-one/hass-xiaomi-miot` | Integration | Marketplace | `v1.1.6` |
| Xiaomi Vacuum Map Card | `/local/community/lovelace-xiaomi-vacuum-map-card/` | `PiotrMachowski/lovelace-xiaomi-vacuum-map-card` | Dashboard plugin | Marketplace | `v2.4.1` |

Browser Mod is no longer used by any dashboard since «Principal» was removed (2026-12-22); it stays installed.

The Bluetti BT manifest reports `0.2.2`; the Marketplace release is `0.2.3`. Use the release tag.

Installed on 2026-12-22. Automation Backtest, Automation Suggestions and Privacy Data Map are not in the Marketplace catalog: they were copied from the reviewed release archives (their `tests/` folders left out) and have no update entity, so update them like Browser Mod. Their config entries were created with the defaults (Automation Suggestions: weekly analysis, 14-day lookback; Privacy Data Map: live medals off). Color Extractor is a core integration added from Settings → Devices & Services (its YAML key was removed upstream); the «Música» light show needs it.

## Source review before installing

Custom integrations run inside Home Assistant's own process with no sandbox, so each new one gets a source review of
the exact release before it is installed, and the release is pinned. The review looks for outbound network calls,
token or credential access, dynamic code (`eval`, `exec`, pickle, encoded payloads), subprocesses, file writes and
deletions, and service calls made without a user action. Barkley was considered and not used: it needs a Home Assistant
administrator token.

| Name | Release reviewed (2026-12-22) | Network | Writes or acts without a user action | Notes |
|---|---|---|---|---|
| Spook (`frenck/spook`) | `v6.1.0` | none | runs scripts the user scheduled through Spook; removes a custom integration folder only from the matching repair, never its own | Repairs that rewrite YAML would change the live files that this repository owns: fix the repository and deploy instead of accepting those repairs |
| Automation Backtest (`Thonno/ha-automation-backtest`) | `v2.1.0` | none | none (replays recorder history in a Jinja sandbox; no service calls) | |
| Privacy Data Map (`molehome/ha-privacy-data-map`) | `v0.1.0` | only the opt-in "live medals" download (off by default): a signed, size-capped GET that sends no data | fires its own `privacy_data_map` change event | Keep live medals off |
| Automation Suggestions (`Danm72/home-assistant-automation-suggestions`) | `v1.6.0` | none | creates one persistent notification with the suggestions; keeps its state (dismissed ideas) in `.storage/automation_suggestions.persisted` | Release from 2026-01; check its log after the first run on 2026.12 |

`probatio`, imported by Privacy Data Map without a requirement, is Home Assistant's own validation library (pinned
in core's `package_constraints.txt`).

## First reports of the review tools (2026-12-24)

- Spook repairs, fixed live: the `matter` label used `mdi:google-home`, which Material Design Icons 7 no longer has
  (now `mdi:google-assistant`); seven old LLM Vision camera images in `www/llmvision/` were served without a login
  at `/local/llmvision/...` and no dashboard used them (moved to `ha/archive/llmvision-www-20261224/`, outside
  `www/`); the long-term statistics of 90 entities that no longer exist were cleared.
- Spook findings that stay open: automatic backups are kept on this machine only (`backup.local`, three copies), and
  the kitchen presence sensor (`sensor.presence_1_battery`) is at 20 % with no low-battery sensor of its own.
- Automation Backtest limits seen on 2026.12.2: a template that subtracts `last_changed` values fails
  (`presence.alarm_disarm` is reported as uncertain on every run), and a `not` inside an `or` condition is read as
  blocking (`alarm.disarm_morning` looks blocked on most mornings). The recorder history shows both work. Read
  such results against the history before changing an automation.
- Privacy Data Map lists Color Extractor and Tapo Control under "unknown connection": Color Extractor downloads
  the album art URL the media player gives it, and Tapo Control talks to the cameras on the LAN.
- Automation Suggestions: no suggestions and no stale automations in its first analysis.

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

