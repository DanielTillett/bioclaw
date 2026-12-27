#!/bin/bash
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")"
mkdir -p logs
exec 3>>logs/setup.log

bootstrap_log() {
  printf '[%s] [bootstrap] %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*" >&3
}

platform=unknown
wsl=false
root=false
tools=false
if (( EUID == 0 )); then root=true; fi
case "$(uname -s)" in
  Darwin*)
    platform=macos
    if xcode-select -p &>/dev/null; then tools=true; fi
    ;;
  Linux*)
    platform=linux
    if grep -Eqi 'microsoft|wsl' /proc/version 2>/dev/null; then wsl=true; fi
    if command -v gcc &>/dev/null && command -v make &>/dev/null; then tools=true; fi
    ;;
esac

node_path=$(command -v node || echo not_found)
version=not_found
if [[ "$node_path" != not_found ]]; then
  version=$(node --version 2>/dev/null || echo not_found)
  version=${version#v}
fi
bootstrap_log "Platform $platform, WSL $wsl, root $root, build tools $tools, Node $version at $node_path"

node_ok=false
deps_ok=false
native_ok=false
status=node_missing
code=2
if [[ ${version%%.*} =~ ^[0-9]+$ ]] && (( ${version%%.*} >= 26 )); then
  node_ok=true
  status=deps_failed
  code=1
  bootstrap_log "Installing locked dependencies"
  if npm ci >&3 2>&1; then
    deps_ok=true
    status=native_failed
    bootstrap_log "Checking better-sqlite3"
    if node -e "require('better-sqlite3')(':memory:').close()" >&3 2>&1; then
      native_ok=true
      status=success
      code=0
    fi
  fi
fi

cat <<EOF
=== NANOCLAW SETUP: BOOTSTRAP ===
PLATFORM: $platform
IS_WSL: $wsl
IS_ROOT: $root
NODE_VERSION: $version
NODE_OK: $node_ok
NODE_PATH: $node_path
DEPS_OK: $deps_ok
NATIVE_OK: $native_ok
HAS_BUILD_TOOLS: $tools
STATUS: $status
LOG: logs/setup.log
=== END ===
EOF
bootstrap_log "Bootstrap completed with $status"
exit "$code"
