# ICP Re-arm

This record covers re-arming the ICP (power-control switch) through the distributor's private web area after a trip,
instead of doing it at the panel. **Status (2026-12-22): implemented on the router, manual only.** Nothing in this
repository's Home Assistant configuration takes part, because Home Assistant is powered off by the same trip.

## How it works

- **Where:** the router, which stays up during a cut together with the ONT and the access point (battery-backed).
  The tooling lives in the private infrastructure repository (`router/power-watch` and `router/edist-rearm`), not
  here: it handles distributor account access and an unofficial, pinned third-party client
  ([`trocotronic/edistribucion`](https://github.com/trocotronic/edistribucion)).
- **Detection:** `power-watch` runs every minute on the router. When several mains-only hosts on the LAN stop answering
  while the access point still does, it reports the cut on Telegram, then the return of power with its duration, and
  whether Home Assistant came back.
- **Re-arm (manual):** during a cut the owner sends `/rearmar` to the owner-only Telegram chat. The router reads the
  meter once («Consultar mi contador», field `estadoICP`) and re-arms only if the ICP is reported as tripped. A value
  it does not know is shown in the reply and needs `/rearmar forzar`.
- **Credentials:** a mode `0600` env file on the router, filled in by the owner. Never in this repository,
  `ha/secrets.yaml` or Compose.

## Safety rules (enforced by the tooling)

- Never poll the distributor. It is contacted only on the owner's command: one meter reading, then, only if the ICP
  tripped, the re-arm and one more reading to check it.
- 15 minute cooldown and at most 3 attempts per day, checked under a lock before any login; an unreadable attempts
  record blocks re-arming.
- Commands older than 10 minutes, or from the future, are ignored, and a command never runs twice.
- A trip caused by an overload or an installation fault may not be reconnectable, and repeated re-arming into a fault
  can be dangerous: a refused or failed re-arm is reported and nothing retries on its own.
- The unofficial API can change without notice: an unexpected response is a failure, never a success.
- Credentials, session tokens and response bodies are never logged (the client's own logging, which includes the
  login, is disabled).

## Pending

- [x] A status query from the router logs in and reads the ICP state (2026-12-22: normal state is `Abierto`).
- [ ] Breaker drill: power-watch alerts, `/rearmar` answered by the router while the home server is down.
- [ ] The value reported when the ICP has really tripped (unknown until a real trip; until then `/rearmar forzar`).
- [ ] Automatic re-arm, only after the manual path has proved reliable.
