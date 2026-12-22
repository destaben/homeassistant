# Presence (GPS cross-checked with Wi-Fi)

`binary_sensor.presence_destaben` and `binary_sensor.presence_carolmontaes` (defined under `template:` in
[ha/configuration.yaml](../ha/configuration.yaml)) are `on` when the person's GPS state is `home` **or** the
phone reports the home Wi-Fi **and** GPS places it within 0.5 km of `zone.home`. GPS "away" near home with home Wi-Fi
is treated as a GPS error; farther away the Wi-Fi reading is ignored because it may be a stale SSID.

- Home SSID: read from the two Tapo cameras' `network_ssid` sensors, so no SSID is stored in this repo.
- Phone Wi-Fi sources (Companion App sensors, must be enabled in the app; verified on the live system 2026-12-07):
  `sensor.david_iphone_ssid` (iOS "SSID") and `sensor.pixel_10a_wi_fi_connection` (Android "WiFi connection").
  If one is missing the sensor falls back to GPS only.
- The sensors become `unavailable` (never `off`) when GPS is `unknown`/`unavailable` and there is no Wi-Fi evidence,
  so `home.empty` does not arm the alarm on an unreliable reading.
- Attributes `gps_home`, `wifi_home` and `distance_km` show each source and the GPS distance to home; `gps_home` false with
  `wifi_home` true means the Wi-Fi corrected the GPS (or was ignored, if `distance_km` >= 0.5).
- Used by `entry.motion`, `home.empty`, `presence.alarm_disarm`, `presence.restore_on_arrival`, `night.arm_alarm`,
  `alarm.disarm_morning`, `alarm.disarm_when_phone_unplugged_morning`, `alarm.person_detected` and
  `alarm.person_described`. The dashboard still shows the raw `person.*` entities.
- Known limit: a stale home SSID is only caught once GPS puts the phone 0.5 km or more away. Review `wifi_home`
  against reality after enabling the sensors.

## Night arming and morning disarm (2026-12-22)

Measured over the week before: the iPhone almost never reports its charging state at night (its data and Wi-Fi are off), the Pixel charges on about
half the nights, and the hallway and salon motion sensors fire all night (the cat). So:
- `night.arm_alarm` arms silently from 23:00, with both people home, on the first bedtime signal (the Pixel's
  `charger_type` leaves `none`, or the bedroom lamp goes off or is cut at the wall), or at 01:00 at the latest unless the
  salon TV is on. With a door or window open it speaks which one at bedtime, or sends a push at 01:00.
- `alarm.disarm_morning` disarms silently after 05:30, while someone is home, on kitchen presence or the bedroom lamp
  switched on, or at 09:00 at the latest. `alarm.disarm_when_phone_unplugged_morning` (spoken, from 05:30) still works alongside it.
- `presence.alarm_disarm` disarms on an arrival when the house was empty, or when that person had been away (off, or
  unavailable/unknown) for 10 minutes; a sensor back from 10 minutes unavailable can therefore disarm a night arm
  (accepted: automatic disarming is fine). The few seconds of unavailable at the 04:00 restart never disarm. `home.empty` arms after both have been away for 2 minutes. Short trips (the shop is 100 m away) are real
  absences, and the presence sensors do report them (zone changes): what looked like flicker in the history was trips.
- At night only doors and windows count: `alarm.person_detected` and `alarm.person_described` (camera person
  detection) only run while the house is empty. David turns mobile data and Wi-Fi off at night, so his phone reports
  nothing until morning: his presence stays `on` overnight and his phone's charging state is never used.
