# HTTPS proxy (camera two-way audio)

Browsers give a page the microphone only in a secure context, so talking through the cameras (Home Assistant's
two-way audio) needs Home Assistant opened over HTTPS. `ha-proxy` (Caddy, `ha-proxy/` and `docker-compose.yaml`) puts
HTTPS in front of it on the LAN:

- It listens on port 443 of the host (host network) and forwards to Home Assistant on `127.0.0.1:8123`. Port 8123
  keeps working over plain HTTP, so nothing that uses it today breaks.
- The certificate is a real Let's Encrypt one, obtained through a DNS-01 challenge on Cloudflare (the zone's DNS is
  there). No service is reachable from the Internet: no port forwarding, no Cloudflare proxy, no listener on port 80.
  What does become public: the name (in the Certificate Transparency logs, like every Let's Encrypt certificate) and,
  through the DNS record, the host's LAN address. Both are harmless outside the LAN.
- The name resolves through a public DNS-only `A` record to the host's LAN address, so it works at home and over the
  Cloudflare WARP access the same way. Outside the LAN or WARP the address leads nowhere.
- Home Assistant trusts `X-Forwarded-For` only from loopback (`http.trusted_proxies` in `ha/configuration.yaml`), so
  its logs and failed-login notifications show the phone's address, not the proxy's (IP bans are not enabled).

The name and the token are deployment data: they live in `ha-proxy/.env` on the host (untracked, mode 0600) and never
in this public repository.

## Setup

1. **Cloudflare API token**: My Profile → API Tokens → Create Token → «Edit zone DNS» template, permission
   *Zone · DNS · Edit*, zone resources limited to the one zone. Nothing else.
2. **DNS record**: in that zone, an `A` record for the chosen name pointing at the host's LAN address, **DNS only**
   (grey cloud; proxied would send traffic to Cloudflare and fail). Some resolvers drop public answers that point at
   a private address (DNS rebind protection: OpenWrt's dnsmasq does by default, AdGuard Home can). If the name does not
   resolve at home, add an exception for it on the resolver the phones use.
3. **`ha-proxy/.env`** on the host, mode 0600:

   ```sh
   HA_PROXY_DOMAIN=<name>
   CF_API_TOKEN=<token>
   ```

4. **Deploy**. The host's deployment directory is not a git checkout and may differ from this repository, so copy
   only what this needs:
   - copy `ha-proxy/` (the `Dockerfile` and `Caddyfile`) and add the `ha-proxy` service to the host's
     `docker-compose.yaml`; do not create `ha-proxy/data/` or `ha-proxy/config/` yourself: Caddy runs as root with
     every capability dropped, so it can only write directories root owns, which is what Docker creates on the first
     start;
   - add the `http:` block to the host's `ha/configuration.yaml` by hand (check it has no `http:` key already), then
     run `docker exec homeassistant python -m homeassistant --script check_config -c /config`;
   - start the proxy alone and restart Home Assistant for the `http:` block:

   ```sh
   docker compose build ha-proxy && docker compose up -d --no-deps ha-proxy
   docker compose restart homeassistant
   docker logs ha-proxy 2>&1 | grep -i -E 'certificate obtained|error'
   ```

   The first certificate takes about two minutes. Caddy's own DNS propagation check is off in the `Caddyfile`
   (`propagation_timeout -1`, a fixed 60 s delay instead): the router sends every LAN DNS query to its AdGuard, which
   caches the challenge record's absence, so the check timed out ("timed out waiting for record to fully propagate").

5. **Home Assistant**: Settings → System → Network → *Home Assistant URL*: set the **local** URL to `https://<name>`.
   Leave the Internet URL alone unless nothing uses it: the name only works on the LAN or WARP, and links built from
   the Internet URL (notification pictures, links sent out) would stop opening elsewhere.
6. **Phones** (Companion app → Settings → Companion app → server): internal and external URL `https://<name>`.
   Allow the microphone when the app asks the first time you talk.

## Two-way audio

- Both Tapo cameras use Tapo: Cameras Control's **Native WebRTC (experimental)** live view mode (Configure device →
  Live view mode), with the cloud password set: that is what makes the integration declare two-way audio.
- Turn on **Settings → System → Labs → Two-way audio** (a Home Assistant preview feature).
- Open the camera (its more-info dialog, or the camera card in a «Casa» room panel and then the picture) over
  `https://<name>` and use **Start talking**.

Away from home, the WebRTC video and the talk-back need UDP between the phone and the host; the router's cloudflared
runs with `--protocol http2`, which per Cloudflare does not carry UDP to private networks. Expect the live view and
talking to work at home and possibly not over WARP.

## Rollback

`docker compose stop ha-proxy` (port 8123 was never affected); set the URLs back to the plain address if they were
changed. Removing the `http:` block from `ha/configuration.yaml` is optional: with no proxy in front, it has no effect.
