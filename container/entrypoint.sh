#!/bin/bash
set -eu

# Recompile the host-mounted runner and resolve server imports inside Linux.
cd /app
npx tsc --outDir /tmp/dist >&2
ln -s /app/node_modules /tmp/dist/node_modules
chmod -R a-w /tmp/dist

for srv in fda ctgov pubmed drugbank ema opentargets chembl nlm cdc pubchem biorxiv medicare medicaid eu-filings ensembl uniprot stringdb reactome kegg alphafold pdb hpo gtex geneontology depmap gnomad cbioportal bindingdb geo clinpgx monarch jaspar clinvar cosmic gwas hmdb openalex ncbi financials sec patents; do
  name="${srv}-mcp-server"
  src="/opt/$name"
  if [ ! -d "$src/build" ]; then
    src="/opt/mcp-bundled/$name"
  fi
  if [ "$srv" = fda ] && [ ! -d "$src/build" ]; then
    src=/opt/fda-default
  fi
  [ -d "$src/build" ] || continue

  dest="/tmp/$name"
  mkdir -p "$dest"
  cp -R "$src/build" "$dest/build"
  if [ -f "$src/package.json" ]; then
    cp "$src/package.json" "$dest/"
  fi
  if [ "$srv" = fda ]; then
    # The FDA server uses Zod 3 and a writable Orange/Purple Book cache.
    ln -s /opt/fda-default/node_modules "$dest/node_modules"
    if [ -f "$src/fda-config.json" ]; then
      cp "$src/fda-config.json" "$dest/"
    fi
    mkdir -p "$dest/data"
    if [ -d "$src/data" ]; then
      cp -R "$src/data/." "$dest/data/"
      chmod -R u+rwX "$dest/data"
    fi
  else
    ln -s /opt/mcp-deps/node_modules "$dest/node_modules"
    if [ "$srv" = drugbank ]; then
      /app/prepare-drugbank.sh "$src/data" "$dest" || continue
    elif [ -d "$src/data" ]; then
      ln -s "$src/data" "$dest/data"
    else
      mkdir -p "$dest/data"
    fi
  fi
done

exec node /tmp/dist/index.js
