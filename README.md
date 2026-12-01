# Zenarr

Self-hosted ZEN statistics and authorized-content seed management dashboard for qBittorrent.

## Planned architecture

Python/FastAPI, React/TypeScript, SQLite, Docker Compose, GHCR (amd64/arm64). Web port 8095.

## Requirements

- C411 profile API read-only statistics, historical totalEarned and balance; poll every 60 seconds, persist every 5 minutes.
- qBittorrent category Divers; never delete existing torrents.
- Explicit allowlist of authorized content; reject unknown authorization. Exclude XXX and Nulled by default.
- Configurable size 3–4 decimal GB, storage quota 10 TB, free space reserve 2 TB, concurrent downloads 10, interval 15 minutes. No seeder/leecher threshold. Distinct infohashes only.
- Freeleech modes: ignore, prefer (default), only. Never spend free download tokens.
- Dry run enabled by default; pause new additions without interrupting seeding.
- No credentials in Git; local secrets only. Rotate any previously exposed key.

## Status

Project specification only. C411 Torznab response schema, pagination, individual freeleech metadata and authorization evidence remain to be verified before enabling integration. No live downloads have been tested.
