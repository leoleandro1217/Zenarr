# Zenarr

Created by LeoLeandro · Built with Nova (ChatGPT)

Self-hosted C411 account statistics and authorized-content seed management dashboard for qBittorrent.

## Alpha quick start

Clone this repository on the NAS, copy .env.example to .env, set a unique admin password, a fresh C411 profile API key and qBittorrent credentials. Set QB_URL to a reachable NAS LAN address or shared Docker network address.

```sh
cp .env.example .env
# Edit .env locally before starting
docker compose up -d --build
docker compose logs -f zenarr
```

The default port is 8095, bound to localhost for security. Access via an SSH tunnel or an authenticated HTTPS reverse proxy. Sign in as admin with ZENARR_PASSWORD. Do not expose this service directly to the internet.

## Alpha acceptance checklist

- Dashboard shows account balance and level when C411 is configured.
- qBittorrent shows declared volume and completed torrents in Divers.
- Settings survive container restart.
- History accumulates every five minutes; 24-hour earnings need at least 24 hours of samples.
- Simulation accepts a JSON manifest of explicitly authorized content with user-supplied capacity and existing hashes. It does not initiate downloads.
- Default size 3–4 decimal GB, quota 10 TB, reserve 2 TB, concurrency 10, interval 15 minutes; XXX and Nulled excluded; no seed/leecher threshold; distinct hashes only; freeleech ignore/prefer/only.

## Current limitations

Read-only alpha. Torznab discovery, live disk capacity, automated additions, browser-based credentials and official image logo are not implemented. Settings related to scheduling and downloads are simulation parameters only. C411 gains are account-wide. No live integration test performed.

GitHub Actions is configured to run unit tests and publish AMD64/ARM64 images to GHCR after passing tests. Build publication must be verified before relying on image tags. Local build is the fallback.

See docs/installation.md for details. Never commit credentials; revoke any previously exposed key.
