import fs from 'fs';
import path from 'path';
import { logger } from './logger.js';

// Read only the requested values. Never populate the process environment.
export function readEnvFile(keys: readonly string[]): Record<string, string> {
  const wanted = new Set(keys);
  const values: Record<string, string> = {};
  let text: string;
  try {
    text = fs.readFileSync(path.resolve('.env'), 'utf8');
  } catch (err) {
    logger.debug({ err }, 'Using environment defaults');
    return values;
  }
  for (const line of text.split('\n')) {
    const match = /^\s*([^#=\s]+)\s*=\s*(.*?)\s*$/.exec(line);
    if (!match || !wanted.has(match[1])) continue;
    const value = match[2].replace(/^(['"])(.*)\1$/, '$2');
    if (value) values[match[1]] = value;
  }
  return values;
}
