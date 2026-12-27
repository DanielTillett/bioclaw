import { expect, it } from 'vitest';
import { readManifest } from '../manifest.js';

it.each(['whatsapp', 'voice-transcription', 'image-vision', 'pdf-reader'])(
  'registers built-in %s without installing historical templates',
  (name) => {
    const manifest = readManifest('.claude/skills/add-' + name);
    expect(manifest.built_in).toBe(true);
    expect(manifest.adds).toEqual([]);
    expect(manifest.modifies).toEqual([]);
    expect(manifest.file_ops).toEqual([]);
    expect(manifest.structured).toEqual({});
    expect(manifest.post_apply?.length).toBeGreaterThan(0);
    expect(manifest.test).toBeTruthy();
  },
);
