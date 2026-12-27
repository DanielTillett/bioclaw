# Ollama MCP registration

In `registrations` use `nodeServer` to register `mcp__ollama__*` with `ollama-mcp-stdio.js` next to the compiled runner. Pass the configured `OLLAMA_HOST` when present. The server supplies the default.

Keep all other tools, per-service environment handling and session logic unchanged.
