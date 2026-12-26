#!/bin/bash
# Build the NanoClaw MCP-bundled agent container image
#
# This script:
# 1. Stages all MCP server build artifacts into mcp-servers-stage/
# 2. Builds container/Dockerfile.mcp-bundled as nanoclaw-agent-mcp:latest
#
# MCP servers are discovered from .env (same paths used by the regular image).
# Only servers with a valid build/ directory are included.
#
# Usage:
#   ./container/build-mcp-bundled.sh [tag]    # default tag: latest

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
STAGE_DIR="$SCRIPT_DIR/mcp-servers-stage"
IMAGE_NAME="nanoclaw-agent-mcp"
TAG="${1:-latest}"
CONTAINER_RUNTIME="${CONTAINER_RUNTIME:-docker}"

# MCP servers to stage from configured checkouts
MCP_SERVERS=(
  fda ctgov pubmed drugbank ema opentargets chembl nlm cdc pubchem
  biorxiv medicare medicaid eu-filings ensembl uniprot stringdb reactome
  kegg alphafold pdb hpo gtex geneontology depmap gnomad cbioportal
  bindingdb geo ncbi financials sec patents clinpgx monarch jaspar clinvar cosmic gwas hmdb openalex
)

echo "=== Staging MCP server build artifacts ==="

# Clean previous staging
rm -rf "$STAGE_DIR"
mkdir -p "$STAGE_DIR"

# Read .env for MCP paths
ENV_FILE="$PROJECT_ROOT/.env"
staged=0
skipped=0

for srv in "${MCP_SERVERS[@]}"; do
  # Convert server name to env var name: fda -> FDA_MCP_SERVER_PATH, eu-filings -> EU_FILINGS_MCP_SERVER_PATH
  env_name="$(echo "${srv}" | tr '[:lower:]-' '[:upper:]_')_MCP_SERVER_PATH"

  # Read path from .env file
  srv_path=""
  if [ -f "$ENV_FILE" ]; then
    srv_path=$(grep "^${env_name}=" "$ENV_FILE" 2>/dev/null | cut -d= -f2- | tr -d '"' | tr -d "'")
  fi
  # Fallback to environment variable
  if [ -z "$srv_path" ]; then
    srv_path="${!env_name}"
  fi

  dest="$STAGE_DIR/${srv}-mcp-server"

  if [ "$srv" = patents ] && [ -n "$srv_path" ]; then
    package="$srv_path/src/patent_mcp_server"
    target="$dest/src/patent_mcp_server"
    if [ ! -f "$package/__main__.py" ]; then
      echo "Invalid PATENTS_MCP_SERVER_PATH" >&2
      exit 1
    fi
    mkdir -p "$target"/{json,google,uspto,util}
    cp "$package"/*.py "$target/"
    for sub in google uspto util; do
      cp "$package/$sub"/*.py "$target/$sub/"
    done
    cp "$package/json/search_query.json" "$target/json/"
    cp "$srv_path/LICENSE.md" "$dest/"
    staged=$((staged + 1))
    echo "  ✓ patents (Python source)"
  elif [ -n "$srv_path" ] && [ -d "$srv_path/build" ]; then
    mkdir -p "$dest"
    cp -R "$srv_path/build" "$dest/build"
    cp "$srv_path/package.json" "$dest/package.json" 2>/dev/null || true
    if [ "$srv" = fda ] && [ -f "$srv_path/fda-config.json" ]; then
      cp "$srv_path/fda-config.json" "$dest/"
    fi
    if [ "$srv" = medicare ]; then
      mkdir -p "$dest/data/asp" "$dest/data/formulary"
      cp "$srv_path"/data/asp/*_ASP_Pricing.csv.gz "$dest/data/asp/"
      cp "$srv_path"/data/formulary/{plans,formulary,??????*_formulary}.txt.gz "$dest/data/formulary/"
    fi
    staged=$((staged + 1))
    echo "  ✓ ${srv} (from $srv_path)"
  elif [ "$srv" = fda ]; then
    echo "  ✓ fda (built from included source)"
  else
    skipped=$((skipped + 1))
    if [ -n "$srv_path" ]; then
      echo "  ✗ ${srv} (no build/ at $srv_path)"
    else
      echo "  ✗ ${srv} (not configured)"
    fi
  fi
done

echo ""
echo "Staged: ${staged} servers, Skipped: ${skipped}"
echo ""

echo "=== Building Docker image ==="
echo "Image: ${IMAGE_NAME}:${TAG}"
echo "Dockerfile: container/Dockerfile.mcp-bundled"
echo ""

${CONTAINER_RUNTIME} build \
  -t "${IMAGE_NAME}:${TAG}" \
  -f "$SCRIPT_DIR/Dockerfile.mcp-bundled" \
  "$SCRIPT_DIR"

# Clean up staging directory
rm -rf "$STAGE_DIR"

echo ""
echo "Build complete!"
echo "Image: ${IMAGE_NAME}:${TAG}"
echo ""
echo "To use this image, set in .env:"
echo "  CONTAINER_IMAGE=nanoclaw-agent-mcp:latest"
echo ""
echo "MCP servers are bundled in the image. Host mount overrides still work:"
echo "  Set *_MCP_SERVER_PATH in .env to override a bundled server (dev workflow)."
