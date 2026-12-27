import fs from 'fs';
import path from 'path';

import {
  ASSISTANT_NAME,
  IDLE_TIMEOUT,
  POLL_INTERVAL,
  TIMEZONE,
  TRIGGER_PATTERN,
} from './config.js';
import { hasChatInput, recoverChatInput } from './chat-recovery.js';
import './channels/index.js';
import {
  getChannelFactory,
  getRegisteredChannelNames,
} from './channels/registry.js';
import {
  type AvailableGroup,
  ContainerOutput,
  runContainerAgent,
  writeGroupsSnapshot,
  writeTasksSnapshot,
} from './container-runner.js';
import {
  cleanupOrphans,
  ensureContainerRuntimeRunning,
} from './container-runtime.js';
import {
  getAllChats,
  getAllRegisteredGroups,
  getAllSessions,
  getAllTasks,
  initialMessageCursor,
  MessageCursor,
  readMessagePage,
  getRouterState,
  initDatabase,
  setRegisteredGroup,
  setRouterState,
  setSession,
  storeChatMetadata,
  storeMessage,
} from './db.js';
import { GroupQueue } from './group-queue.js';
import { resolveGroupFolderPath, resolveGroupIpcPath } from './group-folder.js';
import { startIpcWatcher } from './ipc.js';
import { findChannel, formatMessages, formatOutbound } from './router.js';
import {
  isSenderAllowed,
  isTriggerAllowed,
  loadSenderAllowlist,
  shouldDropMessage,
} from './sender-allowlist.js';
import { startSchedulerLoop } from './task-scheduler.js';
import { Channel, NewMessage, RegisteredGroup } from './types.js';
import { parseImageReferences } from './image.js';
import { logger } from './logger.js';

// Re-export for backwards compatibility during refactor
export { escapeXml, formatMessages } from './router.js';

type Groups = Record<string, RegisteredGroup>;
type Cursors = {
  seen: MessageCursor;
  delivered: Record<string, MessageCursor>;
};

const queue = new GroupQueue();
const channels: Channel[] = [];
let groups: Groups = {};
let sessions: Record<string, string> = {};
let cursors: Cursors = { seen: { sequence: 0 }, delivered: {} };

function readCursors(): Cursors {
  try {
    const saved = getRouterState('message_cursors');
    if (saved) {
      const value = JSON.parse(saved);
      if (
        !Number.isSafeInteger(value?.seen?.sequence) ||
        !value.delivered ||
        typeof value.delivered !== 'object'
      )
        throw new Error('Invalid cursor state');
      return value;
    }
    // A legacy timestamp applies only to rows already present during migration.
    const timestamps: Record<string, string> = JSON.parse(
      getRouterState('last_agent_timestamp') || '{}',
    );
    return {
      seen: initialMessageCursor(getRouterState('last_timestamp')),
      delivered: Object.fromEntries(
        Object.entries(timestamps).map(([jid, ts]) => [
          jid,
          initialMessageCursor(ts),
        ]),
      ),
    };
  } catch (err) {
    logger.warn({ err }, 'Resetting unreadable message cursors');
    return { seen: initialMessageCursor(), delivered: {} };
  }
}

function saveCursors() {
  setRouterState('message_cursors', JSON.stringify(cursors));
}

function registerGroup(jid: string, group: RegisteredGroup) {
  try {
    fs.mkdirSync(path.join(resolveGroupFolderPath(group.folder), 'logs'), {
      recursive: true,
    });
    setRegisteredGroup(jid, group);
    groups[jid] = group;
  } catch (err) {
    logger.warn({ jid, err }, 'Group registration failed');
  }
}

export function _setRegisteredGroups(value: Groups) {
  groups = value;
}

export function getAvailableGroups(): AvailableGroup[] {
  return getAllChats()
    .filter((c) => c.is_group && c.jid !== '__group_sync__')
    .map((c) => ({
      jid: c.jid,
      name: c.name,
      lastActivity: c.last_message_time,
      isRegistered: Object.hasOwn(groups, c.jid),
    }));
}

function triggerFor(jid: string, group: RegisteredGroup) {
  if (group.isMain || group.requiresTrigger === false) return;
  const rules = loadSenderAllowlist();
  return (message: NewMessage) =>
    TRIGGER_PATTERN.test(message.content.trim()) &&
    (message.is_from_me || isTriggerAllowed(jid, message.sender, rules));
}

const PAGE_SIZE = 200;
export function pendingForGroup(jid: string, group: RegisteredGroup) {
  const trigger = triggerFor(jid, group);
  let cursor = cursors.delivered[jid] ?? initialMessageCursor();
  let context: NewMessage[] = [];
  for (;;) {
    const page = readMessagePage([jid], cursor, ASSISTANT_NAME, PAGE_SIZE);
    if (!trigger) return page;
    const index = page.messages.findIndex(trigger);
    if (index >= 0) {
      // Keep the trigger inside the page even when context crosses a boundary.
      const preceding = Math.min(context.length, PAGE_SIZE - index - 1);
      if (!preceding) return page;
      const batch = readMessagePage(
        [jid],
        cursor,
        ASSISTANT_NAME,
        PAGE_SIZE - preceding,
      );
      return {
        ...batch,
        messages: context.slice(-preceding).concat(batch.messages),
      };
    }
    if (!page.more) return { ...page, messages: [] };
    context = page.messages;
    cursor = page.cursor;
  }
}

function storeInbound(jid: string, message: NewMessage) {
  if (groups[jid] && !message.is_from_me && !message.is_bot_message) {
    const rules = loadSenderAllowlist();
    if (
      shouldDropMessage(jid, rules) &&
      !isSenderAllowed(jid, message.sender, rules)
    ) {
      if (rules.logDenied)
        logger.debug({ jid }, 'Dropped message from excluded sender');
      return;
    }
  }
  storeMessage(message);
}

async function typing(channel: Channel, jid: string, value: boolean) {
  try {
    await channel.setTyping?.(jid, value);
  } catch (err) {
    logger.warn({ jid, err }, 'Could not update typing indicator');
  }
}

function inbox(folder: string) {
  return path.join(resolveGroupIpcPath(folder), 'input');
}

function writeSnapshots(folder: string, main: boolean) {
  const tasks = getAllTasks().map(
    ({
      id,
      group_folder: groupFolder,
      prompt,
      schedule_type,
      schedule_value,
      status,
      next_run,
    }) => ({
      id,
      groupFolder,
      prompt,
      schedule_type,
      schedule_value,
      status,
      next_run,
    }),
  );
  writeTasksSnapshot(folder, main, tasks);
  writeGroupsSnapshot(
    folder,
    main,
    getAvailableGroups(),
    new Set(Object.keys(groups)),
  );
}

async function processChat(jid: string) {
  const group = groups[jid];
  const channel = findChannel(channels, jid);
  if (!group || !channel) return true;
  const { folder, isMain = false } = group;
  const { messages, cursor, more } = pendingForGroup(jid, group);
  const dir = inbox(folder);
  const recovery = recoverChatInput(dir);
  const prompts = [...recovery.messages];
  if (messages.length) prompts.push(formatMessages(messages, TIMEZONE));
  if (!prompts.length) return true;
  const imageAttachments = parseImageReferences(messages);

  // Reserve this page before yielding to the poller. Only replay when no
  // response has reached the channel, including its outbound queue.
  const previous = cursors.delivered[jid] ?? initialMessageCursor();
  if (messages.length) cursors.delivered[jid] = cursor;
  saveCursors();
  let accepted = false;
  let failed = false;
  let idle: ReturnType<typeof setTimeout> | undefined;
  function remember(id?: string) {
    if (!id || id === sessions[folder]) return;
    setSession(folder, id);
    sessions[folder] = id;
  }
  async function deliver(output: ContainerOutput) {
    remember(output.newSessionId);
    if (output.result) {
      const text = formatOutbound(output.result);
      if (text) {
        await channel!.sendMessage(jid, text);
        accepted = true;
      }
      clearTimeout(idle);
      idle = setTimeout(() => queue.closeStdin(jid), IDLE_TIMEOUT);
    }
    if (output.status === 'error') failed = true;
    else {
      if (more) queue.enqueueMessageCheck(jid);
      queue.notifyIdle(jid);
    }
  }

  await typing(channel, jid, true);
  try {
    writeSnapshots(folder, isMain);
    const result = await runContainerAgent(
      group,
      {
        prompt: prompts.join('\n'),
        sessionId: sessions[folder],
        groupFolder: folder,
        chatJid: jid,
        isMain,
        assistantName: ASSISTANT_NAME,
        imageAttachments: imageAttachments.length
          ? imageAttachments
          : undefined,
      },
      (proc, name) => queue.registerProcess(jid, proc, name, folder),
      deliver,
    );
    remember(result.newSessionId);
    failed ||= result.status === 'error';
  } catch (err) {
    failed = true;
    logger.error({ jid, err }, 'Chat processing failed');
  } finally {
    clearTimeout(idle);
    await typing(channel, jid, false);
  }
  if (failed && !accepted) {
    recovery.rollback();
    cursors.delivered[jid] = previous;
    saveCursors();
    return false;
  }
  recovery.accept();
  if (hasChatInput(dir)) queue.enqueueMessageCheck(jid);
  return true;
}

function dispatch(jid: string, messages: NewMessage[]) {
  const group = groups[jid];
  const channel = findChannel(channels, jid);
  if (!group || !channel) return;
  const trigger = triggerFor(jid, group);
  if (trigger && !messages.some(trigger)) return;
  const pending = pendingForGroup(jid, group);
  if (!pending.messages.length) return;
  if (!queue.sendMessage(jid, formatMessages(pending.messages, TIMEZONE))) {
    queue.enqueueMessageCheck(jid);
    return;
  }
  cursors.delivered[jid] = pending.cursor;
  saveCursors();
  if (pending.more) queue.enqueueMessageCheck(jid);
  void typing(channel, jid, true);
}

async function poll() {
  for (;;) {
    try {
      const page = readMessagePage(
        Object.keys(groups),
        cursors.seen,
        ASSISTANT_NAME,
      );
      const batches = new Map<string, NewMessage[]>();
      for (const message of page.messages) {
        const batch = batches.get(message.chat_jid) ?? [];
        batch.push(message);
        batches.set(message.chat_jid, batch);
      }
      for (const [jid, batch] of batches) dispatch(jid, batch);
      if (page.messages.length) {
        cursors.seen = page.cursor;
        saveCursors();
        if (page.more) continue;
      }
    } catch (err) {
      logger.error({ err }, 'Message polling failed');
    }
    await new Promise((resolve) => setTimeout(resolve, POLL_INTERVAL));
  }
}

async function sendMessage(jid: string, text: string) {
  const channel = findChannel(channels, jid);
  if (!channel) throw new Error('No channel for JID: ' + jid);
  if (text) await channel.sendMessage(jid, text);
}

async function shutdown() {
  await queue.shutdown(10000);
  await Promise.allSettled(channels.map((channel) => channel.disconnect()));
  process.exit(0);
}

async function main() {
  ensureContainerRuntimeRunning();
  cleanupOrphans();
  initDatabase();
  cursors = readCursors();
  saveCursors();
  sessions = getAllSessions();
  groups = getAllRegisteredGroups();
  const registeredGroups = () => groups;
  process.once('SIGTERM', shutdown);
  process.once('SIGINT', shutdown);

  for (const name of getRegisteredChannelNames()) {
    const channel = getChannelFactory(name)?.({
      onMessage: storeInbound,
      onChatMetadata: storeChatMetadata,
      registeredGroups,
    });
    if (!channel) continue;
    channels.push(channel);
    await channel.connect();
  }
  if (!channels.length) throw new Error('No channels connected');
  queue.setProcessMessagesFn(processChat);
  startSchedulerLoop({
    registeredGroups,
    getSessions: () => sessions,
    queue,
    onProcess: queue.registerProcess.bind(queue),
    sendMessage: (jid, text) => sendMessage(jid, formatOutbound(text)),
  });
  startIpcWatcher({
    registeredGroups,
    registerGroup,
    sendMessage,
    getAvailableGroups,
    writeGroupsSnapshot,
    syncGroups: async (force) => {
      await Promise.all(channels.map((channel) => channel.syncGroups?.(force)));
    },
  });
  for (const [jid, group] of Object.entries(groups)) {
    if (
      hasChatInput(inbox(group.folder)) ||
      pendingForGroup(jid, group).messages.length
    )
      queue.enqueueMessageCheck(jid);
  }
  await poll();
}

if (process.argv[1] && path.resolve(process.argv[1]) === import.meta.filename) {
  main().catch((err) => {
    logger.fatal({ err }, 'BioClaw failed to start');
    process.exit(1);
  });
}
