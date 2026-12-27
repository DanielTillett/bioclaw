import fs from 'node:fs';
import path from 'node:path';
import { McpServer } from '@modelcontextprotocol/sdk/server/mcp.js';
import { StdioServerTransport } from '@modelcontextprotocol/sdk/server/stdio.js';
import { z } from 'zod';
import { validateSchedule, validateUpdate } from './schedule.js';

const server = new McpServer({ name: 'nanoclaw', version: '1.0.0' });
const chatJid = process.env.NANOCLAW_CHAT_JID;
const groupFolder = process.env.NANOCLAW_GROUP_FOLDER;
const isMain = process.env.NANOCLAW_IS_MAIN === '1';
const ipc = '/workspace/ipc';
const snapshot = path.join(ipc, 'current_tasks.json');

function id() {
  return `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

function reply(text: string) {
  return { content: [{ type: 'text' as const, text }] };
}

function enqueue(type: string, fields: object, acknowledgement: string) {
  const directory = path.join(ipc, type === 'message' ? 'messages' : 'tasks');
  fs.mkdirSync(directory, { recursive: true });
  const file = path.join(directory, `${id()}.json`);
  const payload = { type, ...fields, timestamp: new Date().toISOString() };
  // The host picks up .json files as soon as they appear.
  fs.writeFileSync(file + '.tmp', JSON.stringify(payload, null, 2));
  fs.renameSync(file + '.tmp', file);
  return reply(acknowledgement);
}

server.tool(
  'send_message',
  'Send a message immediately to this user or group. Call again for further progress updates.',
  {
    text: z.string().describe('Message to send'),
    sender: z
      .string()
      .optional()
      .describe(
        'Role name, e.g. Researcher. Uses a dedicated Telegram bot when available, otherwise a [Role] prefix.',
      ),
  },
  async ({ text, sender }) =>
    enqueue(
      'message',
      {
        chatJid,
        text,
        sender: sender || undefined,
        groupFolder,
      },
      'Message sent.',
    ),
);

const scheduleType = z.enum(['cron', 'interval', 'once']);
const scheduleValue = z
  .string()
  .describe(
    'Local cron expression (0 9 * * *), interval in milliseconds (300000), or local timestamp (2026-02-01T15:30:00) without an offset or Z.',
  );

server.tool(
  'schedule_task',
  `Schedule a recurring or one-off agent task with access to all tools. Returns its ID. Use update_task for changes.
Choose group for reminders or follow-ups that need the conversation history. Choose isolated for independent checks or reports and supply all context in the prompt. Ask the user if unsure.
The group receives the result by default. Specify when to notify the user, use send_message for immediate delivery or wrap private output in <internal> tags to suppress it. All times are local.`,
  {
    prompt: z
      .string()
      .describe('Instructions for the task, including when to send a message.'),
    schedule_type: scheduleType,
    schedule_value: scheduleValue,
    context_mode: z.enum(['group', 'isolated']).default('group'),
    target_group_jid: z
      .string()
      .optional()
      .describe('Target JID for the main group only. Defaults to this chat.'),
  },
  async ({ target_group_jid, ...task }) => {
    const error = validateSchedule(task.schedule_type, task.schedule_value);
    if (error) return error;
    const taskId = `task-${id()}`;
    return enqueue(
      'schedule_task',
      {
        taskId,
        ...task,
        context_mode: task.context_mode || 'group',
        targetJid: isMain && target_group_jid ? target_group_jid : chatJid,
        createdBy: groupFolder,
      },
      `Task ${taskId} scheduled: ${task.schedule_type} - ${task.schedule_value}`,
    );
  },
);

interface Task {
  id: string;
  groupFolder: string;
  prompt: string;
  schedule_type: string;
  schedule_value: string;
  status: string;
  next_run: string | null;
}

function readSnapshot() {
  return fs.readFileSync(snapshot, 'utf8');
}

server.tool(
  'list_tasks',
  'List scheduled tasks for this group, or all groups from main.',
  {},
  async () => {
    try {
      const tasks: Task[] = fs.existsSync(snapshot)
        ? JSON.parse(readSnapshot())
        : [];
      const lines = tasks
        .filter((task) => isMain || task.groupFolder === groupFolder)
        .map(
          (task) =>
            `- [${task.id}] ${task.prompt.slice(0, 50)}... (${task.schedule_type}: ${task.schedule_value}) - ${task.status}, next: ${task.next_run || 'N/A'}`,
        );
      return reply(
        lines.length
          ? `Scheduled tasks:\n${lines.join('\n')}`
          : 'No scheduled tasks found.',
      );
    } catch (error) {
      return reply(
        `Error reading tasks: ${error instanceof Error ? error.message : String(error)}`,
      );
    }
  },
);

const taskIdSchema = z.string().describe('Scheduled task ID');
for (const [name, description, action] of [
  ['pause_task', 'Pause a scheduled task until resumed.', 'pause'],
  ['resume_task', 'Resume a paused task.', 'resume'],
  ['cancel_task', 'Cancel and delete a scheduled task.', 'cancellation'],
]) {
  server.tool(
    name,
    description,
    { task_id: taskIdSchema },
    async ({ task_id }) =>
      enqueue(
        name,
        { taskId: task_id, groupFolder, isMain },
        `Task ${task_id} ${action} requested.`,
      ),
  );
}

server.tool(
  'update_task',
  'Change only the supplied fields of a scheduled task. Supply a matching value when changing the schedule type.',
  {
    task_id: taskIdSchema,
    prompt: z.string().optional(),
    schedule_type: scheduleType.optional(),
    schedule_value: scheduleValue.optional(),
  },
  async (args) => {
    const error = validateUpdate(args, readSnapshot);
    if (error) return error;
    const { task_id, ...changes } = args;
    return enqueue(
      'update_task',
      {
        taskId: task_id,
        groupFolder,
        isMain: String(isMain),
        ...changes,
      },
      `Task ${task_id} update requested.`,
    );
  },
);

server.tool(
  'register_group',
  'Register a chat to receive replies. Only the main group can do this. Look up the JID in available_groups.json.',
  {
    jid: z
      .string()
      .describe(
        'Chat JID, e.g. 120363336345536173@g.us, tg:-1001234567890 or dc:1234567890123456',
      ),
    name: z.string().describe('Group display name'),
    folder: z
      .string()
      .describe(
        'Channel prefix and lowercase hyphenated name, e.g. whatsapp_family-chat or telegram_dev-team',
      ),
    trigger: z.string().describe('Trigger word, e.g. @Andy'),
  },
  async (group) => {
    if (!isMain)
      return {
        ...reply('Only the main group can register new groups.'),
        isError: true,
      };
    return enqueue(
      'register_group',
      group,
      `Group "${group.name}" registered. It will start receiving messages immediately.`,
    );
  },
);

await server.connect(new StdioServerTransport());
