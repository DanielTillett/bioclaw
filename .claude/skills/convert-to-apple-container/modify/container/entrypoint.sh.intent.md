# Apple Container guest startup

When running as root, mask `/workspace/project/.env` with a bind mount from `/dev/null` if the file exists. Stop on mount failure. Re-execute the same script through `setpriv` with a non-root user, cleared supplementary groups and the original stdin. Avoid writing the input to disk.

Compile, stage scientific servers and launch the agent through the existing non-root path.
