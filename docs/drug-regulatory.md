# Set up drug and regulatory servers

Use Node.js 26 and Python 3.11 or later. Run `npm ci` in BioClaw and in each server checkout. Run `npm run build` in each TypeScript server and EMA. For DrugBank, use `npm run build:code` to build the server without importing licensed data.

## Included FDA server

Both images compile the [included FDA source](../container/fda-mcp). It matches the [standalone FDA server](https://github.com/DanielTillett/fda-mcp) at the time of this update. The server uses Node’s SQLite module and its own Zod 3 installation. Its writable cache is in `/tmp/fda-mcp-server/data`. The first Orange Book or Purple Book query may need network access.

Leave `FDA_MCP_SERVER_PATH` unset to use the included server. A host build takes priority over a staged build, which takes priority over the included copy. Check that an override uses compatible dependencies. When updating the snapshot, compare tracked files in both repositories. Keep installed packages and runtime data out of Git.

## External servers

Use absolute checkout paths in BioClaw’s `.env`. The bundled image stages configured builds at build time. The standard image mounts them at run time.

| Variable | Checkout |
| --- | --- |
| EMA_MCP_SERVER_PATH | ema-mcp |
| DRUGBANK_MCP_SERVER_PATH | drugbank-mcp-server |
| CHEMBL_MCP_SERVER_PATH | chembl-mcp |
| PUBCHEM_MCP_SERVER_PATH | pubchem-mcp |
| OPENTARGETS_MCP_SERVER_PATH | opentargets-mcp |
| CTGOV_MCP_SERVER_PATH | ct-gov-mcp |

## DrugBank data

Set `DRUGBANK_DATA_PATH` to the directory containing a closed, checkpointed `drugbank.db`. A mounted server can also supply it under `data/`. The entrypoint copies a private snapshot to temporary storage. Allow enough space for this copy. If you explicitly configure a directory without `drugbank.db`, the host reports a configuration error. If no usable snapshot is available at container startup, the entrypoint skips DrugBank. Close the database writer and finish the checkpoint before trying again. Licensed data stays out of the image.

## Local checks

From the BioClaw checkout, with the six external builds in sibling directories as named above, run

```sh
npm ci
(cd container/agent-runner && npm ci && npm run build)
(cd container/fda-mcp && npm ci && npm run build && npm run lint && npm test)
npm run typecheck
npm test
npm run test:drug-regulatory
```

Export the path variables if the checkouts are elsewhere. The suite uses a temporary DrugBank database and controlled responses for external APIs. For live provider checks, use the [testing guide](testing.md). See the [server directory](servers.md) for other suites.
