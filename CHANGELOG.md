# Changelog

## BioClaw • 26 Dec 2026

- The [server directory](docs/servers.md) covers 41 MCP servers across 13 suites. Both images include FDA. The other servers require local builds or a configured bundled image.
- The [integration checks](docs/testing.md) distinguish 189 tools from 491 operations. Each result identifies whether the check used a fixture.
- The EU Filings server retries temporary failures on company and country filing lists. Rebuild your server or bundled image to use the change.
- This fork includes WhatsApp. The channel change below describes the upstream NanoClaw release.

## Upstream history

## [1.2.0](https://github.com/qwibitai/nanoclaw/compare/v1.1.6...v1.2.0)

[BREAKING] WhatsApp removed from core, now a skill. Run `/add-whatsapp` to re-add (existing auth/groups preserved).
- **fix:** Prevent scheduled tasks from executing twice when container runtime exceeds poll interval (#138, #669)
