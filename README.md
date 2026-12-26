# Home Assistant Configuration

This repository contains configuration-as-code for a Home Assistant deployment using Docker Compose. It is not a complete backup of live Home Assistant state: integrations, registries, databases, credentials, and device state may require separate recovery sources.

## Services

The tracked [Compose file](docker-compose.yaml) defines these services:

| Service | Image | Configured ports / networking |
|---|---|---|
| Home Assistant | `ghcr.io/home-assistant/home-assistant:2026.12.2` | Host network mode |
| Zigbee2MQTT | `koenkk/zigbee2mqtt:2.8.0` | Frontend on `127.0.0.1:8082` only (container port `8080`, no `frontend.auth_token` set); use an SSH tunnel |
| Mosquitto | `eclipse-mosquitto:2.0.18` (pinned by digest) | Port `1883` on loopback only (`127.0.0.1`, `::1`); bridge network |
| Matter Hub | `ghcr.io/riddix/home-assistant-matter-hub:2.1.1` (digest-pinned) | Host network mode; web UI `8482` (login required), Matter bridge `5540` |
| ESPHome | `ghcr.io/esphome/esphome:2026.9.1` | Host network mode; dashboard on port `6052`, login from `ESPHOME_USERNAME` and `ESPHOME_PASSWORD` in the untracked `.env` |

`esphome/` and `.env` are untracked and gitignored (device keys and the dashboard login). Restore the `esphome/` directory and create a `.env` with both variables on the host before `docker compose up`. Compose refuses to start any service while either variable is missing from `.env`; a missing `esphome/` is created empty, so the dashboard starts with no devices; see the [disaster recovery runbook](docs/disaster-recovery.md).

nginx and Cloudflared are not defined in the tracked Compose file. Check the current [GitHub issue tracker](https://github.com/destaben/homeassistant/issues) for proposed work and status; issue state is not maintained in this README.

## Repository Guide

- [ha/configuration.yaml](ha/configuration.yaml) is the Home Assistant entry point and includes automations and scripts.
- [ha/packages/](ha/packages/) holds self-contained feature files loaded as Home Assistant packages; today the estimated device consumption for the Energy dashboard ([docs/energy.md](docs/energy.md)) and the monitoring sensors, alerts and dashboard ([docs/monitoring.md](docs/monitoring.md)).
- [ha/automations.yaml](ha/automations.yaml) and [ha/scripts.yaml](ha/scripts.yaml) hold automation and script configuration. The «Casa» dashboard is not in this repository: it is generated and released from homelab-infra (`floorplan/`).
- [ha/secrets.yaml.example](ha/secrets.yaml.example) contains secret-key names and placeholder values. Supply credentials locally, reference them with `!secret`, and never commit real values.
- [mosquitto/config/mosquitto.conf](mosquitto/config/mosquitto.conf) configures the broker to require a password file at `/etc/mosquitto/passwd`; Compose maps `mosquitto/certs/` to that container path.
- [AGENTS.md](AGENTS.md) defines shared AI operating rules. Copilot context and repository agents/instructions are under `.github/`.
- [`.github/agents/`](.github/agents/) contains focused workspace agents, [`.github/instructions/`](.github/instructions/) contains file-scoped guidance, and [`.github/skills/`](.github/skills/) contains reusable workflows. Use the Documentation Steward and AI Context Audit when reviewing repository documentation or AI context.
- [`.github/prompts/`](.github/prompts/) contains entry points for automation delivery, presence design, security review, Assist/voice capability, and full repository reviews. The specialist tooling changes tracked files only after source verification and never deploys or performs live Home Assistant actions.
- The [Home Operations Diagnostician](.github/agents/home-operations-diagnostician.agent.md) investigates events and failures using bounded, read-only live Docker diagnostics. It may inspect operational evidence needed for a specific question, but cannot control devices, call services, restart or deploy containers, or inspect secrets.
- Use the [AI Vision Roadmap skill](.github/skills/ai-vision-roadmap/SKILL.md) for camera analysis, privacy constraints, and vision-driven automation planning.

The Zigbee2MQTT data directory and live Home Assistant state are deployment data, not sources for repository documentation. Preserve them separately when planning a migration or disaster-recovery procedure. Do not infer their current contents or availability from this repository.

## Dashboards

«Casa», the 3D floor-plan dashboard generated and released from homelab-infra (`floorplan/`), is the default dashboard. «Monitoring» ([ha/dashboards/monitoring.yaml](ha/dashboards/monitoring.yaml), administrators only) is a YAML dashboard of this repository; see [docs/monitoring.md](docs/monitoring.md). The former YAML dashboard «Principal» (`ha/ui-lovelace.yaml` and the `lovelace:` block of `ha/configuration.yaml`) was removed on 2026-12-22; to bring it back, restore both from the Git history and restart Home Assistant. The default dashboard is a live setting (Settings → Dashboards), set to «Casa» when «Principal» was removed; set it again on any rebuild.

Browser Mod is installed locally as a custom integration in `ha/custom_components/browser_mod/`, which is intentionally ignored by Git. Its camera popups were used only by «Principal», so no dashboard uses it now; it stays installed. Every custom integration and dashboard plugin, with its source and pinned version, is listed in [docs/custom-integrations.md](docs/custom-integrations.md). After installing or updating it, restart Home Assistant, add **Browser Mod** in **Settings → Devices & Services**, restart once more, and register the browser in its Browser Mod panel before testing camera popups. This runtime setup is not established by the tracked YAML alone.

Light shows (`script.light_show_start` / `light_show_stop` / `light_show_run`, chosen from the «Casa» dashboard) save the lights' state, run on the room's lights in order and put the state back. «Música» (`musica`) gives the colour lights the main colour of the album art playing on the speakers, once per track and one bulb every 2 s, through Color Extractor (a core integration added from the UI) and Home Assistant's own media proxy (the only allowed external URL, `http://127.0.0.1:8123/api/media_player_proxy/`); without album art the last colour stays, and 15 minutes with nothing playing puts the lights back. Outside shows the hallway stays white: when a show ends, lights that were off before it go white before switching off; «bienvenida» stays amber for 20 seconds and then turns white; «atardecer» turns white before switching off; and a hallway light that an automation (motion, the door, the button) switches on in a colour with no show running goes back to white (`hallway.white_on_switch_on`, `script.light_white`); a switch-on by a person from the app, voice or Apple Home is left as it is.

The hallway Tuya Bluetooth bulb is driven by this repository's own `tuya_beacon_p1` integration (tracked in `ha/custom_components/tuya_beacon_p1/`); see [docs/tuya-beacon-p1.md](docs/tuya-beacon-p1.md). All hallway bulbs, Zigbee and Bluetooth, are controlled together through the `Luz pasillo` light group in `ha/configuration.yaml`.

## Validation

The tracked [GitHub Actions workflow](.github/workflows/validate.yml) runs YAML linting, Docker Compose validation, the unit tests (`tuya_beacon_p1`, the local-media check and the energy-estimates and monitoring-dashboard contracts; `python -m unittest discover -s tests -t .`), and a Home Assistant configuration check. The Home Assistant check is blocking: syntax and configuration errors fail the job. Device-registry references may not resolve outside the live instance, so those automations log setup errors in CI without failing it; a passing check does not prove that device-linked automations work on the live system. Pull-request runs are path-filtered; the trigger paths in the workflow are the source of truth; pushes to `main` or `master` trigger the workflow.

Run the checks locally from the repository root:

On this host, run Docker commands as a user in the `docker` group with `docker context show` set to `default`.

```bash
pip install yamllint
yamllint -c .yamllint.yml \
  ha/configuration.yaml ha/packages/*.yaml ha/dashboards/*.yaml ha/automations.yaml ha/scripts.yaml \
  ha/scenes.yaml ha/secrets.yaml.example \
  docker-compose.yaml .yamllint.yml .github/workflows/*.yml .github/ISSUE_TEMPLATE/*.yml
python -m unittest discover -s tests -t .
docker compose config --quiet
```

Compose requires `ESPHOME_USERNAME` and `ESPHOME_PASSWORD` (from the untracked `.env`, or set to placeholders as CI does) for every command, so `docker compose config --quiet` fails without them. Always keep `--quiet`: plain `docker compose config` prints the ESPHome password, so do not share its output.

Before merging a change to an automation, replay it on the recorder history with Automation Backtest (listed in [docs/custom-integrations.md](docs/custom-integrations.md)) and attach what it shows: when it would have fired, and which condition stopped it. Read its result with the known limits in the Notes column of that file's source-review table.

For HA-specific validation, also use **Developer Tools → YAML → Check configuration** in the target Home Assistant instance before restarting or reloading a production system. That live check cannot be run from this documentation review.

## Clean Host Recovery and Operation

The supported recovery layout uses one checkout at `/opt/homeassistant`. Clone the
approved revision there, restore the ignored runtime directories and secret
material from approved encrypted backups, then validate and start Compose from
that same checkout. Do not use a separate source checkout or copy the Compose
file into a second runtime directory.

```bash
git clone https://github.com/destaben/homeassistant.git /opt/homeassistant
cd /opt/homeassistant
# Restore the approved private runtime material before continuing.
mkdir -m 700 ha/faceid_tmp  # cat detector scratch folder; allowlist_external_dirs requires it
pip install yamllint
yamllint -c .yamllint.yml \
  ha/configuration.yaml ha/packages/*.yaml ha/dashboards/*.yaml ha/automations.yaml ha/scripts.yaml \
  ha/scenes.yaml ha/secrets.yaml.example \
  docker-compose.yaml .yamllint.yml .github/workflows/*.yml .github/ISSUE_TEMPLATE/*.yml
docker compose config --quiet
docker compose pull
docker compose up -d
docker compose ps
```

Run these commands only on a replacement host after the recovery procedure has
verified the coordinator and network cutover. Never start a second Home
Assistant or Zigbee2MQTT instance against the production coordinator or Zigbee
network.

For a normal configuration update, review the change in the same checkout, run
the validation commands above, then use `docker compose pull` and `docker
compose up -d`. To use an earlier tracked configuration, check out the approved
Git revision in a clean worktree and repeat the validation and Compose commands.
Neither approach restores runtime data; use the recovery runbook when data must
be restored.

## Credentials and Recovery

- Keep credentials, MQTT password files, Zigbee network keys, and generated deployment state out of tracked files.
- Use Home Assistant `!secret` references and placeholder-only examples.
- The broker configuration disables anonymous access. Create its password file before starting the broker and configure clients with matching credentials; never put the passwords in this README or Compose file.
- Follow the [disaster-recovery runbook](docs/disaster-recovery.md) to back up and restore the untracked deployment data. This repository alone is not a complete recovery source.
- See [Wake-on-LAN for the laptops](docs/wake-on-lan.md) for the MAC lookup and per-device setup.
- See [Live progress on the lock screen](docs/live-progress.md) for the printer and vacuum Live Activities and their per-phone setup.
- See [Urgent alerts](docs/urgent-alerts.md) for the alerts that ring both phones at any hour (critical on iOS, alarm stream on Android).
- See [HTTPS proxy](docs/https-proxy.md) for `ha-proxy` (Caddy, LAN only), which camera two-way audio needs, and its setup (Cloudflare DNS token, DNS record, URLs on the phones).
- See [ICP re-arm](docs/icp-rearm.md) for re-arming the ICP after a trip. It runs on the router (manual, from Telegram); nothing in this repository's Home Assistant configuration takes part.
- See [Monitoring dashboard](docs/monitoring.md) for the host, network and container health, its alerts and how to extend it.
- See [Energy dashboard](docs/energy.md) for the energy integration, its sources and the billing rules behind the grid cost.

For current incidents, priorities, and feature requests, consult the [GitHub Issues](https://github.com/destaben/homeassistant/issues) page directly.
