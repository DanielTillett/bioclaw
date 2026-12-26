#!/bin/bash
# Feed only the test module to a disposable container. No host mounts or credentials.
set -euo pipefail
COPYFILE_DISABLE=1 tar -C "$(dirname "$0")" -cf - test-live-mcp.mjs live-tool-cases.mjs | \
docker run -e "CHECK_ALL_TOOLS=${CHECK_ALL_TOOLS:-0}" --rm --init --pull=never -i --tmpfs /opt/drugbank-data:mode=1777 \
  --entrypoint bash "${1:-nanoclaw-agent-mcp:latest}" -ec '
    mkdir /tmp/check
    ln -s /app/node_modules /tmp/check/node_modules
    tar -xf - -C /tmp/check
    node /tmp/check/test-live-mcp.mjs
    export NODE_OPTIONS=--import=/tmp/check/test-live-mcp.mjs
    timeout 45m /app/entrypoint.sh <<INPUT
{"prompt":"Check MCP registration","groupFolder":"integration","chatJid":"local","isMain":false}
INPUT
    test -f /tmp/check/complete
  '
