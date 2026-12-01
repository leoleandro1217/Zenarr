# Zenarr

Created by LeoLeandro and Nova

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

## Known issues

### C411 connection failure — DNS resolution on Freebox / UGREEN UGOS

If Zenarr reports a C411 connection error while qBittorrent and other Internet services work, check DNS resolution on the NAS:

```sh
nslookup c411.org
cat /etc/resolv.conf
```

On the tested Freebox and UGREEN UGOS installation, the router's own DNS address (192.168.1.254 by default on that network) was included in the original network configuration. Queries for C411 through that resolver returned loopback addresses (127.0.0.1 and ::1), causing TCP port 443 connection failures before API authentication.

A browser on another device may behave differently because it uses a different resolver or DNS cache.

Check the router and UGOS DNS settings, including DHCP-provided and manually configured DNS servers, and determine whether the loopback response is caused by an intentional filtering policy or a configuration error. Remove obsolete or unintended DNS entries using the official administration interface where appropriate and permitted. In the reported installation, renewing the DHCP lease alone did not refresh all UGOS resolver settings; a clean NAS restart was needed to apply the updated network configuration.

After any authorized network configuration changes, check DNS resolution again and retest the C411 connection in Zenarr. Do not edit the automatically generated /etc/resolv.conf directly. This observation is specific to the tested installation; it does not establish that every Freebox or UGOS system behaves identically.
