import { CronExpressionParser } from 'cron-parser';
import { z } from 'zod';

import { TIMEZONE } from './config.js';

export function nextScheduledTime(
  type: string,
  value: string,
  anchor?: string | null,
): string {
  if (typeof value !== 'string' || !value.trim())
    throw new Error('Missing schedule value');
  switch (type) {
    case 'cron':
      return CronExpressionParser.parse(value, { tz: TIMEZONE })
        .next()
        .toDate()
        .toISOString();
    case 'once':
      if (
        !z.iso.datetime({ local: true, offset: true }).safeParse(value).success
      )
        throw new Error('Expected ISO date and time');
      return new Date(value).toISOString();
    case 'interval': {
      const ms = Number(value);
      if (!/^\d+$/.test(value) || !Number.isSafeInteger(ms) || ms <= 0)
        throw new Error('Expected positive integer milliseconds');
      const now = Date.now();
      const start = anchor ? Date.parse(anchor) : now;
      // Skip missed periods in one step while keeping the original cadence.
      const periods = Math.max(1, Math.floor((now - start) / ms) + 1);
      return new Date(start + periods * ms).toISOString();
    }
    default:
      throw new Error('Unknown schedule type');
  }
}
