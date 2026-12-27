---
name: add-voice-transcription
description: Verify BioClaw’s built-in WhatsApp voice transcription and configure the transcription provider.
---

# WhatsApp voice transcription

BioClaw includes voice notes. The host downloads WhatsApp audio and passes the resulting text to the agent as `[Voice: <transcript>]`.

## Verify and register

Run this from the project root with the current BioClaw skills engine.

```bash
node --import tsx scripts/apply-skill.ts .claude/skills/add-voice-transcription
```

The command verifies the transcription module, runs the WhatsApp tests and records `voice-transcription` for dependent skills. It preserves the selected provider. The older NanoClaw files under `add/` and `modify/` are reference templates. Copying them over BioClaw would discard other media support.

## Choose the provider

For local transcription, follow `use-local-whisper` after registration. This needs no API key.

The default provider sends audio to OpenAI for transcription and may incur charges. For this option, the operator sets `OPENAI_API_KEY` directly in the host’s project `.env`. Keep the key out of chat, logs and the container. If local Whisper is active, use the skills engine to uninstall `use-local-whisper` before switching back.

## Check operation

After configuration, the operator can test a voice note in a registered chat. If transcription is unavailable, check the active provider, the host configuration and the service log. The local checks above use mocked audio and make no calls to a provider.
