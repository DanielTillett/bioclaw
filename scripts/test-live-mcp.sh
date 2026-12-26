#!/bin/bash
# Feed only the test module to a disposable container. No host mounts or credentials.
set -eu
docker run --rm --init --pull=never -i --tmpfs /opt/drugbank-data:mode=1777 \
  --entrypoint bash "${1:-nanoclaw-agent-mcp:latest}" -ec '
    mkdir /tmp/check
    ln -s /app/node_modules /tmp/check/node_modules
    cat > /tmp/check/live.mjs
    node /tmp/check/live.mjs
    export NODE_OPTIONS=--import=/tmp/check/live.mjs
    timeout 15m /app/entrypoint.sh <<INPUT
{"prompt":"Check MCP registration","groupFolder":"integration","chatJid":"local","isMain":false}
INPUT
    test -f /tmp/check/complete
  ' < "$(dirname "$0")/test-live-mcp.mjs"
