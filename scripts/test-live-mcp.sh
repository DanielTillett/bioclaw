#!/bin/bash
# Disposable containers. No host mounts, production credentials or licensed data.
set -euo pipefail
export COPYFILE_DISABLE=1
scripts=$(cd "$(dirname "$0")" && pwd)
image=${1:-nanoclaw-agent-mcp:latest}
run_checks() {
  local phase=$1
  local -a network=()
  if [[ "$phase" == offline ]]; then network=(--network none); fi
  shift
  tar -C "$scripts" -cf - test-live-mcp.mjs live-tool-cases.mjs live-method-cases.mjs live-drugbank.sql "$@" | \
  docker run -e "MCP_METHOD_PHASE=$phase" ${network[@]+"${network[@]}"} \
    -e "CHECK_ALL_TOOLS=${CHECK_ALL_TOOLS:-0}" --rm --init --pull=never -i --tmpfs /opt/drugbank-data:mode=1777 \
  --entrypoint bash "$image" -ec '
    mkdir /tmp/check
    ln -s /app/node_modules /tmp/check/node_modules
    tar -xf - -C /tmp/check
    if [[ "$MCP_METHOD_PHASE" == offline ]]; then
      ln -s /opt/mcp-deps/node_modules /tmp/check/mcp-fixtures/node_modules
    fi
    node /tmp/check/test-live-mcp.mjs
    export NODE_OPTIONS=--import=/tmp/check/test-live-mcp.mjs
    timeout 45m /app/entrypoint.sh <<INPUT
{"prompt":"Check MCP registration","groupFolder":"integration","chatJid":"local","isMain":false}
INPUT
    test -f /tmp/check/complete
  '
}

if [[ ${CHECK_ALL_METHODS:-0} == 1 ]]; then
  fixtures=$(mktemp -d)
  trap 'rm -rf "$fixtures"' EXIT
  mkdir "$fixtures/mcp-fixtures"
  root=${MCP_REPO_ROOT:-"$scripts/../.."}
  cp "$root/depmap-mcp-server/fixtures/api.js" "$fixtures/mcp-fixtures/depmap.mjs"
  cp "$root/hmdb-mcp-server/fixtures/api.js" "$fixtures/mcp-fixtures/hmdb.mjs"
  cp "$root/sec-mcp/fixtures/api.js" "$fixtures/mcp-fixtures/sec.cjs"
  cp "$root/financials-mcp/fixtures/api.js" "$fixtures/mcp-fixtures/financials.cjs"
  cp "$root/eu-filings-mcp-server/fixtures/api.js" "$fixtures/mcp-fixtures/eu_filings.cjs"
  cp "$scripts"/mcp-fixtures/{cosmic.mjs,uk.cjs,sitecustomize.py} "$fixtures/mcp-fixtures/"
  status=0
  run_checks offline -C "$fixtures" mcp-fixtures || status=$?
  run_checks online || { code=$?; if [[ $status == 0 ]]; then status=$code; fi; }
  exit "$status"
else
  run_checks ""
fi
