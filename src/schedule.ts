import { CronExpressionParser } from 'cron-parser';
import { z } from 'zod';

import { TIMEZONE } from './config.js';

const dateTime = z.iso.datetime({ local: true, offset: true });

function nextInterval(value: string, anchor?: string | null): Date {
  const period = Number(value);
  if (!/^\d+$/.test(value) || !Number.isSafeInteger(period) || period < 1)
    throw new Error('Expected positive integer milliseconds');

  // Advance on the original schedule, skipping any missed ticks.
  const now = Date.now();
  const start = anchor ? Date.parse(anchor) : now;
  const missed = Math.max(0, Math.floor((now - start) / period));
  return new Date(start + (missed + 1) * period);
}

export function nextScheduledTime(
  type: string,
  value: string,
  anchor?: string | null,
): string {
  if (typeof value !== 'string' || value.trim() === '')
    throw new Error('Missing schedule value');

  if (type === 'interval') return nextInterval(value, anchor).toISOString();
  if (type === 'once') {
    if (!dateTime.safeParse(value).success)
      throw new Error('Expected ISO date and time');
    return new Date(value).toISOString();
  }
  if (type === 'cron') {
    const schedule = CronExpressionParser.parse(value, { tz: TIMEZONE });
    return schedule.next().toDate().toISOString();
  }
  throw new Error('Unknown schedule type');
}
