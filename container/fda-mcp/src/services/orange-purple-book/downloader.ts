import axios from 'axios';
import fs from 'node:fs';
import path from 'node:path';
import { pipeline } from 'node:stream/promises';
import type { Readable } from 'node:stream';
import type { DownloadProgress } from '../../types/orange-purple-book/index.js';
import { logger } from '../../logging/index.js';

type Progress = (progress: DownloadProgress) => void;
const months = [
  'january', 'february', 'march', 'april', 'may', 'june',
  'july', 'august', 'september', 'october', 'november', 'december',
];
const request = {
  headers: { 'User-Agent': 'Mozilla/5.0 (compatible; fda-mcp-server/1.0)' },
  maxRedirects: 5,
  validateStatus: (status: number) => status === 200,
};

export async function downloadWithProgress(url: string, output: string, name: string, report?: Progress) {
  const { headers, data } = await axios.get<Readable>(url, { ...request, responseType: 'stream', timeout: 60_000 });
  const type = String(headers['content-type'] ?? '').toLowerCase();
  if ((name === 'Purple Book' || name === 'Orange Book') && type.includes('text/html')) {
    data.destroy();
    throw new Error(`Invalid content type for ${name}: ${type}`);
  }
  const total = Number(headers['content-length']) || 0;
  let loaded = 0;
  try {
    await pipeline(data, async function* (source) {
      for await (const chunk of source) {
        loaded += chunk.length;
        const percent = total ? Math.min(100, Math.round(100 * loaded / total)) : 0;
        report?.({ name, loaded, total, percent });
        yield chunk;
      }
    }, fs.createWriteStream(output));
  } catch (error) {
    fs.rmSync(output, { force: true });
    throw error;
  }
}

export function downloadOrangeBook(output: string, report?: Progress) {
  return downloadWithProgress('https://www.fda.gov/media/76860/download', output, 'Orange Book', report);
}

export function extractPurpleBookCsvUrls(html: string) {
  const links = /https:\/\/[^\s"'<>]+?\/(\d{4})\/purplebook-search-([a-z]+)-data-download\.csv/gi;
  const editions = new Map<number, string>();
  for (const [url, year, name] of html.matchAll(links)) {
    const month = months.indexOf(name.toLowerCase());
    const date = Number(year) * 12 + month;
    if (month >= 0 && !editions.has(date)) editions.set(date, url);
  }
  return [...editions].sort(([a], [b]) => b - a).map(([, url]) => url);
}

async function candidates() {
  try {
    const page = await axios.get<string>('https://purplebooksearch.fda.gov/downloads', { ...request, timeout: 20_000 });
    const urls = extractPurpleBookCsvUrls(page.data);
    if (urls.length) return urls.slice(0, 6);
  } catch {
    logger.warn('Could not read Purple Book downloads page, trying recent months');
  }
  const now = new Date();
  const urls: string[] = [];
  for (let offset = 0; offset < 6; offset++) {
    const date = new Date(now.getFullYear(), now.getMonth() - offset, 1);
    const month = months[date.getMonth()];
    for (const spelling of [month[0].toUpperCase() + month.slice(1), month]) {
      urls.push(`https://www.accessdata.fda.gov/drugsatfda_docs/PurpleBook/${date.getFullYear()}/purplebook-search-${spelling}-data-download.csv`);
    }
  }
  return urls;
}

export async function downloadPurpleBook(output: string, report?: Progress) {
  let reason = 'unknown';
  for (const url of await candidates()) {
    try {
      await downloadWithProgress(url, output, 'Purple Book', report);
      return url;
    } catch (error) {
      reason = error instanceof Error ? error.message : String(error);
    }
  }
  throw new Error(`Failed to download Purple Book CSV from FDA. Last error: ${reason}`);
}

export async function downloadAll(dir: string, report?: Progress) {
  fs.mkdirSync(dir, { recursive: true });
  const orangeBookPath = path.join(dir, 'orange-book.zip');
  const purpleBookPath = path.join(dir, 'purple-book.csv');
  await downloadOrangeBook(orangeBookPath, report);
  try {
    await downloadPurpleBook(purpleBookPath, report);
    return { orangeBookPath, purpleBookPath };
  } catch (error) {
    logger.warn('Purple Book download failed', { error: String(error) });
    return { orangeBookPath, purpleBookPath: null };
  }
}
