# Wake-on-LAN for the laptops

Home Assistant sends a magic packet through the `wake_on_lan` switches (`MacBook Neo WoL`, `ASUS PC`) defined in
[ha/configuration.yaml](../ha/configuration.yaml). The container uses host networking, so the
broadcast reaches the LAN directly. Targets must be on the same subnet and connected by
Ethernet and mains power. Wake works from sleep only, not from a full shutdown.

Real values go in the untracked `ha/secrets.yaml`; see
[ha/secrets.yaml.example](../ha/secrets.yaml.example) for the key names.

## Get the MAC address (Ethernet interface only, not Wi-Fi)

- **macOS (Air, Neo):** plug in the Ethernet adapter, then run `networksetup -listallhardwareports`
  and use the `Ethernet Address` of the adapter's port. Or: System Settings → Network → the
  Ethernet adapter → Details → Hardware.

Also reserve a fixed IP for each MAC in the router (DHCP reservation); it is used for the ping state.

## Per-device setup

### macOS (Apple Silicon)
1. System Settings → Battery → Options → enable **Wake for network access** (power adapter).
2. `sudo pmset -a womp 1`, then confirm with `pmset -g | grep womp`.
3. Keep the Mac on its charger, Ethernet attached, and let it sleep with the lid closed.

Limitation: a sleeping Mac may still answer ping through the network sleep proxy, so the ping-based
state can read "on" while asleep. Verify behaviour per device.

### ASUS laptop (`switch.asus_pc`)
The "ASUS PC" switch wakes the laptop's built-in NIC with a magic packet and turns it off with
`shell_command.asus_power`, which suspends it over SSH. The command (key path, user, address) lives in
the `asus_power_cmd` secret: a restricted key in `/config/ssh` whose forced command on the ASUS only
allows suspend or power-off. Its BIOS has no wake from power-off, so the command suspends. The ping
state lags up to one poll, so a tap during a reboot can fail. Keys: `wol_asus_mac`, `wol_asus_host`,
`asus_power_cmd`.

## Rollout state
Two switches are active: `ASUS PC` (see above) and `MacBook Neo WoL`. The Neo and the Air currently share one USB-LAN
adapter, so the switch targets the adapter's MAC and its reserved IP (`.60`) and wakes whichever Mac has
the adapter plugged in. The Air switch stays commented out in `ha/configuration.yaml`: uncomment it
after the Air gets its own adapter and its `wol_macbook_air_*` keys are in `ha/secrets.yaml` (an
undefined `!secret` makes the whole configuration invalid). Give each adapter a DHCP reservation in the
router so the ping state stays valid. A new reservation takes effect only after the Mac renews its DHCP
lease or the cable is replugged; until then the ping state points at the wrong IP and reads off/unavailable.

## Validation
After filling `ha/secrets.yaml`, run Developer Tools → YAML → Check configuration, restart Home
Assistant, then call `switch.turn_on` on each WoL entity while that laptop is asleep.
