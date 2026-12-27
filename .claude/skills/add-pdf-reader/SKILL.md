---
name: add-pdf-reader
description: Verify BioClaw’s built-in PDF reader and WhatsApp PDF handling.
---

# PDF reader

BioClaw includes the PDF reader in its container image. WhatsApp saves PDF documents in the registered group’s `attachments/` directory. The agent can inspect them with `pdf-reader info` and extract text with `pdf-reader extract`. See `container/skills/pdf-reader/SKILL.md` for file, URL and page options.

## Verify and register

Run this from the project root with the current BioClaw skills engine.

```bash
node --import tsx scripts/apply-skill.ts .claude/skills/add-pdf-reader
```

This checks the reader files and Dockerfile, runs local WhatsApp tests and records the skill. It leaves the container image and source tree intact. The historical NanoClaw templates under `add/` and `modify/` predate the current Dockerfile and channel.

## Troubleshooting

If the command is missing inside a container, check that the running image was built from the current Dockerfile. Empty text can indicate a scanned PDF. WhatsApp must send the document with the `application/pdf` MIME type for automatic handling.
