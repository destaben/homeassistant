# Presence (GPS cross-checked with Wi-Fi)

`binary_sensor.presence_destaben` and `binary_sensor.presence_carolmontaes` (defined under `template:` in
[ha/configuration.yaml](../ha/configuration.yaml)) are `on` when the person's GPS state is `home` **or** the
phone reports the home Wi-Fi. GPS "away" while the phone is on the home Wi-Fi is treated as a GPS error.

- Home SSID: read from the two Tapo cameras' `network_ssid` sensors, so no SSID is stored in this repo.
- Phone Wi-Fi sources (Companion App sensors, must be enabled in the app; **unverified on the live system**):
  `sensor.david_iphone_ssid` (iOS "SSID") and `sensor.pixel_10a_wifi_connection` (Android "WiFi connection").
  Until they exist the sensors fall back to GPS only.
- The sensors become `unavailable` (never `off`) when GPS is `unknown`/`unavailable` and there is no Wi-Fi evidence,
  so `home.empty` does not arm the alarm on an unreliable reading.
- Attributes `gps_home` and `wifi_home` show which source says home; they differ when GPS is wrong.
- Used by `entry.motion`, `home.empty`, `presence.alarm_disarm`, `night.arm_alarm_when_phones_charging` and
  `alarm.disarm_when_phone_unplugged_morning`. The dashboard still shows the raw `person.*` entities.
- Known limit: if the phone keeps a stale home SSID after leaving (app not updating), the person stays `home`.
  Check `wifi_home` against reality after enabling the sensors.
