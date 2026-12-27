#!/usr/bin/env bash
# Run each matching test separately and stop at the first new file.
set -eu

if [[ $# != 2 ]]; then
  echo "Usage: $0 <file_to_check> <test_pattern>" >&2
  exit 1
fi
target=$1
pattern=${2#./}
if [[ -e $target ]]; then
  echo "Cannot identify the responsible test. $target already exists." >&2
  exit 1
fi

count=0
while IFS= read -r file; do
  count=$(( count + 1 ))
  echo "[$count] Testing $file"
  npm test -- "$file" >/dev/null 2>&1 || true
  if [[ -e $target ]]; then
    echo "$file created $target"
    exit 1
  fi
done < <(find . -type f -path "./$pattern" | sort)
if (( count == 0 )); then
  echo "No test matched $pattern" >&2
  exit 1
fi
echo "No polluter found in $count tests."
