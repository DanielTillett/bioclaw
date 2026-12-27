---
name: add-whatsapp
description: Verify BioClaw’s built-in WhatsApp channel, link a device and register chats.
---

# WhatsApp channel

BioClaw includes the Baileys channel, authentication and registration tools. Existing device links and registrations remain valid.

## Verify and register the skill

Run this from the project root with the current BioClaw skills engine.

```bash
node --import tsx scripts/apply-skill.ts .claude/skills/add-whatsapp
```

This checks the setup and channel entry points, runs the local WhatsApp tests and records the skill. The older NanoClaw templates in `add/` and `modify/` predate current media support and reconnection logic. Keep them separate from BioClaw sources.

## Link a device

Skip linking when the account is already connected. Keep QR codes, pairing codes and local credentials private. The operator can choose one of these methods in a local terminal.

```bash
# Open a browser QR code
node --import tsx setup/index.ts --step whatsapp-auth --method qr-browser

# Show a terminal QR code
npm run auth

# Request a pairing code and enter the phone number at the prompt
npm run auth -- --pairing-code
```

On the phone, open WhatsApp settings, choose Linked Devices and link a device. Scan the QR code or enter the pairing code. Retry expired codes with the same command. Preserve `store/auth/` when retrying. A connection conflict can mean another service instance is using the device link.

## Register chats

Confirm the intended account, main chat and trigger with the operator. Set `ASSISTANT_HAS_OWN_NUMBER` in the project configuration to match the account. Use the group sync and listing commands to identify group JIDs. A direct chat uses `NUMBER@s.whatsapp.net`.

```bash
node --import tsx setup/index.ts --step groups
node --import tsx setup/index.ts --step groups --list
```

Use a distinct folder for each chat. Reusing a JID or folder can replace an existing registration. For a group that requires a trigger, substitute the actual values in this command.

```bash
node --import tsx setup/index.ts --step register \
  --jid "<jid>" --name "<chat name>" --trigger "@Andy" \
  --folder whatsapp_example --channel whatsapp
```

For the main chat, add `--is-main`. Add `--no-trigger-required` only if the operator wants replies to every message there. Use `--assistant-name` for a customised assistant name.

## Verify operation

After any required service restart, the operator can check the selected trigger in the registered chat. If there is no reply, check the channel registration and service status. Avoid running a development process and the service concurrently with the same device link.
