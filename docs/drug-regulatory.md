# Drug and Regulatory setup

Use Node.js 26 and Python 3.11 or later. Run `npm ci` in BioClaw and in each server checkout. Run `npm run build` in each TypeScript server and EMA. For DrugBank, use `npm run build:code` to build the server without importing licensed data.

## Included FDA server

Both container images build the [FDA source](../container/fda-mcp) from [DanielTillett/fda-mcp at ddba736](https://github.com/DanielTillett/fda-mcp/tree/ddba736315af1c393e1a4a1604965bcbcc2d024e). The included copy retains the upstream licence and lockfile. Local changes cover TypeScript types, validation, MCP registration and regression tests. The lint command checks nested source directories and treats warnings as failures. It uses its own Zod 3 installation and Node's SQLite module. The cache lives in the writable container directory `/tmp/fda-mcp-server/data`. Initial Orange Book and Purple Book lookups may need network access.

Leave `FDA_MCP_SERVER_PATH` empty for the included server. A host build at that path takes priority, followed by an explicitly staged FDA build. Overrides must be compatible with the included FDA dependencies. To refresh the snapshot, compare the tracked upstream files with the included tree, preserve the local fixes and update the source revision here. Keep runtime data and installed packages outside version control.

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

For DrugBank, set `DRUGBANK_DATA_PATH` to the directory containing a closed, checkpointed `drugbank.db`. A mounted server can also supply it under `data/`. The entrypoint copies a private snapshot to temporary storage. Allow enough space for this copy. If the database is missing or has pending writes, the container skips DrugBank and continues with the other servers. Licensed data stays out of the image.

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

Export the path variables if the checkouts are elsewhere. The suite uses a temporary DrugBank database and controlled responses for external APIs. The commercial smoke script also requires servers outside this suite.
