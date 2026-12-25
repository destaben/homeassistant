# Energy Dashboard

The Energy dashboard needs the `energy` integration. This configuration does not use `default_config`, so
[configuration.yaml](../ha/configuration.yaml) loads it explicitly with `energy:`. Without that line the dashboard
and its `energy/*` WebSocket commands do not exist, even if `.storage/energy` holds preferences.

## Sources

| Part | Statistic | Origin |
|---|---|---|
| Grid consumption | `edata:<scups>_consumption` | e-data custom integration (Datadis), hourly, one to two days behind |
| Grid cost | `edata:<scups>_cost` | e-data billing (options flow), from the chosen start date, but in PVPC mode never earlier than the 28-day PVPC window allows |
| Individual devices | the `*_energy` sensors of the metered smart plugs | Meross LAN and MQTT plugs |
| Estimated devices | `sensor.energia_*` from [ha/packages/energy_estimates.yaml](../ha/packages/energy_estimates.yaml) | power templates integrated to kWh (see below) |

`<scups>` is the short supply id e-data shows as the config entry title.

## Why the cost comes from e-data

Datadis data reaches Home Assistant as external statistics, not as a sensor entity. Home Assistant only builds its
own cost sensor (from an "entity with the current price" or a fixed price) for grid sources that are entities, so a
price entity on an external statistic is ignored. The cost therefore has to be a statistic too: e-data computes it
hour by hour from the billing rules and imports it as `edata:<scups>_cost`, which is set as the grid source's
"entity tracking the total costs".

## Billing rules

Set in Settings → Devices & services → e-data → Configure. In PVPC mode e-data ignores the formula fields and uses
fixed formulas (energy: `electricity_tax * iva_tax * pvpc_price * kWh`; power:
`electricity_tax * iva_tax * (p1_kw * (p1_kw_year_eur + market_kw_year_eur) + p2_kw * p2_kw_year_eur) / 365 / 24`;
others: `iva_tax * meter_month_eur / 30 / 24`). PVPC prices are only fetched for the last 28 days and older ones are
never backfilled, so costs can only go back about 28 days before e-data fetches the prices (roughly when billing is
set up or the options flow is re-run), whatever start date is chosen. Hours without a PVPC price get no cost record
(the cost statistic then has a gap for those hours).

For a market-indexed ("price at cost") contract, PVPC is used as the hourly shape and scaled to the supplier's
invoice with the fields alone:

- Calibration factor `F` = the invoice's energy term divided by the PVPC cost of the same hours, both **before
  taxes** (no electricity tax, no IVA on either side): `F = invoice energy (€, pre-tax) / Σ(pvpc_price × kWh)`.
  e-data only keeps about 28 days of prices, so for an older invoice period fetch that period's PVPC prices from
  REE (e-data's own `REDataConnector` accepts past ranges) instead of reading them from e-data's database.
- `electricity_tax` = electricity tax factor × `F`.
- `p1_kw_year_eur`, `p2_kw_year_eur`, `market_kw_year_eur` = the invoice's power prices and power margin as
  €/kW·year, each divided by `F`, because the power formula multiplies all three by `electricity_tax`. With no
  separate margin on the invoice, `market_kw_year_eur` = 0.
- `meter_month_eur` = `meter rental per month + (supplier fee + social bonus contribution per month) × electricity
  tax factor`. The rental is taken as is (it pays only IVA); the fees pay the electricity tax too, and the others
  formula applies only `iva_tax`.

The calibration drifts month to month; recompute it from each new invoice and re-run the options flow with the new
values (it asks for the date to recompute from; hours older than about 28 days cannot be priced). The actual figures live in the private vault, not here.

## Estimated devices

Devices without a meter are added as estimates, so that the dashboard's untracked consumption only holds what is
really unknown (cooking, washing, anything not listed). The package
[ha/packages/energy_estimates.yaml](../ha/packages/energy_estimates.yaml) has, per device, a power template in W
and an `integration` sensor that turns it into kWh; the kWh sensors are the dashboard's individual devices. The
package is loaded by `homeassistant: packages: !include_dir_named packages` in configuration.yaml.

- **Measured:** the Bluetti EL30V2 power station reports its AC input and output over Bluetooth. The readings carry
  impossible spikes. Output: a reading of 100 W or more keeps the last good value (only the network and the purifier
  hang off the station; anything else plugged into it would be undercounted). Input: a reading that exceeds the
  output by more than 40 W while the battery is full, or any reading of 400 W or more, is replaced by output + 12 W
  (the station's typical own loss), so a recharge faster than 400 W is undercounted; an unavailable input keeps the
  last value, and an unknown charge level counts as not full.
- **From Home Assistant state:** TV and projector (Android TV remote on/off), speakers (playing or idle), purifier
  (off, Sleep, fan percentage), vacuum base (drying, washing, charging, idle), the laptop and its dock (the
  wake-on-LAN switch), lights (on/off and brightness) and the desk display backlight.
- **Constant:** fridge, mini PC, powerline adapters, cameras, printer host, console rest mode, network printer,
  small smart devices and kitchen/charger standby.

Every template returns a number even when its source is unavailable, so the integration keeps counting: the
state-based and constant estimates fall back to the device's idle value, and the two Bluetti templates to their last
value (input: output + 12 W before the first reading). `method: left` matches step-shaped sources and `max_sub_interval` keeps a constant
source counting, since a template with a fixed value never changes state. The values are estimates (about ±20 %).

In the dashboard, the purifier and network estimates are set as included in the Bluetti input (*upstream device*),
so the Bluetti's remaining share is its own conversion and charging loss.

### Calibrating

The grid data arrives one to two days late, so judge the estimates on complete days only. Between about 01:00 and
06:00 nothing but standby runs: over a week, compare the sum of the estimated devices with the grid consumption in
those hours and adjust the constant values (the fridge first, as it is the largest). When a device gets a real meter,
replace its template with the meter's sensor and move the dashboard entry to the meter's energy sensor.
