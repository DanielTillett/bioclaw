import fs from 'node:fs';
import path from 'node:path';
import { PassThrough } from 'node:stream';
import { text } from 'node:stream/consumers';
import { setTimeout as delay } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';
import {
  query,
  type HookCallback,
  type McpStdioServerConfig,
  type Options,
  type SDKUserMessage,
} from '@anthropic-ai/claude-agent-sdk';
import { splitServerEnv } from './server-env.js';

interface ContainerInput {
  prompt: string;
  sessionId?: string;
  groupFolder: string;
  chatJid: string;
  isMain: boolean;
  isScheduledTask?: boolean;
  assistantName?: string;
  secrets?: Record<string, string>;
  imageAttachments?: Array<{ relativePath: string; mediaType: string }>;
}

interface ContainerOutput {
  status: 'success' | 'error';
  result: string | null;
  newSessionId?: string;
  error?: string;
}

type ServerEnv = ReturnType<typeof splitServerEnv>;
const groupDir = '/workspace/group';
const inbox = '/workspace/ipc/input';
const closeFile = path.join(inbox, '_close');
const pollMs = 500;

function log(message: string) {
  console.error(`[agent-runner] ${message}`);
}

function errorText(error: unknown) {
  return error instanceof Error ? error.message : String(error);
}

function emit(output: ContainerOutput) {
  // Escape delimiters inside JSON strings without changing the decoded reply.
  const json = JSON.stringify(output).replaceAll(
    '---NANOCLAW_OUTPUT_',
    '\\u002d--NANOCLAW_OUTPUT_',
  );
  console.log(
    `---NANOCLAW_OUTPUT_START---\n${json}\n---NANOCLAW_OUTPUT_END---`,
  );
}

function sessionTitle(transcript: string, id: string): string | undefined {
  const file = path.join(path.dirname(transcript), 'sessions-index.json');
  if (!fs.existsSync(file)) return;
  try {
    const entries: { sessionId: string; summary: string }[] = JSON.parse(
      fs.readFileSync(file, 'utf8'),
    ).entries;
    return entries.find((entry) => entry.sessionId === id)?.summary;
  } catch (error) {
    log(`Failed to read sessions index: ${errorText(error)}`);
  }
}

interface TranscriptBlock {
  type: string;
  text?: string;
}

function transcriptLines(file: string, assistant: string) {
  const lines: string[] = [];
  for (const line of fs.readFileSync(file, 'utf8').split('\n')) {
    if (!line.trim()) continue;
    try {
      const { type, message } = JSON.parse(line);
      if (type !== 'user' && type !== 'assistant') continue;
      const content = message?.content;
      const body = Array.isArray(content)
        ? content
            .map((part: TranscriptBlock) =>
              type === 'user' || part.type === 'text' ? part.text : '',
            )
            .join('')
        : type === 'user' && typeof content === 'string'
          ? content
          : '';
      if (!body) continue;
      const excerpt = body.length > 2000 ? body.slice(0, 2000) + '...' : body;
      lines.push(`**${type === 'user' ? 'User' : assistant}**: ${excerpt}`);
    } catch {
      // A transcript may end in a partially written record.
    }
  }
  return lines;
}

function archive(assistant?: string): HookCallback {
  return async ({ transcript_path: file, session_id: id }) => {
    if (!file || !fs.existsSync(file)) return {};
    try {
      const messages = transcriptLines(file, assistant || 'Assistant');
      if (!messages.length) return {};
      const title = sessionTitle(file, id);
      const now = new Date();
      const slug = title
        ? title
            .toLowerCase()
            .replace(/[^a-z0-9]+/g, '-')
            .replace(/^-|-$/g, '')
            .slice(0, 50)
        : 'conversation-' + now.toTimeString().slice(0, 5).replace(':', '');
      const directory = path.join(groupDir, 'conversations');
      const target = path.join(
        directory,
        `${now.toISOString().slice(0, 10)}-${slug}.md`,
      );
      const stamp = now.toLocaleString('en-US', {
        month: 'short',
        day: 'numeric',
        hour: 'numeric',
        minute: '2-digit',
        hour12: true,
      });
      fs.mkdirSync(directory, { recursive: true });
      const sections = [
        `# ${title || 'Conversation'}`,
        `Archived: ${stamp}`,
        '---',
        ...messages,
      ];
      fs.writeFileSync(target, sections.join('\n\n') + '\n');
      log(`Archived conversation to ${target}`);
    } catch (error) {
      log(`Failed to archive transcript: ${errorText(error)}`);
    }
    return {};
  };
}

const sanitiseBash: HookCallback = async (input) => {
  if (!('tool_input' in input)) return {};
  const args = input.tool_input as { command?: string };
  if (!args?.command) return {};
  const command =
    'unset ANTHROPIC_API_KEY CLAUDE_CODE_OAUTH_TOKEN 2>/dev/null; ' +
    args.command;
  return {
    hookSpecificOutput: {
      hookEventName: 'PreToolUse',
      updatedInput: { ...args, command },
    },
  };
};

function registrations(input: ContainerInput, env: ServerEnv) {
  const { ncbiEnv, financialsEnv, secEnv, patentsEnv } = env;
  const patentsSource = [
    '/opt/patents-mcp-server/src',
    '/opt/mcp-bundled/patents-mcp-server/src',
  ].find((dir) =>
    fs.existsSync(path.join(dir, 'patent_mcp_server/__main__.py')),
  );

  const allowedTools = [
    'Bash',
    'Read',
    'Write',
    'Edit',
    'Glob',
    'Grep',
    'WebSearch',
    'WebFetch',
    'Task',
    'TaskOutput',
    'TaskStop',
    'TeamCreate',
    'TeamDelete',
    'SendMessage',
    'TodoWrite',
    'ToolSearch',
    'Skill',
    'NotebookEdit',
    'mcp__nanoclaw__*',
  ];
  const mcpServers: Record<string, McpStdioServerConfig> = {
    nanoclaw: {
      command: 'node',
      args: [fileURLToPath(new URL('./ipc-mcp-stdio.js', import.meta.url))],
      env: {
        NANOCLAW_CHAT_JID: input.chatJid,
        NANOCLAW_GROUP_FOLDER: input.groupFolder,
        NANOCLAW_IS_MAIN: input.isMain ? '1' : '0',
      },
    },
  };

  // Keep every permission visible to the host even when a mount is absent.
  function nodeServer(
    mask: `mcp__${string}__*`,
    file: string,
    settings: Record<string, string> = {},
  ) {
    allowedTools.push(mask);
    if (!fs.existsSync(file)) return;
    const name = mask.split('__')[1];
    mcpServers[name] = { command: 'node', args: [file], env: settings };
  }

  allowedTools.push('mcp__fda__*');
  if (fs.existsSync('/tmp/fda-mcp-server/build/index.js')) {
    mcpServers.fda = {
      command: 'sh',
      args: ['-c', 'cd /tmp/fda-mcp-server && exec node build/index.js'],
      env: {},
    };
  }
  nodeServer('mcp__ctgov__*', '/tmp/ctgov-mcp-server/build/index.js');
  nodeServer('mcp__pubmed__*', '/tmp/pubmed-mcp-server/build/index.js');
  nodeServer('mcp__drugbank__*', '/tmp/drugbank-mcp-server/build/index.js');
  nodeServer('mcp__ema__*', '/tmp/ema-mcp-server/build/index.js');
  nodeServer(
    'mcp__opentargets__*',
    '/tmp/opentargets-mcp-server/build/index.js',
  );
  nodeServer('mcp__chembl__*', '/tmp/chembl-mcp-server/build/index.js');
  nodeServer('mcp__nlm__*', '/tmp/nlm-mcp-server/build/index.js');
  nodeServer('mcp__cdc__*', '/tmp/cdc-mcp-server/build/index.js');
  nodeServer('mcp__pubchem__*', '/tmp/pubchem-mcp-server/build/index.js');
  nodeServer('mcp__biorxiv__*', '/tmp/biorxiv-mcp-server/build/index.js');
  nodeServer('mcp__medicare__*', '/tmp/medicare-mcp-server/build/index.js');
  nodeServer('mcp__medicaid__*', '/tmp/medicaid-mcp-server/build/index.js');
  nodeServer('mcp__eu_filings__*', '/tmp/eu-filings-mcp-server/build/index.js');
  nodeServer('mcp__ensembl__*', '/tmp/ensembl-mcp-server/build/index.js');
  nodeServer('mcp__uniprot__*', '/tmp/uniprot-mcp-server/build/index.js');
  nodeServer('mcp__stringdb__*', '/tmp/stringdb-mcp-server/build/index.js');
  nodeServer('mcp__reactome__*', '/tmp/reactome-mcp-server/build/index.js');
  nodeServer('mcp__kegg__*', '/tmp/kegg-mcp-server/build/index.js');
  nodeServer('mcp__alphafold__*', '/tmp/alphafold-mcp-server/build/index.js');
  nodeServer('mcp__pdb__*', '/tmp/pdb-mcp-server/build/index.js');
  nodeServer('mcp__hpo__*', '/tmp/hpo-mcp-server/build/index.js');
  nodeServer('mcp__gtex__*', '/tmp/gtex-mcp-server/build/index.js');
  nodeServer(
    'mcp__geneontology__*',
    '/tmp/geneontology-mcp-server/build/index.js',
  );
  nodeServer('mcp__depmap__*', '/tmp/depmap-mcp-server/build/index.js');
  nodeServer('mcp__gnomad__*', '/tmp/gnomad-mcp-server/build/index.js');
  nodeServer('mcp__cbioportal__*', '/tmp/cbioportal-mcp-server/build/index.js');
  nodeServer('mcp__bindingdb__*', '/tmp/bindingdb-mcp-server/build/index.js');
  nodeServer('mcp__geo__*', '/tmp/geo-mcp-server/build/index.js', ncbiEnv);

  allowedTools.push(
    'mcp__ncbi__*',
    'mcp__financials__*',
    'mcp__sec__*',
    'mcp__patents__*',
  );
  if (fs.existsSync('/tmp/ncbi-mcp-server/build/index.js')) {
    Object.assign(mcpServers, {
      ncbi: {
        command: 'node',
        args: ['/tmp/ncbi-mcp-server/build/index.js'],
        env: ncbiEnv,
      },
    });
  }
  if (fs.existsSync('/tmp/financials-mcp-server/build/index.js')) {
    Object.assign(mcpServers, {
      financials: {
        command: 'node',
        args: ['/tmp/financials-mcp-server/build/index.js'],
        env: financialsEnv,
      },
    });
  }
  if (fs.existsSync('/tmp/sec-mcp-server/build/index.js')) {
    Object.assign(mcpServers, {
      sec: {
        command: 'node',
        args: ['/tmp/sec-mcp-server/build/index.js'],
        env: secEnv,
      },
    });
  }
  if (patentsSource) {
    mcpServers.patents = {
      command: '/opt/patents/venv/bin/python',
      args: ['-B', '-P', '-m', 'patent_mcp_server'],
      env: { ...patentsEnv, PYTHONPATH: patentsSource },
    };
  }
  nodeServer('mcp__clinpgx__*', '/tmp/clinpgx-mcp-server/build/index.js');
  nodeServer('mcp__monarch__*', '/tmp/monarch-mcp-server/build/index.js');
  nodeServer('mcp__jaspar__*', '/tmp/jaspar-mcp-server/build/index.js');
  nodeServer(
    'mcp__clinvar__*',
    '/tmp/clinvar-mcp-server/build/index.js',
    ncbiEnv,
  );
  nodeServer(
    'mcp__cosmic__*',
    '/tmp/cosmic-mcp-server/build/index.js',
    env.cosmicEnv,
  );
  nodeServer('mcp__gwas__*', '/tmp/gwas-mcp-server/build/index.js');
  nodeServer('mcp__hmdb__*', '/tmp/hmdb-mcp-server/build/index.js');
  nodeServer(
    'mcp__openalex__*',
    '/tmp/openalex-mcp-server/build/index.js',
    env.openalexEnv,
  );

  const host = env.sdkEnv.OLLAMA_HOST;
  nodeServer(
    'mcp__ollama__*',
    fileURLToPath(new URL('./ollama-mcp-stdio.js', import.meta.url)),
    host ? { OLLAMA_HOST: host } : {},
  );

  return { allowedTools, mcpServers };
}

interface Session {
  id?: string;
  resumeAt?: string;
}

function options(
  input: ContainerInput,
  env: ServerEnv,
  session: Session,
): Options {
  const sdkEnv = { ...env.sdkEnv };
  delete sdkEnv.OLLAMA_HOST;
  const globalFile = '/workspace/global/CLAUDE.md';
  const context =
    !input.isMain && fs.existsSync(globalFile)
      ? fs.readFileSync(globalFile, 'utf8')
      : '';
  const extra = '/workspace/extra';
  const directories = fs.existsSync(extra)
    ? fs
        .readdirSync(extra)
        .map((name) => path.join(extra, name))
        .filter((dir) => fs.statSync(dir).isDirectory())
    : [];
  return {
    cwd: groupDir,
    additionalDirectories: directories.length ? directories : undefined,
    resume: session.id,
    resumeSessionAt: session.resumeAt,
    systemPrompt: context
      ? { type: 'preset', preset: 'claude_code', append: context }
      : undefined,
    ...registrations(input, env),
    env: sdkEnv,
    permissionMode: 'bypassPermissions',
    allowDangerouslySkipPermissions: true,
    settingSources: ['project', 'user'],
    hooks: {
      PreCompact: [{ hooks: [archive(input.assistantName)] }],
      PreToolUse: [{ matcher: 'Bash', hooks: [sanitiseBash] }],
    },
  };
}

type Content = SDKUserMessage['message']['content'];

function images(input: ContainerInput) {
  const blocks: Array<
    Extract<Exclude<Content, string>[number], { type: 'image' }>
  > = [];
  for (const { relativePath, mediaType } of input.imageAttachments ?? []) {
    const mime = mediaType === 'image/jpg' ? 'image/jpeg' : mediaType;
    if (
      mime !== 'image/jpeg' &&
      mime !== 'image/png' &&
      mime !== 'image/gif' &&
      mime !== 'image/webp'
    ) {
      log('Skipping unsupported image type');
      continue;
    }
    const file = path.join(groupDir, relativePath);
    try {
      const data = fs.readFileSync(file, 'base64');
      blocks.push({
        type: 'image',
        source: { type: 'base64', media_type: mime, data },
      });
    } catch {
      log(`Failed to load image: ${file}`);
    }
  }
  return blocks;
}

function discard(file: string) {
  try {
    fs.unlinkSync(file);
  } catch {
    // The host may already have removed the file.
  }
}

function drain(input: ContainerInput): string[] {
  if (input.isScheduledTask) return [];
  const messages: string[] = [];
  try {
    fs.mkdirSync(inbox, { recursive: true });
    for (const name of fs.readdirSync(inbox).sort()) {
      if (!name.endsWith('.json')) continue;
      const file = path.join(inbox, name);
      try {
        const item = JSON.parse(fs.readFileSync(file, 'utf8'));
        fs.unlinkSync(file);
        if (item.type === 'message' && item.text) messages.push(item.text);
      } catch (error) {
        log(`Failed to process input file ${name}: ${errorText(error)}`);
        discard(file);
      }
    }
  } catch (error) {
    log(`IPC drain error: ${errorText(error)}`);
  }
  return messages;
}

async function waitForPrompt(input: ContainerInput) {
  for (;;) {
    const closing = fs.existsSync(closeFile);
    const batch = drain(input);
    // A final idle batch needs a new query. Leave its sentinel in place.
    if (batch.length) return batch.join('\n');
    if (closing) {
      discard(closeFile);
      return null;
    }
    await delay(pollMs);
  }
}

async function runTurn(
  input: ContainerInput,
  env: ServerEnv,
  session: Session,
  prompt: string,
) {
  // An open async iterable lets the SDK accept follow-ups while subagents run.
  const stream = new PassThrough({ objectMode: true });
  function send(content: Content) {
    stream.write({
      type: 'user',
      message: { role: 'user', content },
      parent_tool_use_id: null,
      session_id: '',
    } satisfies SDKUserMessage);
  }
  send(prompt);
  const attachments = images(input);
  if (attachments.length) send(attachments);

  let closed = false;
  const timer = setInterval(() => {
    // The host stops admitting messages before publishing _close.
    closed = fs.existsSync(closeFile);
    if (closed) discard(closeFile);
    for (const message of drain(input)) send(message);
    if (closed) {
      clearInterval(timer);
      stream.end();
    }
  }, pollMs);

  const active = new Set<string>();
  let messages = 0;
  let results = 0;
  let requestedWait = false;
  let newSessionId: string | undefined;
  let lastAssistant: string | undefined;
  try {
    for await (const event of query({
      prompt: stream,
      options: options(input, env, session),
    })) {
      const kind =
        event.type === 'system' ? `system/${event.subtype}` : event.type;
      log(`[msg #${++messages}] type=${kind}`);
      if (event.type === 'assistant' && event.uuid) lastAssistant = event.uuid;
      if (event.type === 'system') {
        if (event.subtype === 'init') {
          newSessionId = event.session_id;
          log(`Session initialized: ${newSessionId}`);
        }
        if (event.subtype === 'task_started') active.add(event.task_id);
        if (
          event.subtype === 'task_notification' &&
          ['completed', 'failed', 'cancelled', 'stopped'].includes(event.status)
        ) {
          active.delete(event.task_id);
        }
      }
      if (event.type !== 'result') continue;
      if (event.subtype !== 'success' || event.is_error) {
        throw new Error(
          `Agent query failed: ${event.subtype === 'success' ? 'is_error' : event.subtype}`,
        );
      }
      log(
        `Result #${++results}: subtype=${event.subtype} (activeTasks: ${active.size})`,
      );
      if (!closed && active.size && !requestedWait) {
        requestedWait = true;
        send(
          `[SYSTEM] You returned a result but you created ${active.size} subagent task(s). ` +
            'Use TaskOutput to wait for each task to complete, then synthesize and return the final answer. ' +
            'Do NOT return until all tasks are done.',
        );
        continue;
      }
      emit({ status: 'success', result: event.result || null, newSessionId });
    }
  } finally {
    clearInterval(timer);
    if (!closed) stream.end();
  }
  log(
    `Query done. Messages: ${messages}, results: ${results}, lastAssistantUuid: ${lastAssistant || 'none'}, closedDuringQuery: ${closed}`,
  );
  if (newSessionId) session.id = newSessionId;
  if (lastAssistant) session.resumeAt = lastAssistant;
  return closed;
}

async function main() {
  let input: ContainerInput;
  try {
    input = JSON.parse(await text(process.stdin));
    discard('/tmp/input.json');
    log(`Received input for group: ${input.groupFolder}`);
  } catch (error) {
    emit({
      status: 'error',
      result: null,
      error: `Failed to parse input: ${errorText(error)}`,
    });
    process.exitCode = 1;
    return;
  }

  const session: Session = { id: input.sessionId };
  const env = splitServerEnv(process.env, input.secrets);
  try {
    fs.mkdirSync(inbox, { recursive: true });
    let prompt: string | null = input.isScheduledTask
      ? `[SCHEDULED TASK - The following message was sent automatically and is not coming directly from the user or group.]\n\n${input.prompt}`
      : [input.prompt, ...drain(input)].join('\n');

    while (prompt !== null) {
      log(
        `Starting query (session: ${session.id || 'new'}, resumeAt: ${session.resumeAt || 'latest'})...`,
      );
      const closed = await runTurn(input, env, session, prompt);
      // Sending an idle marker after close would restart the host's idle timer.
      if (closed) {
        log('Close sentinel consumed during query, exiting');
        return;
      }
      emit({ status: 'success', result: null, newSessionId: session.id });
      log('Query ended, waiting for next IPC message...');
      prompt = await waitForPrompt(input);
    }
  } catch (error) {
    const reason = errorText(error);
    log(`Agent error: ${reason}`);
    emit({
      status: 'error',
      result: null,
      newSessionId: session.id,
      error: reason,
    });
    process.exit(1);
  }
}

await main();
