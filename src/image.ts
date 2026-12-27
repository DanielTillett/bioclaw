import fs from 'fs';
import path from 'path';

import type { WAMessage } from '@whiskeysockets/baileys';
import sharp from 'sharp';

export interface ProcessedImage {
  content: string;
  relativePath: string;
}

export interface ImageAttachment {
  relativePath: string;
  mediaType: string;
}

export function isImageMessage(msg: WAMessage): boolean {
  return Boolean(msg.message?.imageMessage);
}

export async function processImage(
  buffer: Buffer,
  groupDir: string,
  caption: string,
): Promise<ProcessedImage | null> {
  if (!buffer?.length) return null;

  const jpeg = await sharp(buffer)
    .resize(1024, 1024, { fit: 'inside', withoutEnlargement: true })
    .jpeg({ quality: 85 })
    .toBuffer();

  const suffix = Math.random().toString(36).slice(2, 6);
  const relativePath = `attachments/img-${Date.now()}-${suffix}.jpg`;
  const destination = path.join(groupDir, relativePath);
  fs.mkdirSync(path.dirname(destination), { recursive: true });
  fs.writeFileSync(destination, jpeg);

  const reference = `[Image: ${relativePath}]`;
  return {
    relativePath,
    content: caption ? `${reference} ${caption}` : reference,
  };
}

export function parseImageReferences(
  messages: Array<{ content: string }>,
): ImageAttachment[] {
  const images: ImageAttachment[] = [];
  for (const { content } of messages) {
    for (const [, relativePath] of content.matchAll(
      /\[Image: (attachments\/[^\]]+)\]/g,
    )) {
      images.push({ relativePath, mediaType: 'image/jpeg' });
    }
  }
  return images;
}
