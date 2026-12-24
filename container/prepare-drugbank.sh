#!/bin/bash
# Prepare an isolated SQLite snapshot. Never write to the host database.
set -eu
source_dir=$1
server_dir=$2
if [ -d /opt/drugbank-data ]; then
  source_dir=/opt/drugbank-data
fi

if [ ! -s "$source_dir/drugbank.db" ] || [ -s "$source_dir/drugbank.db-wal" ] || [ -s "$source_dir/drugbank.db-journal" ]; then
  echo 'DrugBank unavailable. Mount a closed, checkpointed drugbank.db via DRUGBANK_DATA_PATH.' >&2
  mv "$server_dir/build" "$server_dir/unavailable"
  exit 1
fi

mkdir -p "$server_dir/data"
install -m 600 "$source_dir/drugbank.db" "$server_dir/data/drugbank.db"
