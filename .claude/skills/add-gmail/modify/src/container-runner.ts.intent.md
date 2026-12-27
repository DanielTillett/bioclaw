# Gmail mailbox mount

Import `os` and use `os.homedir()` to find `~/.gmail-mcp`. In `mountsFor`, mount it at `/home/node/.gmail-mcp` after the Claude session mount only when it exists. The mount is writable for OAuth refreshes. This skill shares the configured mailbox with every group, so enable it only where all groups are trusted with that access.

Keep the scientific server mounts, additional mount checks, stdin input and container lifecycle unchanged.
