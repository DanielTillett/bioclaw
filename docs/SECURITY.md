# Permissions and data handling

Use a private chat as the main group. Its members can manage other groups and scheduled tasks. Review every directory that a container can read before you connect a shared chat.

## What a group can access

| Resource | Main group | Other groups |
| --- | --- | --- |
| Own working directory at `/workspace/group` | Read and write | Read and write |
| Project at `/workspace/project` | Read only, with the root `.env` masked | No default mount |
| Shared instructions | Through the project mount | Read only at `/workspace/global` when present |
| Group session and messages to the host | Own session and communication directories | Own session and communication directories |
| Message recipients and task management | Can direct work to other registered groups | Restricted to the originating group |

The host mounts each working directory separately. The main group also has read access to the project tree. **Read-only access still permits reading files.** Keep unrelated private files outside the project. Treat other groups’ instructions, attachments, retrieved web pages and tool output as untrusted input.

## Control access

- Review the sender rules in `~/.config/nanoclaw/sender-allowlist.json`. A trigger word selects messages for the agent. It does not establish who sent them.
- Review additional mounts in `~/.config/nanoclaw/mount-allowlist.json`. Start with [the example configuration](../config-examples/mount-allowlist.json). Permit only the directories that a task requires. Prefer read-only mounts.
- Check `nonMainReadOnly` when you grant access to a shared group. The host resolves paths and checks the allowlist before adding a mount. Review the [mount checks](../src/mount-security.ts) when changing these rules.

## Protect credentials and records

Keep local credentials in the untracked `.env`. The [container launcher](../src/container-runner.ts) passes selected model and provider settings to the runner through standard input. It also writes selected service tokens to the group’s session directory. Protect the host account, session files, backups and any explicitly mounted credential files.

Messages persist in `store/messages.db`. WhatsApp connection state lives under `store/auth/`. Group sessions live under `data/sessions/`. Removing a container does not remove these host files. Treat debug logs as sensitive because they can include prompts and session identifiers.

## Check what leaves the host

A model request can include conversation context and tool results. A database request can include search terms or record identifiers. Use public examples during testing. Before submitting confidential records, check who can read the results and whether the provider permits that use.

Keep licensed DrugBank files outside the image. The [DrugBank instructions](drug-regulatory.md#drugbank-data) explain how the temporary copy works. Use the [test guide](testing.md) to distinguish offline fixtures from live requests.
