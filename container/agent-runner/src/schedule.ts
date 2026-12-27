import { CronExpressionParser } from 'cron-parser';
import { z } from 'zod';

const localTime = z.iso.datetime({ local: true });
const tasks = z.array(
  z.object({
    id: z.string(),
    schedule_type: z.enum(['cron', 'interval', 'once']),
    schedule_value: z.string(),
  }),
);

function invalid(text: string) {
  return { content: [{ type: 'text' as const, text }], isError: true };
}

export function validateSchedule(
  schedule_type: string,
  schedule_value: string,
) {
  const value = schedule_value;
  switch (schedule_type) {
    case 'cron':
      try {
        if (value.trim()) {
          CronExpressionParser.parse(value).next();
          return;
        }
      } catch {
        // Unparseable expressions and schedules without a next run are invalid.
      }
      return invalid(
        `Invalid cron: "${value}". Use format like "0 9 * * *" (daily 9am) or "*/5 * * * *" (every 5 min).`,
      );
    case 'interval': {
      const delay = Number(value);
      if (
        /^\d+$/.test(value) &&
        Number.isSafeInteger(delay) &&
        delay > 0 &&
        Number.isFinite(new Date(Date.now() + delay).getTime())
      )
        return;
      return invalid(
        `Invalid interval: "${value}". Must be positive milliseconds (e.g., "300000" for 5 min).`,
      );
    }
    case 'once':
      if (/(?:[Zz]|[+-]\d{2}:\d{2})$/.test(value)) {
        return invalid(
          `Timestamp must be local time without timezone suffix. Got "${value}" — use format like "2026-02-01T15:30:00".`,
        );
      }
      if (
        !localTime.safeParse(value).success ||
        !Number.isFinite(Date.parse(value))
      ) {
        return invalid(
          `Invalid timestamp: "${value}". Use local time format like "2026-02-01T15:30:00".`,
        );
      }
  }
}

interface ScheduleUpdate {
  task_id: string;
  schedule_type?: string;
  schedule_value?: string;
}

function currentSchedule(read: () => string, id: string) {
  try {
    return tasks.parse(JSON.parse(read())).find((task) => task.id === id);
  } catch {
    return undefined;
  }
}

export function validateUpdate(
  args: ScheduleUpdate,
  readSnapshot: () => string,
) {
  const { task_id, schedule_type: type, schedule_value: value } = args;
  if (type === undefined && value === undefined) return;
  if (type && value !== undefined) return validateSchedule(type, value);

  // Only a partial edit depends on the host's start-of-session snapshot.
  const current = currentSchedule(readSnapshot, task_id);
  if (!current || (type && type !== current.schedule_type)) {
    return invalid(
      'Provide both schedule_type and schedule_value when changing the type or editing a task missing from the snapshot.',
    );
  }
  return validateSchedule(
    type ?? current.schedule_type,
    value ?? current.schedule_value,
  );
}
