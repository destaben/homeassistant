# Monitoring dashboard

Health of bmax, the router, the printer Pi, the internet connection and the containers, with a push when something is
wrong. It replaced Grafana on 2026-12-26. Prometheus still collects the metrics; it runs from homelab-infra
(`docs/MONITORING.md` there).

```text
Prometheus (homelab-infra)                       Home Assistant (this repository)
  ha:* recording rules  --.
  alert rules (ALERTS)  --'--> rest, 1 query/min --> sensor.monitor_* --> dashboard /monitoring-casa
                                                 --> sensor.monitor_alertas --> monitoring.alert --> iPhone
```

| File | Holds |
|---|---|
| [ha/packages/monitoring.yaml](../ha/packages/monitoring.yaml) | The query, the sensors, the dashboard registration, the recorder exclusion and the `monitoring.alert` automation |
| [ha/dashboards/monitoring.yaml](../ha/dashboards/monitoring.yaml) | The dashboard (core cards only, administrators only) |
| [ha/custom_templates/monitoring.jinja](../ha/custom_templates/monitoring.jinja) | Macros: pick a series, list the firing alerts, the Spanish text of each alert |

## Behaviour

- A series missing from the answer makes its sensor unavailable, never 0. The printer Pi is often off, so its sensors
  are often unavailable while `binary_sensor.monitor_pi` is off.
- `sensor.monitor_datos` holds the list of series of the answer in its `result` attribute for the two lists on the dashboard. It is
  excluded from the recorder.
- History: 7 days of detail (recorder) and hourly statistics after that. Prometheus keeps 30 days at
  `http://<bmax>:9090`.

## Notifications

`monitoring.alert` sends a normal notification to David's iPhone when an alert starts and when it clears.

- `severity: info` alerts (`PiDown`) only show on the dashboard.
- "Monitorización sin datos" is sent after 10 minutes without an answer from Prometheus, and again at 09:00 while it lasts.
- `sensor.monitor_alertas` keeps the active alerts in its `activas` attribute, also while Prometheus does not answer and
  across restarts, so the 04:00 reboot neither repeats nor clears them. An alert counts as cleared only when it is
  neither firing nor pending and its target has been scraped steadily for 2 minutes (`ha:up_settled`). Switching the
  Pi off with an alert active therefore sends no "Resuelto"; it is sent once the Pi is back and really fine.
- Each container, each mount point and each kind of suspect account of the game is its own alert.
- On the very first start there is no earlier list, so alerts already active then only show on the dashboard.
- With the internet down the push cannot leave the house, so `WanSessionDown` is normally seen only on the
  dashboard. With bmax or Home Assistant down there are no notifications at all.

## Changing it

- New metric: add an `ha:*` rule in homelab-infra (`monitoring/recording.yml`), run `docker restart prometheus` on bmax
  after the pull (a deploy alone does not load a changed rule file), then add the sensor here.
- New alert: add it in homelab-infra (`monitoring/alerts.yml`), restart Prometheus the same way, and add its Spanish text in `alert_text`. Without a text it
  shows the Prometheus name.
- Apply: a dashboard change needs only **Refresh** in its three dots menu; macros, `homeassistant.reload_custom_templates`;
  sensors, `rest.reload` and `template.reload`; the automation, `automation.reload`. The first installation needs a restart.
