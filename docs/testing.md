# Test BioClaw

Choose a check that matches the question you want to answer. Run the commands from the BioClaw checkout unless a step names another directory.

## Check local changes

Use Node.js 26 or later. The suite checks also use Python. See the [server directory](servers.md) for the checkouts and build commands that each suite requires.

```sh
npm ci
npm run lint
npm run typecheck
npm run format:check
npm run build
npm test
(cd container/agent-runner && npm ci && npm run build && npm test)
```

For a single suite, run the corresponding [offline check](servers.md#choose-a-suite). For example, `npm run test:literature` needs all four literature checkouts. The tests look for sibling directories. If you use another layout, export the relevant path variables in your shell. See [Drug and regulatory setup](drug-regulatory.md) for the included FDA copy and synthetic DrugBank tests.

## Check a complete Docker image

Build the [bundled image](servers.md#build-the-bundled-image) with all 40 external servers. The tests start the real container entrypoint and MCP processes. They replace the model call and do not use messaging channels, host credentials or licensed data. Public requests can count towards provider limits.

| Command | What the check covers |
| --- | --- |
| `npm run test:live-mcp` | One request per server. Start here to check registration, permissions and access. |
| `npm run test:live-tools` | One request per advertised tool. Each tool with several methods contributes one example. |
| `npm run test:live-methods` | All 491 operations. The runner checks 158 single-operation tools and 333 methods across 31 other tools. |

Each command uses `nanoclaw-agent-mcp:latest` by default. To select another local image, append its name after `--`.

```sh
npm run test:live-methods -- nanoclaw-agent-mcp:my-tag
```

The method check also reads test fixtures from `depmap-mcp-server`, `hmdb-mcp-server`, `sec-mcp`, `financials-mcp` and `eu-filings-mcp-server`. Keep them beside BioClaw or set `MCP_REPO_ROOT` to their common parent directory.

The live checks allow up to 300 seconds for each USPTO Public Search query or document lookup, covering both session setup and retrieval. The runner allows 120 seconds for USPTO PDF downloads, all EMA, CDC and PubChem operations, and EU Filings country, company filings, entity and validation lookups. The runner waits 2.5 seconds between PubChem checks. Avoid running several copies together because they share the provider’s usage limits.

## Interpret the results

The first phase runs 92 checks with networking disabled. These cover licensed data, restricted providers, credentials, fixed filing totals and unavailable ESG data. The second phase runs 399 checks without fixtures, including local calculations and live public requests. Some test cases deliberately expect no matches.

| Result | What to do |
| --- | --- |
| `PASS` | The response met the checks for that example. Verify source dates, units and coverage before using the data. |
| `SYNTHETIC` | The code passed with a fixture. Read the reason on the same line. This result does not establish live access. |
| `BLOCKED` | The provider denied the request or required verification. Check access with the provider. |
| `UNCONFIGURED` | The operation requires credentials or project settings. Review the server guide before enabling it. |
| `FAIL` | Check the server, tool and method on the line. Compare the inputs with `tools/list` and inspect the provider error. |

Exit code `0` means the selected checks passed. Code `2` means at least one check was blocked or unconfigured and the rest passed. Code `1` indicates a test failure. Code `124` indicates that the 45-minute container timeout expired. A missing server, duplicate case or method without a matching check fails the inventory check.

If you see HTTP 429, pause requests. If DNS or a connection fails, check the network from the container before repeating the run. Keep the failed result alongside the retry so that you can distinguish intermittent access from a consistent application error.
