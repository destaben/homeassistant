# Tuya Beacon P1 Bulbs (Local Bluetooth)

The hallway GU10 bulb is a Tuya Bluetooth **beacon** bulb (Smart Life), not Zigbee. It has no GATT connection and no
hub: the phone controls it with one-way Bluetooth advertisements in Tuya's Beacon v1 ("P1") format. The
`tuya_beacon_p1` custom integration in [`ha/custom_components/tuya_beacon_p1/`](../ha/custom_components/tuya_beacon_p1/)
sends the same advertisements from the Home Assistant host's Bluetooth adapter, so the bulb is controlled locally.
Tracking: [homelab-infra#52](https://github.com/destaben/homelab-infra/issues/52).

Smart Life stays installed only to pair new bulbs and obtain their key. Home Assistant is the day-to-day controller.

## What It Does

- One `light` entity per configured bulb with on/off, colour (`hs`), white (`color_temp`, 2700-6500 K) and brightness.
  A change that needs several DPs (switching on, then a colour) is sent as one advert per DP. Each advert is queued
  for 3 seconds but the next one replaces it: one second on air is enough for a single bulb, so every frame to a bulb
  waits until 1 second after the previous one (also across calls, which never interleave). The 3-second rule in the
  setup notes is about different bulbs sharing one advertising instance.
- After a power cut, every rejected advert of the last 10 seconds is resent in order once the bulb's SnReply arrives,
  so a multi-DP change is not left half applied.
- **No feedback**: the bulb does not acknowledge commands, so the entity has `assumed_state: true` and shows the last
  command sent. The only thing read back is the bulb's SnReply, used to resync after a power loss. A wall switch or
  power cut makes the shown state wrong until the next command.
- The last state is restored after a restart. Nothing is sent at startup.

## Protocol Summary

Each command is one legacy advertisement (31 bytes), handed to the kernel with the Bluetooth management API
(`Add Advertising`, the same call as `btmgmt add-adv`) and advertised for 3 seconds:

| Bytes | Content |
|---|---|
| `02 01 01` | Flags |
| `09 09` + 8 chars | Complete Local Name: the first 8 characters of Base64(bulb MAC) |
| `11 07` + 16 bytes | One 128-bit service UUID: an XXTEA-encrypted command block |

The block is `[cmd][CRC-8(MAC)][sequence, 24-bit big-endian][payload, 9 bytes zero-padded][CRC-8 of bytes 1..13][00]`,
encrypted with the bulb's 16-character `localKey` (Tuya big-endian XXTEA). On/off is `cmd 07` with payload
`01 01 01 <00|01>` (DP 1, bool). This format was confirmed by decrypting a real Smart Life command and by the bulb
obeying frames sent from the host.

Raw HCI commands are never used: injecting them desynchronised and hung the host's Realtek controller. The management
API lets the kernel schedule adverts alongside Home Assistant's own Bluetooth scanning. It needs `CAP_NET_ADMIN`,
which the Home Assistant container already has (`cap_add` in [docker-compose.yaml](../docker-compose.yaml)).

## Sequence Numbers

The bulb ignores a command whose sequence number is not above the last one it accepted, and also one that is far
ahead of it (a jump of about 15 million was ignored; about 110 ahead was accepted).

- The integration keeps the next number per bulb in `/config/.storage/tuya_beacon_p1.seq.json` and writes it **before**
  each send, so a number is never reused. Each command uses the next number (+1).
- The number used is `max(stored, initial_sequence)`. `initial_sequence` in the YAML is the only manual lever, and it
  can only move the counter forward.
- **After restoring a Home Assistant backup** the file goes back in time. Raise `initial_sequence` by about 50 and
  restart.
- **After a power loss the bulb raises the lowest number it accepts** (for example to 40001), so it rejects the next
  command. It answers with an encrypted *SnReply* advert (`cmd 04`, first data byte `00`) carrying the number it last
  accepted. The integration listens to the bulb through Home Assistant's Bluetooth scanner, checks the advert with the
  key, moves the counter past that number (forward only) and resends the rejected command once, only if its own
  sequence was below that number (an SnReply can also answer a Smart Life command, which must not be overridden). The first command
  after a power cut therefore arrives about 5 seconds late; the log shows a warning with the new sequence.
- **If the bulb still stops obeying** (no SnReply seen, for example because the scanner missed it), raise
  `initial_sequence` above the bulb's counter and restart. Write down the value that worked.
- If the file is corrupt the integration refuses to send instead of guessing: the service call fails with an error
  (shown in the UI) and the reason is logged. Stop Home Assistant,
  delete the file, raise `initial_sequence` by about 50 (it is usually behind the bulb's counter, and the bulb ignores
  old numbers while the entity still shows success), then start it again.
- Each send holds an exclusive lock on `tuya_beacon_p1.seq.json.lock` next to the file. Leave it alone; delete it only
  while Home Assistant is stopped.

## Configuration

```yaml
light:
  - platform: tuya_beacon_p1
    adapter: hci0          # optional, default hci0
    instance: 5            # optional, advertising instance 1-5, default 5
    devices:
      - name: "GU10 pasillo"
        mac: !secret tuya_beacon_gu10_pasillo_mac
        local_key: !secret tuya_beacon_gu10_pasillo_local_key
        initial_sequence: 10140
```

The MAC and the `localKey` live only in the untracked `ha/secrets.yaml` (placeholders in
[secrets.yaml.example](../ha/secrets.yaml.example)). Quote both values, so YAML never reads an all-digit key as a
number. Never commit, log or paste the key. Validation errors redact both
values, but when this block is invalid `check_config` also prints the whole block with the secrets resolved, so do not
paste that output anywhere.

## Deploy

The integration is deployed from this repository (it has no update entity). How depends on the host directory:

- **A checkout of this repository** mounted as `/config`: updating the checkout deploys both the folder and the
  `light:` block. Only add the two secrets.
- **A hand-maintained copy** whose `configuration.yaml` differs from the repository: copy
  `ha/custom_components/tuya_beacon_p1/` into its `custom_components/`, and insert the `light:` block (check first that
  it has no other top-level `light:`, because a duplicate key breaks the file).

In both cases back up the live `configuration.yaml` and `secrets.yaml` first, add the two secrets without printing the
key, run `docker exec homeassistant python -m homeassistant --script check_config -c /config`, then restart the
container.

## Verify

1. `light.gu10_pasillo` exists, has `assumed_state: true` and follows the `Luz pasillo` group.
2. Turning it off and on from the UI switches the bulb, and the sequence file grows by exactly 2.
3. Bluetooth sensors (for example the Bluetti) keep updating during and after the commands.
4. After the host's nightly reboot the state is restored and one command still works.
5. Resync: cut the bulb's power once at the wall (a single off/on; repeated cycles factory-reset Zigbee bulbs on the
   same circuit), wait for it to come back, send one command. It takes effect about 5 seconds later and the log shows
   the "resynced above … and resent" warning.

Run the unit tests with `python -m unittest discover -s tests -t .` (CI runs them on every pull request that touches
the integration).

## Adding a Bulb

1. Pair it in Smart Life.
2. Get its `localKey` and MAC (for example with a Smart Life QR login through `tuya-device-sharing-sdk`). Store them
   only in `secrets.yaml`.
3. Find a sequence baseline: capture one Smart Life command with `btmon` while toggling the bulb, decrypt it offline
   with the key and read its sequence number, then start a little above it.
4. Add an entry under `devices:` with its own `initial_sequence`. Counters are stored per MAC.
5. With several bulbs, commands sent less than 3 seconds apart on the same advertising instance cut the previous
   advert short. A light group sends to every member at the same moment, so give each Bluetooth bulb in a group its
   own instance. `instance` is a platform option, so that means one `platform: tuya_beacon_p1` block per bulb.
6. If it is a hallway bulb, add it to the `Luz pasillo` group.

## Colour and White DPs

Taken from Tuya's public Beacon SDK RGBCW light app (`tuya-iotos-beacon-sdk-ak80x`,
`app_bluebeacon_light_rgbcw_ak80x_pwm/app_dps.c`) and confirmed on the hallway GU10 on 2026-12-21 (red, blue and warm
white seen through the hallway camera):

| DP | Payload `[dp][type][len][value]` | Effect |
|---|---|---|
| 11 | `0b 00 04 <hue 2 bytes, 0..360> <saturation 0..100> <value 0..100>` | colour mode at that colour |
| 3 | `03 02 04 00 00 <brightness 2 bytes, 10..1000>` | white mode, brightness |
| 4 | `04 02 04 00 00 <temperature 2 bytes, 0 warm..1000 cold>` | white mode, colour temperature |

Work mode (DP 2), scenes (DP 12) and music (DP 13) also exist in the SDK but are not used. To check another DP,
capture Smart Life commands with `btmon` while changing one setting at a time and decrypt them offline. Using the app
moves the bulb's counter forward; the next Home Assistant command is then rejected once and resynced automatically.

## Rollback

Remove the `light:` block for `tuya_beacon_p1` from the live `configuration.yaml`, run the config check and restart.
The integration folder and the sequence file can stay; the bulb keeps working from Smart Life.
