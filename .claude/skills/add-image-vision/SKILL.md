---
name: add-image-vision
description: Verify BioClaw’s built-in WhatsApp image processing and multimodal agent input.
---

# Image vision

BioClaw includes image handling. It uses Sharp to resize images and saves JPEGs under the registered group’s `attachments/` directory. The host passes references to the container, where the agent runner loads the images.

## Verify and register

Run this from the project root with the current BioClaw skills engine.

```bash
node --import tsx scripts/apply-skill.ts .claude/skills/add-image-vision
```

This checks host and container routing, runs the local image and WhatsApp tests, and records the skill. The project lockfile controls the Sharp version. The historical NanoClaw templates under `add/` and `modify/` predate the current router. Keep them separate from the running sources.

## Troubleshooting

If the image fails to download, check the WhatsApp connection and the host log. For processing failures, check `npm ls sharp` and the group workspace permissions. If the agent receives the caption alone, check that the running container image includes the current agent runner.
