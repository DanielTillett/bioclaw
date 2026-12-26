<p align="center"><img src="assets/bioclaw-logo.png" width="320" alt="BioClaw"></p>

# BioClaw

Use BioClaw to search research databases, compare public records and schedule reports from a chat. A Node.js service receives messages and starts a container for each agent session. The agent uses the Model Context Protocol (MCP) to call the servers that you configure.

[中文说明](README_zh.md) · [Documentation](docs/README.md) · [Server directory](docs/servers.md) · [Troubleshooting](docs/DEBUG_CHECKLIST.md)

**Start with FDA.** Both images include the FDA server. You can add up to 40 other servers. The full configuration provides 189 MCP tools and 491 operations across 13 suites. The [189 agent skills](docs/skills.md) provide instructions for tasks such as reviewing papers and drafting reports.

## Set up BioClaw

Use macOS or Linux with Node.js 26 or later, Docker and Claude Code. Start Docker before you run setup. For Apple Container, see the [macOS notes](docs/APPLE-CONTAINER-NETWORKING.md).

```sh
git clone https://github.com/DanielTillett/bioclaw.git
cd bioclaw
claude
```

1. In Claude Code, run `/setup`. Choose the model credentials and messaging channel that you want to use.
2. Register a private chat as your main group. This group can manage other groups and scheduled tasks. [Review the permissions](docs/SECURITY.md) before you add anyone else.
3. From the checkout, run `npm run setup -- --step verify`. If verification fails, check `logs/setup.log` and the [diagnostic guide](docs/DEBUG_CHECKLIST.md).

WhatsApp support is included. Link BioClaw as a device during setup, even if you already use WhatsApp Desktop. To add another channel, use `/add-telegram`, `/add-slack`, `/add-discord` or `/add-gmail`.

## Try your first request

In the chat that you registered, ask **“@Andy, find the FDA approval history for aspirin and include the source.”** A real request can use model credits and send the search terms to the provider. Use public examples while testing.

The default name is `Andy`. If you set `ASSISTANT_NAME`, use that name after `@`. The main group and groups with `requiresTrigger` set to `false` do not require a mention.

## Choose a setup

| What you want to do | Where to start |
| --- | --- |
| Add one database | [Build and connect a server](docs/servers.md#add-one-server) |
| Build a portable image | [Bundle the configured servers](docs/servers.md#build-the-bundled-image) |
| See what each tool does | [Browse the 41 server guides](docs/servers.md#choose-a-suite) or download [the searchable HTML directory](docs/index.html) and open it locally |
| Check a server or the whole installation | [Choose a test and interpret the results](docs/testing.md) |
| Change the service or add a skill | [Read the architecture guide](docs/SPEC.md) and [contribution guide](CONTRIBUTING.md) |

## Project history and licence

BioClaw is a fork of [NanoClaw](https://github.com/qwibitai/nanoclaw). Some service names, image names and configuration paths still use `nanoclaw`. See the [change history](CHANGELOG.md), [contributors](CONTRIBUTORS.md) and [MIT licence](LICENSE). Data providers set their own terms for access and reuse.
