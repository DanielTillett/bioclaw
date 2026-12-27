import type { ChildProcess } from 'child_process';
import fs from 'fs';

import { ASSISTANT_NAME, SCHEDULER_POLL_INTERVAL } from './config.js';
import { runContainerAgent, writeTasksSnapshot } from './container-runner.js';
import {
  getAllTasks,
  getDueTasks,
  getTaskById,
  logTaskRun,
  updateTask,
  updateTaskAfterRun,
} from './db.js';
import { resolveGroupFolderPath } from './group-folder.js';
import type { GroupQueue } from './group-queue.js';
import { logger } from './logger.js';
import { nextScheduledTime } from './schedule.js';
import type { RegisteredGroup, ScheduledTask, TaskRunLog } from './types.js';

export interface SchedulerDependencies {
  registeredGroups: () => Record<string, RegisteredGroup>;
  getSessions: () => Record<string, string>;
  queue: GroupQueue;
  onProcess: (
    groupJid: string,
    proc: ChildProcess,
    containerName: string,
    groupFolder: string,
  ) => void;
  sendMessage: (jid: string, text: string) => Promise<void>;
}

export function computeNextRun({
  schedule_type,
  schedule_value,
  next_run,
}: ScheduledTask): string | null {
  return schedule_type === 'once'
    ? null
    : nextScheduledTime(schedule_type, schedule_value, next_run);
}

function snapshot({
  id,
  group_folder,
  prompt,
  schedule_type,
  schedule_value,
  status,
  next_run,
}: ScheduledTask) {
  return {
    id,
    groupFolder: group_folder,
    prompt,
    schedule_type,
    schedule_value,
    status,
    next_run,
  };
}

function errorText(err: unknown): string {
  return err instanceof Error ? err.message : String(err);
}

type Outcome = Pick<TaskRunLog, 'result' | 'error'>;

async function executeTask(
  task: ScheduledTask,
  group: RegisteredGroup,
  deps: SchedulerDependencies,
): Promise<Outcome> {
  const { chat_jid: chatJid, group_folder: groupFolder, prompt } = task;
  const isMain = group.isMain === true;
  writeTasksSnapshot(groupFolder, isMain, getAllTasks().map(snapshot));
  const sessionId =
    task.context_mode === 'group' ? deps.getSessions()[groupFolder] : undefined;
  const outcome: Outcome = { result: null, error: null };
  let closeTimer: ReturnType<typeof setTimeout> | undefined;
  try {
    const output = await runContainerAgent(
      group,
      {
        prompt,
        sessionId,
        groupFolder,
        chatJid,
        isMain,
        isScheduledTask: true,
        assistantName: ASSISTANT_NAME,
      },
      (proc, name) => deps.onProcess(chatJid, proc, name, groupFolder),
      async (chunk) => {
        if (chunk.result) {
          outcome.result = chunk.result;
          await deps.sendMessage(chatJid, chunk.result);
        }
        if (chunk.status === 'error') {
          outcome.error = chunk.error || 'Unknown error';
          return;
        }
        // Give final tool calls ten seconds to finish after the first success.
        closeTimer ??= setTimeout(() => deps.queue.closeStdin(chatJid), 10_000);
        deps.queue.notifyIdle(chatJid);
      },
    );
    // The stream already delivered the reply.
    if (output.status === 'error')
      outcome.error = output.error || 'Unknown error';
    else if (output.result) outcome.result = output.result;
  } catch (err) {
    outcome.error = errorText(err);
    logger.error({ taskId: task.id, error: outcome.error }, 'Task failed');
  } finally {
    clearTimeout(closeTimer);
  }
  return outcome;
}

function record(
  taskId: string,
  start: number,
  { error, result }: Outcome,
): void {
  logTaskRun({
    task_id: taskId,
    run_at: new Date().toISOString(),
    duration_ms: Date.now() - start,
    status: error ? 'error' : 'success',
    result,
    error,
  });
}

async function runIfDue(
  id: string,
  deps: SchedulerDependencies,
): Promise<void> {
  // A queued task may have changed since the last poll.
  const task = getTaskById(id);
  if (
    task?.status !== 'active' ||
    !task.next_run ||
    task.next_run > new Date().toISOString()
  )
    return;
  const start = Date.now();
  let directory: string;
  let group: RegisteredGroup;
  try {
    directory = resolveGroupFolderPath(task.group_folder);
    computeNextRun(task);
    group = deps.registeredGroups()[task.chat_jid];
    if (!group || group.folder !== task.group_folder)
      throw new Error(`Group not found: ${task.group_folder}`);
  } catch (err) {
    const error = errorText(err);
    updateTask(id, { status: 'paused' });
    logger.error(
      { taskId: id, groupFolder: task.group_folder, error },
      'Paused invalid scheduled task',
    );
    record(id, start, { error, result: null });
    return;
  }

  fs.mkdirSync(directory, { recursive: true });
  logger.info(
    { taskId: id, group: task.group_folder },
    'Running scheduled task',
  );
  const outcome = await executeTask(task, group, deps);
  const current = getTaskById(id);
  if (!current) return;
  record(id, start, outcome);

  // Keep any replacement schedule the user supplied during this run.
  if (
    current.next_run !== task.next_run ||
    current.schedule_type !== task.schedule_type ||
    current.schedule_value !== task.schedule_value
  )
    return;

  const summary = outcome.error
    ? `Error: ${outcome.error}`
    : outcome.result?.slice(0, 200) || 'Completed';
  updateTaskAfterRun(id, computeNextRun(task), summary);
  logger.info({ taskId: id, durationMs: Date.now() - start }, 'Task completed');
}

let timer: ReturnType<typeof setTimeout> | undefined;

export function startSchedulerLoop(deps: SchedulerDependencies): void {
  if (timer) return;
  const poll = () => {
    try {
      for (const { id, chat_jid } of getDueTasks()) {
        deps.queue.enqueueTask(chat_jid, id, () => runIfDue(id, deps));
      }
    } catch (err) {
      logger.error({ err }, 'Error in scheduler loop');
    }
    timer = setTimeout(poll, SCHEDULER_POLL_INTERVAL);
  };
  logger.info('Scheduler loop started');
  poll();
}

/** @internal */
export function _resetSchedulerLoopForTests(): void {
  clearTimeout(timer);
  timer = undefined;
}
