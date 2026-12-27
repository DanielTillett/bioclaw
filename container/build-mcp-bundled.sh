#!/bin/bash
set -eu

container=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
stage="$container/mcp-servers-stage"
config="$container/../.env"
image="nanoclaw-agent-mcp:${1:-latest}"
read -r -a runtime <<< "${CONTAINER_RUNTIME:-docker}"
servers=(
  fda ctgov pubmed drugbank ema opentargets chembl nlm cdc pubchem
  biorxiv medicare medicaid eu-filings ensembl uniprot stringdb reactome
  kegg alphafold pdb hpo gtex geneontology depmap gnomad cbioportal
  bindingdb geo ncbi financials sec patents clinpgx monarch jaspar clinvar cosmic gwas hmdb openalex
)

# Read only the requested path. Never execute the contents of .env.
server_path() {
  local key value=''
  key=$(printf '%s' "$1" | tr '[:lower:]-' '[:upper:]_')_MCP_SERVER_PATH
  if [[ -f $config ]]; then
    value=$(sed -n "s/^$key=//p" "$config" | tr -d "\"'")
  fi
  printf '%s\n' "${value:-${!key:-}}"
}

stage_patents() {
  local package="$1/src/patent_mcp_server" target="$2/src/patent_mcp_server" sub
  if [[ ! -f $package/__main__.py ]]; then
    echo 'Invalid PATENTS_MCP_SERVER_PATH' >&2
    exit 1
  fi
  # Only ship runtime source, the query template and the licence.
  mkdir -p "$target"/{json,google,uspto,util}
  for sub in . google uspto util; do
    cp "$package/$sub"/*.py "$target/$sub/"
  done
  cp "$package/json/search_query.json" "$target/json/"
  cp "$1/LICENSE.md" "$2/"
}

stage_node() {
  local name=$1 src=$2 dest=$3
  mkdir -p "$dest"
  cp -R "$src/build" "$dest/build"
  if [[ -f $src/package.json ]]; then
    cp "$src/package.json" "$dest/"
  fi
  case "$name" in
    fda)
      if [[ -f $src/fda-config.json ]]; then
        cp "$src/fda-config.json" "$dest/"
      fi
      ;;
    medicare)
      mkdir -p "$dest/data"/{asp,formulary}
      cp "$src"/data/asp/*_ASP_Pricing.csv.gz "$dest/data/asp/"
      cp "$src"/data/formulary/{plans,formulary,??????*_formulary}.txt.gz "$dest/data/formulary/"
      ;;
  esac
}

echo '=== Staging MCP server build artifacts ==='
rm -rf "$stage"
mkdir -p "$stage"
trap 'rm -rf "$stage"' EXIT
staged=0
skipped=0
for server in "${servers[@]}"; do
  checkout=$(server_path "$server")
  destination="$stage/$server-mcp-server"
  if [[ $server == patents && -n $checkout ]]; then
    stage_patents "$checkout" "$destination"
    echo '  ✓ patents (Python source)'
  elif [[ -n $checkout && -d $checkout/build ]]; then
    stage_node "$server" "$checkout" "$destination"
    echo "  ✓ $server (from $checkout)"
  elif [[ $server == fda ]]; then
    echo '  ✓ fda (built from included source)'
    continue
  else
    reason='not configured'
    if [[ -n $checkout ]]; then reason="no build/ at $checkout"; fi
    echo "  ✗ $server ($reason)"
    skipped=$((skipped + 1))
    continue
  fi
  staged=$((staged + 1))
done

printf '\nStaged: %s servers, Skipped: %s\n\n' "$staged" "$skipped"
printf '=== Building Docker image ===\nImage: %s\nDockerfile: container/Dockerfile.mcp-bundled\n\n' "$image"
"${runtime[@]}" build -t "$image" -f "$container/Dockerfile.mcp-bundled" "$container"

cat <<EOF

Build complete!
Image: $image

To use this image, set in .env:
  CONTAINER_IMAGE=$image

MCP servers are bundled in the image. Host mount overrides still work:
  Set *_MCP_SERVER_PATH in .env to override a bundled server (dev workflow).
EOF
