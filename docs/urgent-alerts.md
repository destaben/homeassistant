# Urgent alerts

Alerts that must be heard at any hour go to both phones through `script.aviso_urgente`. The phones stay on at night,
without Focus or Do Not Disturb, and the quiet hours of the non-urgent notifications are decided by Home Assistant
(see [live-progress.md](live-progress.md)).

| Phone | How it breaks through |
|---|---|
| iPhone (`notify.mobile_app_david_iphone`) | Critical notification: `push.sound.critical: 1`, volume 1.0, `interruption-level: critical`. Sounds when muted or in a Focus |
| Android (`notify.mobile_app_pixel_10a`) | `channel: alarm_stream`, `ttl: 0`, `priority: high`: delivered at once and played on the alarm stream, so it rings on silent or vibrate |

Each phone is called with `continue_on_error`, so one failing does not stop the other. The optional picture is sent as
`attachment.url` (iOS) and `image` (Android).

## Who uses it

| Automation | Alert |
|---|---|
| `alarm.security_alert` | Door or window opened with the alarm armed, with the camera picture |
| `alarm.person_detected` | Person on the salón camera with the alarm armed, with the picture |
| `smoke.printing_alert` | Smoke detector (the printer picture follows as a normal notification to both phones) |
| `vacuum.error_notify` | Vacuum error |
| `low_level_water` | Vacuum water warning |

## Setup on the phones

- iPhone: allow **Critical Alerts** for Home Assistant (iOS Settings → Notifications → Home Assistant). iOS asks once.
- Android: the first `alarm_stream` alert creates the channel; check that the app may override Do Not Disturb if it is
  ever used (Android Settings → Apps → Home Assistant → Notifications).
