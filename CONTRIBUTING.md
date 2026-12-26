# Contribute to BioClaw

Use a source change for a bug fix, security fix or simplification. Propose new capabilities as optional skills so that each installation can select the features that it needs.

## Submit a fix

1. Describe the behaviour that you observed and the result that you expected. Use public or synthetic inputs.
2. Add a regression test. If the change affects an MCP server, check the standalone server and its [BioClaw suite](docs/servers.md#choose-a-suite).
3. Run the relevant [development checks](docs/testing.md). In the pull request, list the checks that you ran and any provider restrictions that prevented live verification.

## Submit a skill

Write the instructions in `.claude/skills/`. Use the [Telegram skill](.claude/skills/add-telegram/SKILL.md) as an example. A skill contribution should contain the instructions that Claude Code follows to add the feature. Keep changes to the host source out of the skill pull request.

Test the skill on a fresh checkout. Describe the setup steps and how to verify the result.

## Update a guide

Check commands against the package scripts and tool names against `tools/list`. Keep public examples free of credentials, message histories and unpublished material. Update the English and Chinese setup guides together when installation changes.
