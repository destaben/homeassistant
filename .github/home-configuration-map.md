# Home Configuration Map

This is a functional map of the tracked Home Assistant configuration. It helps
AI assistants reason about intended behavior before proposing changes. It is not
an inventory of live devices, entity registry data, states, events, presence,
or recorder history.

## Scope and Sources

The authoritative sources are the tracked files named in each section. An
entity reference means that the configuration expects the entity to exist; it
does not prove current availability, ownership, location, state, or history.
Never add credentials, network addresses, registry identifiers, live states,
event payloads, or recorder extracts to this document.

Use the Home Operations Diagnostician for a specific, bounded, read-only live
question. Treat its findings as transient diagnostic evidence, not repository
documentation. Update this map only when its tracked sources change.

## Configuration Entry Points

[`ha/configuration.yaml`](../ha/configuration.yaml) is the Home Assistant entry
point. It includes [`ha/automations.yaml`](../ha/automations.yaml) and
[`ha/scripts.yaml`](../ha/scripts.yaml), loads the packages in [`ha/packages/`](../ha/packages/) (the estimated
device consumption for the Energy dashboard, see [`docs/energy.md`](../docs/energy.md), and the monitoring sensors), and defines these
configuration-owned capabilities:

- Ten `input_text` helpers: five keep the recent public Meshtastic
  activity, and five (`meshtastic_last_*`) keep each channel's latest message,
  read by the `Meshtastic Last *` template sensors.
- Derivative and statistics sensors summarize configured Meshtastic counters.
- Estimated device consumption ([`ha/packages/energy_estimates.yaml`](../ha/packages/energy_estimates.yaml)): a
  power template (`sensor.potencia_*`, W) and an integration sensor (`sensor.energia_*`, kWh) per unmetered device,
  plus the filtered Bluetti input and output; the kWh sensors are the Energy dashboard's estimated devices.
- Monitoring ([`ha/packages/monitoring.yaml`](../ha/packages/monitoring.yaml), see
  [`docs/monitoring.md`](../docs/monitoring.md)): `sensor.monitor_*` and `binary_sensor.monitor_*` read from
  Prometheus with one `rest` query, the `monitoring.alert` automation, and the YAML dashboard
  [`ha/dashboards/monitoring.yaml`](../ha/dashboards/monitoring.yaml) (`/monitoring-casa`).
- One light group, `Luz pasillo` (`light.luz_pasillo`), controls the whole
  hallway: six Zigbee2MQTT-discovered bulbs and the `GU10 pasillo` Bluetooth
  bulb. It is on when any member is on.
- One `tuya_beacon_p1` light, `GU10 pasillo`, drives the hallway's Tuya Bluetooth
  beacon bulb with one-way adverts from `hci0` (repository integration in
  `ha/custom_components/tuya_beacon_p1/`, runbook
  [`docs/tuya-beacon-p1.md`](../docs/tuya-beacon-p1.md)). Its state is assumed,
  not reported by the bulb. It is a member of `Luz pasillo`, so its assumed
  state can make the group state wrong after a wall-switch or power cut. Its
  colours and white range are calibrated to match the Zigbee bulbs (`hue_map`,
  `white_range_kelvin`); the entity shows the requested values, not the sent ones.
- Recorder, history, logbook, API, and Assist pipeline support are enabled.
- `input_datetime.charmander_last_seen` and the `Charmander visto` / `Charmander horas` template sensors hold
  the cat detector's last sighting (see Cameras and Media).
- Camera snapshots are stored in `/config/media/snapshots` (media source
  `local`, login required; never `/config/www`, which is public), and
  notifications attach them as `/media/local/snapshots/...`. A retention shell
  command removes alarm snapshots older than 30 days, and every photo older than
  30 days left in the old public `/config/www/snapshots` folder.
- The alarm siren and the arm/disarm chimes are local files in `/config/media/sounds` (repo
  `ha/media/sounds/`, untracked; restored per the disaster recovery runbook), played as
  `media-source://media_source/local/sounds/...`, so they work without internet.
- `script.anunciar` speaks a message with the Gemini TTS engine on the Cast
  speakers (`donde`: `dormitorio`, `despacho` or `todos` = both, default
  `todos`; an unknown room, including `salon`, logs a warning and speaks
  nothing, because the salon Cast device is the TV's Chromecast). It is exposed
  to Assist, and every spoken alert goes through it.
- A trigger-based template sensor, `Previsión del tiempo`, summarizes today's
  and tomorrow's daily forecast from `weather.casa` every 30 minutes.
- Template binary sensors `Presence destaben` and `Presence carolmontaes` (GPS
  cross-checked with Wi-Fi, see [`docs/presence.md`](../docs/presence.md)) and
  `Home occupancy` (either motion sensor), plus two `history_stats` sensors
  (`Occupied time 3h`, `Occupancy visits 3h`) that feed the vacuum's occupancy
  trigger.
- `input_select.light_show` and the scripts `light_show_start`,
  `light_show_stop` and `light_show_run` run timed light shows on an ordered
  list of lights for the floor-plan dashboard: the lights' state is saved
  first and put back afterwards (the comment above the scripts lists the
  hallway bulb quirks they work around). The hallway is white outside shows:
  `script.light_white` turns colour lights back to the hallway white at the
  end of «bienvenida» (after its 20 s amber welcome) and «atardecer», and in
  `light_show_stop` for lights that were off before the show (lights that
  were on get their saved state back). The `hallway.white_on_switch_on`
  automation does the same when an automation switches a hallway light on in
  a colour with no show running (a switch-on by a person is left as it is).
- `input_boolean.alarm_silent_arm` mutes the spoken alarm enable/disable
  announcements while `night.arm_alarm` arms the alarm and while
  `alarm.disarm_morning` disarms it.
- Three automations use the Gemini AI Task entity: `alarm.person_described`
  (scene description to both phones while the alarm is on, never identity),
  `ender.ai_failure_watch` (despacho camera check every 10 minutes, skipped in camera privacy mode, while
  printing, notification only) and `ha.weekly_ai_audit` (below). Each one has
  a fallback or skips its message if Gemini fails. Spoken summaries are on
  demand only.
- `ha.weekly_ai_audit` runs on Sundays at 11:00: a read-only health check
  (devices with entities unavailable for more than an hour, batteries below
  25 %, pending updates, last backup, Zigbee bridge, unavailable automations)
  summarised by Gemini (plain text if Gemini fails). The summary and the raw
  data go to the netwatch Telegram chat through a send-only `telegram_bot`
  entry (configured in the UI, entity `notify.netwatch_telegram`) as HTML
  (`parse_mode: html`; every name is HTML-escaped, keep it that way) and to a
  persistent notification. Entities of the `mobile_app` integration (phones,
  laptops) are left out of the unavailable list, because being offline is
  normal for them.
- The printer alerts (`smoke.printing_alert`, `ender.print_complete_snapshot`)
  take their photo from the despacho camera (`camera.tapo_camera_3ca0_hd_stream`, aimed at the printer, which has no camera of its own) with
  `continue_on_error`, so a missing camera never blocks the alert itself.
- The `ASUS PC` wake_on_lan switch wakes the ASUS laptop and suspends it
  through `shell_command.asus_power` (SSH with a restricted key; command in
  the `asus_power_cmd` secret). The `Teles` template switch turns both TV
  remotes on or off and is exposed to Assist.
- `script.ender_jog` jogs the printer's X or Y axis over Moonraker; it refuses
  to run unless the print state is idle (standby, complete, cancelled, error; never
  unavailable) and accepts only a number within +-220 mm.

[`ha/scenes.yaml`](../ha/scenes.yaml) is currently empty. Do not propose scene
changes as though a configured scene catalog exists.

## Functional Entity Groups

### Lighting and Local Controls

Source: [`ha/automations.yaml`](../ha/automations.yaml) and
[`ha/configuration.yaml`](../ha/configuration.yaml).

- `light.luz_pasillo` is the hallway group control used by the button, door,
  entry-motion and home-empty flows. The door-open flow lights the individual
  hallway bulbs one by one from the door, and entry motion lights a fixed
  three-bulb subset; both keep the order of the former numbered endpoints
  (`light_1`..`light_7`), recorded as comments on the group's members. Light
  steps followed by other actions use `continue_on_error`, so a Bluetooth bulb
  failure never blocks camera presets or alarm arming.
- Two Zigbee2MQTT button action topics accept `single`, `double`, and `hold`
  payloads. Existing actions control lighting, plugs, and alarm enablement.
- Entry contact and entry occupancy flows turn on hallway bulbs in that fixed
  order. The entry close flow handles delayed group shutdown and camera preset selection.

### Access, Presence, and Alarm

Source: [`ha/automations.yaml`](../ha/automations.yaml).

- The presence template sensors (`binary_sensor.presence_destaben`,
  `binary_sensor.presence_carolmontaes`) drive home-empty shutdown, return-home
  alarm disarm (`presence.alarm_disarm`), the morning disarm and the
  first-arrival restore (`presence.restore_on_arrival`). They are
  safety-sensitive dependencies, not a substitute for a verified occupancy model.
- Door and window contacts participate in entry behavior, alarm activation,
  and the nighttime arming precondition.
- The alarm automation can capture a camera snapshot, issue local media alerts,
  send mobile notifications, and apply a cooldown. It also has explicit enable
  and disable announcements, spoken through `script.anunciar`.
- `alarm.security_alert`: with the alarm on, a door or window opening sounds
  the speakers, moves the camera to the entry preset, takes a snapshot and
  sends a critical push to both phones, at most once every 5 minutes.
- `night.arm_alarm` arms silently from 23:00 with both people home, on the
  Pixel going on its charger or the bedroom lamp going off, or at 01:00 unless
  the salon TV is on. An open or unavailable contact is spoken at bedtime or
  pushed at 01:00 instead of arming. `alarm.disarm_morning` disarms silently
  after 05:30 with someone home (kitchen presence, bedroom lamp on, or 09:00).
  See [`docs/presence.md`](../docs/presence.md).
- `alarm.person_detected` pushes a salon snapshot to both phones when the
  camera detects a person while the alarm is on and nobody is home (5-minute
  cooldown, no siren); `alarm.person_described` adds a one-sentence Gemini
  description. At night, with people home, only doors and windows count.

Changes involving people, doors, windows, cameras, alarms, push notifications,
or MQTT exposure require a Home Security Reviewer assessment before editing.

### Comfort, Appliances, and Cleaning

Source: [`ha/automations.yaml`](../ha/automations.yaml) and
[`ha/scripts.yaml`](../ha/scripts.yaml).

- The air purifier has scheduled `Auto` and `Sleep` preset actions.
- A configured plug is scheduled as a heater control. Do not replace its fixed
  schedule with temperature-based logic without a tracked, verified sensor and
  a safety review of the connected load.
- For the other configured plugs, use the configured aliases and ownership rather than inferring appliance purpose
  from an entity identifier.
- Daily cleaning uses the configured vacuum and purifier. The
  `vacuum_clean_all_or_return` script starts cleaning when idle or returns an
  active vacuum to base.
- `vacuum.clean_after_occupancy` starts the vacuum after long or frequent
  occupancy once neither motion sensor detects anyone, between 09:00 and 22:00
  (6 h cooldown; a person sitting still counts as absent), `vacuum.error_notify` reports
  vacuum errors, and `presence.restore_on_arrival` turns the heater plug back
  on at the first arrival inside its 07:30-23:00 schedule.
- Low water and low battery conditions send configured mobile notifications.
  The low-battery scan applies to sensor entity IDs containing `battery` and
  reports values below five percent.
- Cat chores: `cat.water_due` and `cat.litter_due` turn on
  `input_boolean.cat_water_pending` / `cat_litter_pending` every 15 days from
  fixed anchor dates; while pending, `cat.*_remind` pushes both phones at
  10:00:30 and 19:00 with a "Hecho" action, and `cat.*_done` clears it.

### Cameras and Media

Source: [`ha/automations.yaml`](../ha/automations.yaml) and
[`ha/scripts.yaml`](../ha/scripts.yaml).

- Camera preset scripts select the configured entry or living-area presets.
- Motion, door, departure, and alarm flows can select a camera preset.
- `faceid.charmander_seen` (cat only, never people): salon camera motion, at
  most every 2 minutes, writes one snapshot to the private
  `/config/faceid_tmp`, asks the local cat detector
  (`shell_command.faceid_analyze`, command in a secret), deletes the frame and,
  when Charmander is seen, sets `input_datetime.charmander_last_seen`. The
  `Charmander visto`/`Charmander horas` sensors and the coloured "Char" tile
  read it. No photo is kept.
- Media players provide alarm tones and announcements. Avoid changing volume or
  playback behavior without considering the alarm path.

Camera availability and camera endpoint details are live deployment facts. Do
not record them here or treat a diagnostic failure as a configuration defect.

### Meshtastic

Source: [`ha/configuration.yaml`](../ha/configuration.yaml) and
[`ha/automations.yaml`](../ha/automations.yaml).

- Recent public activity is shifted through five helpers after a configured
  Meshtastic event passes channel, sender-availability, and non-empty-message
  checks. Stored messages (140 characters at most, 100 for the packet writer)
  are JSON-encoded (UTF-8, no HTML escaping) and
  shortened in 20-character steps until the JSON fits the 255-character helper.
- Each channel's latest message goes to a `meshtastic_last_*` helper, read by
  the `Meshtastic Last *` template sensors: Bots and Test from the
  `meshtastic_message_log` event, MediumFast, Iberia and Zaragoza from the
  `meshtastic_api_packet` event (channel indexes 0, 1 and 4), which also
  stores the hop counts exposed as `hop_start` and `hop_limit`. Empty
  messages are skipped, so they never overwrite the last real one.
- The broadcast event delegates to a dedicated queued script. That script
  accepts a non-empty message of up to 240 characters, uses the configured
  channel, and requests no acknowledgement.
- Derived rates and one-hour statistics support observability of configured
  Meshtastic counters. They are not evidence of current network health.

Preserve message validation, fixed-channel routing, and bounded helper storage
when changing these flows.

## MQTT Contract

Source: [`ha/configuration.yaml`](../ha/configuration.yaml),
[`ha/automations.yaml`](../ha/automations.yaml), and
[`mosquitto/config/mosquitto.conf`](../mosquitto/config/mosquitto.conf).

- No YAML MQTT entities remain: the Zigbee bulbs and sensors come from
  Zigbee2MQTT discovery.
- Button automations consume Zigbee2MQTT action topics, not Home Assistant
  device triggers. Preserve the payload contract when changing button behavior.
- Mosquitto listens on its configured listener, disables anonymous access, and
  requires a password file. Never document, inspect, or add credential values.

## Dashboard Workflows

«Casa» (3D floor plan, the default dashboard) is generated and released from
homelab-infra (`floorplan/`), not from this repository. «Monitoring» is the YAML
dashboard [`ha/dashboards/monitoring.yaml`](../ha/dashboards/monitoring.yaml). The
former YAML dashboard «Principal» (`ha/ui-lovelace.yaml`) was removed on
2026-12-22 and remains in the Git history.

## Change Routing

- Automations, scripts, core configuration, and MQTT definitions: Home
  Assistant Engineer, after verifying every referenced entity in tracked files.
- Alarms, access, cameras, presence, notifications, and MQTT security: Home
  Security Reviewer before implementation.
- Presence or occupancy design: Presence Intelligence Planner.
- Assist or voice behavior: Assist Experience Designer.
- Dashboard behavior: homelab-infra (`floorplan/`), outside this repository.
- Recorder, runtime events, availability, or container incidents: Home
  Operations Diagnostician, using the bounded read-only diagnostic exception.

Validate tracked configuration changes with the `ha-validation` skill. Do not
restart, reload, deploy, or call Home Assistant services unless explicitly
requested.