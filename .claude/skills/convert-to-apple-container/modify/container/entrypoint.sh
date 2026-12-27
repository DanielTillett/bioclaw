#!/bin/bash
set -eu

# VirtioFS shares directories only. Mask the project file inside the VM,
# then restart this entrypoint as the host user with stdin still attached.
if [[ $EUID == 0 ]]; then
  if [[ -f /workspace/project/.env ]]; then
    mount --bind /dev/null /workspace/project/.env
  fi
  uid=${RUN_UID:-1000}
  gid=${RUN_GID:-1000}
  [[ $uid =~ ^[1-9][0-9]*$ && $gid =~ ^[0-9]+$ ]] || exit 1
  export HOME=/home/node
  exec setpriv --reuid="$uid" --regid="$gid" --clear-groups -- /app/entrypoint.sh
fi

# Compile the group's mounted sources with the image's Linux dependencies.
cd /app
npx tsc --outDir /tmp/dist >&2
ln -s /app/node_modules /tmp/dist/node_modules
chmod -R a-w /tmp/dist

servers=(
  fda ctgov pubmed drugbank ema opentargets chembl nlm cdc pubchem
  biorxiv medicare medicaid eu-filings ensembl uniprot stringdb reactome
  kegg alphafold pdb hpo gtex geneontology depmap gnomad cbioportal
  bindingdb geo ncbi financials sec clinpgx monarch jaspar clinvar cosmic gwas hmdb openalex
)

server_source() {
  local root
  for root in "/opt/$1-mcp-server" "/opt/mcp-bundled/$1-mcp-server"; do
    if [[ -d $root/build ]]; then
      printf '%s\n' "$root"
      return
    fi
  done
  [[ $1 == fda && -d /opt/fda-default/build ]] || return 1
  printf '%s\n' /opt/fda-default
}

prepare_fda() {
  # FDA needs Zod 3 and a writable Orange/Purple Book cache.
  ln -s /opt/fda-default/node_modules "$2/node_modules"
  if [[ -f $1/fda-config.json ]]; then
    cp "$1/fda-config.json" "$2/"
  fi
  mkdir -p "$2/data"
  if [[ -d $1/data ]]; then
    cp -R "$1/data/." "$2/data/"
    chmod -R u+rwX "$2/data"
  fi
}

for server in "${servers[@]}"; do
  source_dir=$(server_source "$server") || continue
  runtime="/tmp/$server-mcp-server"
  mkdir -p "$runtime"
  cp -R "$source_dir/build" "$runtime/build"
  if [[ -f $source_dir/package.json ]]; then
    cp "$source_dir/package.json" "$runtime/"
  fi
  if [[ $server == fda ]]; then
    prepare_fda "$source_dir" "$runtime"
    continue
  fi

  ln -s /opt/mcp-deps/node_modules "$runtime/node_modules"
  if [[ $server == drugbank ]]; then
    /app/prepare-drugbank.sh "$source_dir/data" "$runtime" || continue
  elif [[ -d $source_dir/data ]]; then
    ln -s "$source_dir/data" "$runtime/data"
  else
    mkdir -p "$runtime/data"
  fi
done

exec node /tmp/dist/index.js
