import { CronExpressionParser } from 'cron-parser';
import { z } from 'zod';

export function validateSchedule(
  schedule_type: string,
  schedule_value: string,
) {
  if (schedule_type === 'cron') {
    try {
      if (!schedule_value.trim()) throw new Error('Empty cron');
      CronExpressionParser.parse(schedule_value).next();
    } catch {
      return {
        content: [
          {
            type: 'text' as const,
            text: `Invalid cron: "${schedule_value}". Use format like "0 9 * * *" (daily 9am) or "*/5 * * * *" (every 5 min).`,
          },
        ],
        isError: true,
      };
    }
  } else if (schedule_type === 'interval') {
    const ms = Number(schedule_value);
    if (
      !/^\d+$/.test(schedule_value) ||
      !Number.isSafeInteger(ms) ||
      ms <= 0 ||
      !Number.isFinite(new Date(Date.now() + ms).getTime())
    ) {
      return {
        content: [
          {
            type: 'text' as const,
            text: `Invalid interval: "${schedule_value}". Must be positive milliseconds (e.g., "300000" for 5 min).`,
          },
        ],
        isError: true,
      };
    }
  } else if (schedule_type === 'once') {
    if (
      /[Zz]$/.test(schedule_value) ||
      /[+-]\d{2}:\d{2}$/.test(schedule_value)
    ) {
      return {
        content: [
          {
            type: 'text' as const,
            text: `Timestamp must be local time without timezone suffix. Got "${schedule_value}" — use format like "2026-02-01T15:30:00".`,
          },
        ],
        isError: true,
      };
    }
    const date = new Date(schedule_value);
    if (
      !z.iso.datetime({ local: true }).safeParse(schedule_value).success ||
      isNaN(date.getTime())
    ) {
      return {
        content: [
          {
            type: 'text' as const,
            text: `Invalid timestamp: "${schedule_value}". Use local time format like "2026-02-01T15:30:00".`,
          },
        ],
        isError: true,
      };
    }
  }
}

interface ScheduleUpdate {
  task_id: string;
  schedule_type?: string;
  schedule_value?: string;
}

const snapshot = z.array(
  z.object({
    id: z.string(),
    schedule_type: z.enum(['cron', 'interval', 'once']),
    schedule_value: z.string(),
  }),
);

export function validateUpdate(
  args: ScheduleUpdate,
  readSnapshot: () => string,
) {
  if (args.schedule_type === undefined && args.schedule_value === undefined)
    return;
  if (args.schedule_type && args.schedule_value !== undefined)
    return validateSchedule(args.schedule_type, args.schedule_value);

  // The host writes a group-filtered snapshot when it starts the container.
  // A newly created task might not be present until the next session.
  let task;
  try {
    task = snapshot
      .parse(JSON.parse(readSnapshot()))
      .find((t) => t.id === args.task_id);
  } catch {
    // A complete edit can still be validated without a snapshot.
  }
  if (
    !task ||
    (args.schedule_type && args.schedule_type !== task.schedule_type)
  ) {
    return {
      content: [
        {
          type: 'text' as const,
          text: 'Provide both schedule_type and schedule_value when changing the type or editing a task missing from the snapshot.',
        },
      ],
      isError: true,
    };
  }
  return validateSchedule(
    args.schedule_type ?? task.schedule_type,
    args.schedule_value ?? task.schedule_value,
  );
}
