# Zenarr alpha installation

Created by LeoLeandro · Built with Nova (ChatGPT)

The alpha is read-only. It collects C411 account statistics and reads qBittorrent category statistics. It does not discover or download torrents.

1. Clone the private repository.
2. Copy .env.example to .env and set a unique long ZENARR_PASSWORD, a fresh C411 profile API key and qBittorrent connection settings. Do not commit .env. Revoke any previously exposed key.
3. Ensure QB_URL is reachable from the container (use a NAS LAN address or shared Docker network; localhost inside a container is not the NAS).
4. Run docker compose up -d --build.
5. The default binding is 127.0.0.1:8095 for safety. Use an authenticated HTTPS reverse proxy or SSH tunnel to access it from another device. Do not expose HTTP Basic authentication directly to the internet.
6. Sign in as admin with ZENARR_PASSWORD.

The GitHub workflow builds AMD64 and ARM64 images after tests pass. Private GHCR images require registry authentication with appropriate package read access. Publication has not yet been verified.

Profile gains are account-wide, not attributable solely to Zenarr. No live API integration test has been performed.
