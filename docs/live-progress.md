# Live progress on the lock screen

The 3D printer and the vacuum show their progress on the lock screen of both phones: a Live Activity on the iPhone
(Lock Screen and Dynamic Island) and a Live Update on the Android phone (pinned notification, status bar chip). Both
come from one `notify.mobile_app_*` call with `live_update: true`; see the companion docs, "Live Activities and Live
Updates".

## What sends what

| Piece | Role |
|---|---|
| `script.progreso_vivo` | Starts, updates or ends one activity (by `tag`) on each phone, applying the rules below |
| `ender.live_progress` | Printer: every 5 % and on state changes while printing or paused (file name, progress bar, time left as a countdown); ends on `complete`, `cancelled`, `error` or `standby`. `unavailable` (the nightly 04:32 reconnect) is not an end |
| `vacuum.live_progress` | Vacuum: state and room while cleaning, returning, paused or in error, area so far in the chip; ends when docked or idle |
| `progreso_vivo.switched_off` | Clears a person's running activities as soon as their switch goes off |
| `input_boolean.progreso_vivo_david`, `input_boolean.progreso_vivo_carol` | Per-person switch |
| `input_text.progreso_vivo_activos` | Activities running now, JSON `{"<tag>:<person>": <start epoch>}` |

## Rules per phone

- Switch off: nothing is shown, and a running activity is cleared.
- Do Not Disturb: iOS Focus (`binary_sensor.david_iphone_focus`), Android Do Not Disturb
  (`sensor.pixel_10a_do_not_disturb_sensor`), or the quiet hours 23:00-08:00. In DND no new activity starts, because
  the first push of an activity always alerts; one already running keeps updating silently (iOS `silent`, Android
  `alert_once`). A DND sensor that is unavailable counts as not in DND.
- iOS ends an activity after 8 hours, so one running for 7.5 hours is cleared and started again (not in DND).
- Ending sends `clear_notification` to both phones every time, whether or not the list says an activity runs there.
- Tapping the activity opens the «Casa» dashboard.

## Setup after deploying

1. Turn both switches on once (new `input_boolean` helpers start off).
2. iPhone: enable the **Focus** sensor in the companion app (Settings → Companion App → Sensors) and allow Live
   Activities for Home Assistant in iOS Settings; accept the one-time disclosure on the first activity.
3. Android: enable the **Do Not Disturb** sensor in the companion app, then check that the entity is
   `sensor.pixel_10a_do_not_disturb_sensor`; if the app named it differently, change the id in `script.progreso_vivo`.

## Limits

- iOS needs the app to reach Home Assistant to exchange the activity token: away from home that means the VPN.
- iOS limits how many new activities can be started by push; starting and ending many while testing drains that budget
  for minutes to hours (they then fail silently). Test with one real print.
- Updates are pushes: the printer sends about 20 per print and the vacuum one per room, well under the iOS limits.
