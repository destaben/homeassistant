# Live progress on the lock screen

The 3D printer and the vacuum show their progress on David's iPhone as a Live Activity (Lock Screen and Dynamic
Island), from a `notify.mobile_app_*` call with `live_update: true`; see the companion docs, "Live Activities and Live
Updates". Carol's Android phone (`notify.mobile_app_pixel_10a`) was removed from it on request on 2026-12-24 and
gets no live progress; to add a phone back, add an entry to `people` in `script.progreso_vivo`, an
`input_boolean.progreso_vivo_<person>` switch, and that switch and notify action to `progreso_vivo.switched_off`.

## What sends what

| Piece | Role |
|---|---|
| `script.progreso_vivo` | Starts, updates or ends one activity (by `tag`) on each phone, applying the rules below |
| `ender.live_progress` | Printer: every 5 % and on state changes while printing or paused (file name, progress bar, time left as a countdown); ends on `complete`, `cancelled`, `error` or `standby`. `unavailable` (the nightly 04:32 reconnect) is not an end |
| `vacuum.live_progress` | Vacuum: state and room while cleaning, returning, paused or in error, area so far in the chip; ends when docked or idle |
| `progreso_vivo.switched_off` | Clears a person's running activities as soon as their switch goes off |
| `input_boolean.progreso_vivo_david` | Per-person switch |
| `input_text.progreso_vivo_activos` | Activities running now, JSON `{"<tag>:<person>": <start epoch>}` |

## Rules per phone

- Switch off: nothing is shown, and a running activity is cleared.
- Night: 23:00-08:00, or the alarm armed (`automation.alarm` on) with someone home (`binary_sensor.home_occupancy`),
  which covers going to bed earlier. Home Assistant decides it, not the phones: they stay on at night, without Focus
  or Do Not Disturb, so the urgent alerts (`script.aviso_urgente`) are heard. At night no new activity starts, because
  the first push of an activity always alerts; one already running keeps updating silently (iOS `silent`, Android
  `alert_once`).
- iOS ends an activity after 8 hours, so one running for 7.5 hours is cleared and started again (not at night).
- Ending sends `clear_notification` to every phone in the list every time, whether or not the list says an activity
  runs there.
- Tapping the activity opens the «Casa» dashboard.

## Setup after deploying

1. Turn the switch on once (new `input_boolean` helpers start off).
2. iPhone: allow Live Activities for Home Assistant in iOS Settings; accept the one-time disclosure on the first
   activity.

## Limits

- iOS needs the app to reach Home Assistant to exchange the activity token: away from home that means the VPN.
- iOS limits how many new activities can be started by push; starting and ending many while testing drains that budget
  for minutes to hours (they then fail silently). Test with one real print.
- Updates are pushes: the printer sends about 20 per print and the vacuum one per room, well under the iOS limits.
