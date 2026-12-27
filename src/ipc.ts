import fs from 'fs';
import path from 'path';

import { DATA_DIR, IPC_POLL_INTERVAL } from './config.js';
import type { AvailableGroup } from './container-runner.js';
import { createTask, deleteTask, getTaskById, updateTask } from './db.js';
import { isValidGroupFolder } from './group-folder.js';
import { logger } from './logger.js';
import { nextScheduledTime } from './schedule.js';
import type { RegisteredGroup, ScheduledTask } from './types.js';

export interface IpcDeps {
  sendMessage: (jid: string, text: string) => Promise<void>;
  registeredGroups: () => Record<string, RegisteredGroup>;
  registerGroup: (jid: string, group: RegisteredGroup) => void;
  syncGroups: (force: boolean) => Promise<void>;
  getAvailableGroups: () => AvailableGroup[];
  writeGroupsSnapshot: (
    groupFolder: string,
    isMain: boolean,
    availableGroups: AvailableGroup[],
    registeredJids: Set<string>,
  ) => void;
}

interface TaskRequest {
  type: string;
  taskId?: string;
  prompt?: string;
  schedule_type?: string;
  schedule_value?: string;
  context_mode?: string;
  groupFolder?: string;
  chatJid?: string;
  targetJid?: string;
  jid?: string;
  name?: string;
  folder?: string;
  trigger?: string;
  requiresTrigger?: boolean;
  containerConfig?: RegisteredGroup['containerConfig'];
}

interface MessageRequest {
  type: string;
  chatJid: string;
  text: string;
  sender?: string;
}

async function drain<T>(
  root: string,
  sourceGroup: string,
  kind: 'messages' | 'tasks',
  handle: (data: T) => Promise<void>,
): Promise<void> {
  const directory = path.join(root, sourceGroup, kind);
  try {
    if (!fs.existsSync(directory)) return;
    for (const file of fs.readdirSync(directory)) {
      if (!file.endsWith('.json')) continue;
      const filename = path.join(directory, file);
      try {
        await handle(JSON.parse(fs.readFileSync(filename, 'utf8')));
        fs.unlinkSync(filename);
      } catch (err) {
        logger.error(
          { file, sourceGroup, kind, err },
          'Error processing IPC file',
        );
        const errors = path.join(root, 'errors');
        fs.mkdirSync(errors, { recursive: true });
        fs.renameSync(filename, path.join(errors, `${sourceGroup}-${file}`));
      }
    }
  } catch (err) {
    logger.error({ sourceGroup, kind, err }, 'Error reading IPC directory');
  }
}

async function scan(root: string, deps: IpcDeps): Promise<void> {
  const folders = fs
    .readdirSync(root)
    .filter(
      (name) =>
        name !== 'errors' && fs.statSync(path.join(root, name)).isDirectory(),
    );
  const groups = deps.registeredGroups();
  // Only the source directory and host registrations establish authority.
  const mainFolders = new Set(
    Object.values(groups)
      .filter((g) => g.isMain)
      .map((g) => g.folder),
  );
  for (const source of folders) {
    const main = mainFolders.has(source);
    await drain<MessageRequest>(
      root,
      source,
      'messages',
      async ({ type, chatJid, text, sender }) => {
        if (type !== 'message' || !chatJid || !text) return;
        if (!main && groups[chatJid]?.folder !== source) {
          logger.warn(
            { chatJid, sourceGroup: source },
            'Unauthorized IPC message attempt blocked',
          );
          return;
        }
        const prefix =
          sender && !chatJid.startsWith('tg:') ? `[${sender}] ` : '';
        await deps.sendMessage(chatJid, prefix ? prefix + text : text);
        logger.info(
          { chatJid, sourceGroup: source, sender },
          'IPC message accepted by channel',
        );
      },
    );
    await drain<TaskRequest>(root, source, 'tasks', (data) =>
      processTaskIpc(data, source, main, deps),
    );
  }
}

let watching = false;

export function startIpcWatcher(deps: IpcDeps): void {
  if (watching) return;
  const root = path.join(DATA_DIR, 'ipc');
  fs.mkdirSync(root, { recursive: true });
  watching = true;
  const poll = async () => {
    try {
      await scan(root, deps);
    } catch (err) {
      logger.error({ err }, 'Error reading IPC base directory');
    } finally {
      setTimeout(poll, IPC_POLL_INTERVAL);
    }
  };
  void poll();
  logger.info('IPC watcher started (per-group namespaces)');
}

function schedule(
  data: TaskRequest,
  sourceGroup: string,
  isMain: boolean,
  groups: Record<string, RegisteredGroup>,
): void {
  const { prompt, targetJid, schedule_type, schedule_value } = data;
  if (!prompt || !targetJid || !schedule_type || !schedule_value) return;
  const target = groups[targetJid];
  if (!target || (!isMain && target.folder !== sourceGroup)) {
    logger.warn(
      { sourceGroup, targetJid },
      'Cannot schedule task for this group',
    );
    return;
  }
  let next_run: string;
  try {
    next_run = nextScheduledTime(schedule_type, schedule_value);
  } catch (err) {
    logger.warn({ err, scheduleType: schedule_type }, 'Invalid task schedule');
    return;
  }
  const id =
    data.taskId ||
    `task-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
  createTask({
    id,
    group_folder: target.folder,
    chat_jid: targetJid,
    prompt,
    schedule_type: schedule_type as ScheduledTask['schedule_type'],
    schedule_value,
    context_mode: data.context_mode === 'group' ? 'group' : 'isolated',
    next_run,
    status: 'active',
    created_at: new Date().toISOString(),
  });
  logger.info(
    { taskId: id, sourceGroup, targetFolder: target.folder },
    'Task created via IPC',
  );
}

function revise(task: ScheduledTask, data: TaskRequest): void {
  const changes: Parameters<typeof updateTask>[1] = {};
  if (data.prompt !== undefined) changes.prompt = data.prompt;
  if (data.schedule_type !== undefined || data.schedule_value !== undefined) {
    const {
      schedule_type = task.schedule_type,
      schedule_value = task.schedule_value,
    } = data;
    try {
      changes.next_run = nextScheduledTime(schedule_type, schedule_value);
    } catch (err) {
      logger.warn({ taskId: task.id, err }, 'Invalid task schedule update');
      return;
    }
    changes.schedule_type = schedule_type as ScheduledTask['schedule_type'];
    changes.schedule_value = schedule_value;
    if (task.status === 'completed') changes.status = 'active';
  }
  updateTask(task.id, changes);
}

function modify(data: TaskRequest, sourceGroup: string, isMain: boolean): void {
  const { taskId, type } = data;
  if (!taskId) return;
  const task = getTaskById(taskId);
  if (!task || (!isMain && task.group_folder !== sourceGroup)) {
    logger.warn({ taskId, sourceGroup, type }, 'IPC task unavailable to group');
    return;
  }

  switch (type) {
    case 'cancel_task':
      deleteTask(taskId);
      break;
    case 'update_task':
      return revise(task, data);
    case 'pause_task':
      if (task.status !== 'active' || !task.next_run) return;
      updateTask(taskId, { status: 'paused' });
      break;
    case 'resume_task':
      if (task.status !== 'paused' || !task.next_run) return;
      updateTask(taskId, { status: 'active' });
      break;
  }
  logger.info({ taskId, sourceGroup, type }, 'Task changed via IPC');
}

export async function processTaskIpc(
  data: TaskRequest,
  sourceGroup: string,
  isMain: boolean,
  deps: IpcDeps,
): Promise<void> {
  const groups = deps.registeredGroups();
  switch (data.type) {
    case 'schedule_task':
      return schedule(data, sourceGroup, isMain, groups);
    case 'update_task':
    case 'pause_task':
    case 'resume_task':
    case 'cancel_task':
      return modify(data, sourceGroup, isMain);
    case 'register_group':
    case 'refresh_groups':
      if (!isMain) {
        logger.warn(
          { sourceGroup, type: data.type },
          'Unauthorized group operation blocked',
        );
        return;
      }
      break;
    default:
      logger.warn({ type: data.type }, 'Unknown IPC task type');
      return;
  }

  if (data.type === 'refresh_groups') {
    await deps.syncGroups(true);
    deps.writeGroupsSnapshot(
      sourceGroup,
      true,
      deps.getAvailableGroups(),
      new Set(Object.keys(groups)),
    );
    return;
  }

  const { jid, name, folder, trigger, containerConfig, requiresTrigger } = data;
  if (!jid || !name || !folder || !trigger || !isValidGroupFolder(folder)) {
    logger.warn({ sourceGroup, folder }, 'Invalid register_group request');
    return;
  }
  // Registration cannot grant main group privileges.
  deps.registerGroup(jid, {
    name,
    folder,
    trigger,
    added_at: new Date().toISOString(),
    containerConfig,
    requiresTrigger,
  });
}
