# Apple Container group identity

Apple Container shares directories through VirtioFS. Remove only the file mount that masks `/workspace/project/.env`. The guest entrypoint must mask the file before running the agent.

Pass `input.isMain` into `commandArgs`. For the main group supply `RUN_UID` and `RUN_GID` so the entrypoint can start as root and drop privileges. For all other groups pass `--user` directly. Keep `HOME=/home/node` in both cases. Preserve all providers, additional mount validation, stdin settings and the output protocol.
