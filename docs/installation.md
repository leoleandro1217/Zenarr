# Zenarr alpha installation

Created by LeoLeandro · Built with Nova (ChatGPT)

Read-only alpha: profile statistics, qBittorrent statistics and manual manifest simulation. No automatic torrent discovery or downloads.

Clone the repository, copy .env.example to .env and set a unique long ZENARR_PASSWORD. Leave connection variables blank if configuring them through the browser.

Run docker compose up -d --build.

Default port 8095 is bound to localhost. From a workstation use an SSH tunnel: ssh -L 8095:127.0.0.1:8095 USER@NAS_IP and open http://localhost:8095. Alternatively use a trusted HTTPS reverse proxy. Do not expose HTTP Basic authentication directly to the internet.

Sign in as admin with ZENARR_PASSWORD. Open Connexions, enter a fresh C411 key and the qBittorrent URL, username and password. Save, then test each connection. The C411 test checks profile access only. The dashboard polls the profile every minute. Use a reachable LAN address or shared Docker network for qBittorrent.

Secrets are stored in /config/connections.json with mode 0600, not encrypted at rest. Protect the volume and backups. Never commit secrets; revoke previously exposed keys.

The installation wizard, logo asset, Torznab discovery and automated downloads remain unimplemented. GitHub Actions publication and live API connectivity have not been verified. Local build is the fallback.
