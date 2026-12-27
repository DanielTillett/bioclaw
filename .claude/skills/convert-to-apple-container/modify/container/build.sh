#!/bin/bash
set -eu

cd "$(dirname "${BASH_SOURCE[0]}")"
image="nanoclaw-agent:${1:-latest}"
read -r -a runtime <<< "${CONTAINER_RUNTIME:-container}"

printf 'Building NanoClaw agent container image...\nImage: %s\n' "$image"
"${runtime[@]}" build -t "$image" .

cat <<EOF

Build complete!
Image: $image

Test with:
  echo '{"prompt":"What is 2+2?","groupFolder":"test","chatJid":"test@g.us","isMain":false}' | ${runtime[*]} run -i $image
EOF
