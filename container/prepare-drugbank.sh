#!/bin/bash
set -eu

database="$1/drugbank.db"
runtime=$2
if [[ -d /opt/drugbank-data ]]; then
  database=/opt/drugbank-data/drugbank.db
fi

# Never open a host database or copy a snapshot with pending transactions.
if [[ -s $database && ! -s $database-wal && ! -s $database-journal ]]; then
  mkdir -p "$runtime/data"
  install -m 600 "$database" "$runtime/data/drugbank.db"
else
  echo 'DrugBank unavailable. Mount a closed, checkpointed drugbank.db via DRUGBANK_DATA_PATH.' >&2
  mv "$runtime/build" "$runtime/unavailable"
  exit 1
fi
