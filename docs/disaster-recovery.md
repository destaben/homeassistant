# Disaster Recovery Runbook

This runbook describes how to rebuild the tracked deployment after a host loss. It does not replace encrypted, access-controlled backups of untracked data. Test the procedure in an isolated environment at least once after material changes.

## Recovery Scope

The Git repository restores the tracked Compose, Home Assistant, and Mosquitto configuration (the «Casa» dashboard is restored from homelab-infra). A complete recovery also requires secure backups of the following untracked data:

- Home Assistant runtime state needed by the deployment, including integration and entity registries, custom integrations, frontend resources, and media required by automations. Camera snapshots live in `ha/media/snapshots` (the tracked `ha/media/` folder must exist, or Home Assistant will not start). Do not restore anything into `ha/www/snapshots`: that folder is public; move old photos to `ha/media/snapshots` instead.
- Zigbee2MQTT data, including its configuration, coordinator backup, network key, and state.
- Home Assistant secrets and Mosquitto password material.
- ESPHome data in `esphome/`: device configs, `secrets.yaml`, and the API encryption and OTA keys. Without them the devices cannot be updated over the air or re-adopted and must be re-flashed over USB.
- The `.env` file holding `ESPHOME_USERNAME` and `ESPHOME_PASSWORD`, the ESPHome dashboard login.
- Matter Hub data (`matter-hub/data`: bridge config and Matter fabric keys) and its `matter-hub/.env` (token of the non-admin HA user `matter-hub` and the web UI login). Without the data directory, the bridge must be paired again in Google Home.
- The custom integrations and dashboard plugins listed with their pinned versions in [custom-integrations.md](custom-integrations.md), including Browser Mod. The exception is `tuya_beacon_p1`, which is tracked in this repository and comes back with the checkout; its runtime sequence file `.storage/tuya_beacon_p1.seq.json` is part of the Home Assistant runtime state (after restoring an older copy, raise `initial_sequence` as described in [tuya-beacon-p1.md](tuya-beacon-p1.md)).

Never store these backup contents or credential values in Git. Keep encrypted off-host copies and record their location, owner, retention period, and last successful restore test outside this repository.

## Host Preconditions

Before restoring, verify the replacement host has Docker Engine and Docker Compose, the correct timezone, and access to the required network.

Check the device paths in [docker-compose.yaml](../docker-compose.yaml) before starting services. The tracked configuration references a specific Zigbee USB adapter path under `/dev/serial/by-id/` (Zigbee2MQTT only; Home Assistant gets no USB device), `/run/dbus`, and `/run/udev`. Replacement hardware may use different paths.

Do not run a restore host against the production Zigbee coordinator or network until the recovery plan explicitly calls for cutover. Two active services using the same coordinator or Zigbee network can cause data loss or device instability.

## Home Assistant from an Encrypted Backup

A Home Assistant backup is one source for the runtime data listed in [Recovery Scope](#recovery-scope): it brings back
`ha/`, including `secrets.yaml`, and the database when the backup includes it. Logs, caches and older backup files are left
out, as is everything outside `ha/`. If the restored `secrets.yaml` differs from the approved secret store, the store wins.

Decrypting a backup requires its encryption key. Home Assistant offers it as the "emergency kit" download under
**Settings > System > Backups**. Keep it in the approved secret store, not only on the Home Assistant host.

To restore on a host, this upload replaces copying Home Assistant data by hand in step 2 of the
[Restore Procedure](#restore-procedure). Keep the checkout as it is (`ha/media/` must exist, and create `ha/faceid_tmp` as
in step 5), then start the Compose image tag. If the backup was made by a newer version, update the pinned tag first, in
Git. Port `8123` is plain HTTP: do not type the key into it across the LAN. Tunnel it with
`ssh -L 8123:127.0.0.1:8123 <host>`, open `http://localhost:8123`, choose **Upload backup** and enter the key.

The restore replaces `ha/`, including tracked files, with the backup's older copies. The approved revision wins: stop Home
Assistant, review `git status` and `git diff`, run `git checkout -- ha`, and start it again. Then:

- A backup can bring back `ha/www/snapshots`, which is public. Move anything in it to `ha/media/snapshots`.
- Raise `initial_sequence` as described in [tuya-beacon-p1.md](tuya-beacon-p1.md).
- Reinstall Spook at the version in [custom-integrations.md](custom-integrations.md): it creates its
  `custom_components/spook_*` entries as symlinks, and the backup does not preserve them.

### Testing a Backup Without Touching Production

A restored copy holds the real credentials. With network access it would run the automations against the real devices, send
notifications, compete for the Telegram bot, and write to and prune the off-host backups. Test it without a network:

Run step 5 even if an earlier step fails or is interrupted, and before trying again.

1. Create an internal network and start a disposable container on it, on a machine other than the production host. Use the
   image tag that made the backup, or a newer one:

   ```bash
   mkdir -m 700 ha-drill
   docker network create --internal ha-drill
   # :Z labels the folder on SELinux hosts and is ignored elsewhere.
   docker run -d --name ha-drill --network ha-drill --restart no \
     -v "$PWD/ha-drill:/config:Z" ghcr.io/home-assistant/home-assistant:<backup version>
   ```

2. Before restoring, check from inside the container that the production host and the internet are unreachable. Use IP
   addresses, not names:

   ```bash
   docker exec ha-drill curl --version >/dev/null || echo "STOP: no curl"
   for url in http://<production IP>:8123 https://1.1.1.1; do
     docker exec ha-drill curl -sk -m 6 -o /dev/null "$url"; echo "$url -> $?"
   done
   ```

   Only exit status `7` (cannot connect) or `28` (timeout) means blocked. Stop on any other value.
3. From the same machine, so the key never crosses the network, open `http://<container-ip>:8123`, choose **Upload
   backup** and enter the key.
4. Compare entities, devices, automations, dashboards and history with production. Integrations that need the network fail,
   custom integrations whose packages cannot be installed do not load, and the first start takes several minutes.
5. Remove the container, the network and the restored files, which belong to root, and then the downloaded backup file
   (by default in the browser's download folder). Run from the folder that holds `ha-drill`:

   ```bash
   docker rm -f ha-drill
   docker network rm ha-drill
   sudo rm -rf ./ha-drill
   test ! -e ha-drill && echo "restored files removed"
   ```

## Restore Procedure

1. Clone this repository at the intended revision to `/opt/homeassistant`. This single checkout is both the tracked configuration and the Compose working directory.
2. Restore Home Assistant runtime data (from a Home Assistant backup, use
   [the upload](#home-assistant-from-an-encrypted-backup) instead of copying it), Zigbee2MQTT data, ESPHome data (`esphome/`), the `.env` file (mode 0600), and Mosquitto password material into that checkout with their original ownership and permissions. Use [ha/secrets.yaml.example](../ha/secrets.yaml.example) only as a list of secret-key names; obtain values from the approved secret store.
3. Restore `matter-hub/data` and `matter-hub/.env` (mode 0600). If the data directory is lost, create a new non-admin, local-only HA user `matter-hub` with a long-lived token, recreate the bridge filtered on the `matter` entity label, and pair it again in Google Home.
4. Confirm the Mosquitto password file exists in the restored directory mounted as `/etc/mosquitto/passwd`. Keep anonymous access disabled.
5. Confirm the Home Assistant, Zigbee2MQTT, ESPHome, and Mosquitto mount paths in [docker-compose.yaml](../docker-compose.yaml) exist inside `/opt/homeassistant`. Adjust only verified replacement-hardware paths; do not add credentials to Compose. Create the private scratch folder of the cat detector, which `allowlist_external_dirs` requires to exist: `mkdir -m 700 ha/faceid_tmp`.
   Restore the alarm sounds in `ha/media/sounds/` (played from Home Assistant so the siren works without internet;
   not committed, because the Pixabay licence does not allow redistributing the files on their own). If they are not
   in the backup, download them again and check the hashes:

   ```bash
   mkdir -p ha/media/sounds
   (
     cd ha/media/sounds
     curl -fsSL -o alarm_armed.mp3 "https://cdn.pixabay.com/download/audio/2025/07/09/audio_a9c21b6107.mp3"
     curl -fsSL -o alarm_disarmed.mp3 "https://cdn.pixabay.com/download/audio/2025/01/22/audio_29d0954d88.mp3"
     curl -fsSL -o alarm_siren.mp3 "https://cdn.pixabay.com/download/audio/2022/03/09/audio_fb0098c6da.mp3"
     printf '%s  %s\n' \
       85d5a423ffb46c764e34d3a9cd14b13eb094776352a21d82f2775d795617d0df alarm_armed.mp3 \
       d0d6473f9106bc028fb0503646a46be5d44382ace506c3339026106e854099e5 alarm_disarmed.mp3 \
       0a879af44d32295d7f380c2f2404005e1ffbc28fb21124459f351e2c3af74fae alarm_siren.mp3 | sha256sum -c
   )
   ```

   If any line reports `FAILED`, delete that file and do not use it: take it from a backup, or pick a replacement
   sound and update the hash here in the same pull request.
6. Run the tracked validation commands:

   ```bash
   pip install yamllint
   yamllint -c .yamllint.yml \
     ha/configuration.yaml ha/automations.yaml ha/scripts.yaml \
     ha/scenes.yaml ha/secrets.yaml.example \
     docker-compose.yaml .yamllint.yml .github/workflows/*.yml .github/ISSUE_TEMPLATE/*.yml
   docker compose config --quiet
   ```

7. Install the custom integrations and plugins first (step 9) when they are required to load the restored configuration. From `/opt/homeassistant`, start the restored stack with `docker compose pull`, `docker compose up -d`, and `docker compose ps`. Do not start or restart the production deployment merely to test this document.
8. In Home Assistant, run **Developer Tools → YAML → Check configuration** before any production reload or restart.
9. Install the custom integrations and plugins at the versions in [custom-integrations.md](custom-integrations.md). Browser Mod is installed but no dashboard uses it since «Principal» was removed (2026-12-22); it is installed from that table and not kept in Git.

## Post-Restore Verification

Verify these outcomes in the restored environment before treating it as ready:

- Mosquitto rejects anonymous access and Home Assistant and Zigbee2MQTT connect with their restored credentials. From another LAN host, ports `1883` and `8082` are closed (both bind to loopback only).
- The ESPHome dashboard on port `6052` asks for the login from `.env`, and a device accepts an OTA update from it with the restored keys.
- The Zigbee coordinator is detected at the verified path and expected devices are available.
- Home Assistant resolves the entities referenced by automations, scripts, and TTS announcements.
- The alarm starts disabled until an owner confirms the current door/window contacts, presence states, and phone charging states.
- Snapshot storage cleanup, alarm notifications, and TTS announcements work as intended.
- **Media → Local media → sounds** lists `alarm_armed.mp3`, `alarm_disarmed.mp3` and `alarm_siren.mp3`, and a
  long press (hold) of button 1 plays the arm/disarm chime on the bedroom and office speakers.

Record the restore date, configuration revision, backup revision, failures, and follow-up work in the operational record. A successful YAML or Compose validation does not prove live hardware, credentials, integrations, or entity registries were restored correctly.

The retired source-to-runtime cutover scripts are not part of recovery. A clean
host uses the single `/opt/homeassistant` checkout above; do not recreate a
separate deployment directory or copy only the Compose file into one.

## Live-Verified Security Decisions

The tracked configuration intentionally leaves these decisions pending a live verification. Record the approved outcome and test it after recovery:

- The ESPHome dashboard (port `6052`) is reachable on the whole LAN over plain HTTP with a login (accepted 2026-12-20: no root on the host for a firewall rule, as for Home Assistant `8123`). Revisit it if it ever needs to be reachable from outside the LAN.
- Mosquitto and the Zigbee2MQTT frontend listen on loopback only (decided 2026-12-21): 30 days of broker logs showed no MQTT client except Home Assistant and Zigbee2MQTT, and the frontend has no `frontend.auth_token` set (live check, 2026-12-21). Open the frontend through `ssh -L 8082:127.0.0.1:8082 <host>`. Before binding either to the LAN again, add the new client's credentials (MQTT) or set `frontend.auth_token` (Zigbee2MQTT).
- Verify whether Home Assistant still needs host networking, `NET_ADMIN`, `NET_RAW`, and an unconfined AppArmor profile before removing any of them. `NET_ADMIN` is required by `tuya_beacon_p1` to send its Bluetooth adverts (see [tuya-beacon-p1.md](tuya-beacon-p1.md)).
- Alarm policy (owner decision 2026-12-22): rule-based automations may disarm the alarm automatically (presence, schedule, phone charging); AI or voice output may not. The nighttime routine does not arm when a monitored door or window is open or unavailable, and says or pushes why.
- Verify the configured TTS provider and both speaker entities with a live announcement test. The provider and integration setup are runtime state, not tracked YAML.