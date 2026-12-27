# Ollama host settings and activity

Include `OLLAMA_HOST` in the existing stdin settings passed by `readSecrets`. In the stderr handler log lines containing `[OLLAMA]` at info level for the watcher and other non-empty lines at debug level.

Keep the bounded stderr buffer, timeout policy, mounts, output framing and delivery queue.
