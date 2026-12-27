/**
 * Container Runner for NanoClaw
 * Spawns agent execution in containers and handles IPC
 */
import { ChildProcess, exec, spawn } from 'child_process';
import fs from 'fs';
import os from 'os';
import path from 'path';

import {
  CONTAINER_IMAGE,
  CONTAINER_MAX_OUTPUT_SIZE,
  CONTAINER_TIMEOUT,
  CTGOV_MCP_SERVER_PATH,
  DATA_DIR,
  DRUGBANK_DATA_PATH,
  DRUGBANK_MCP_SERVER_PATH,
  BIORXIV_MCP_SERVER_PATH,
  CDC_MCP_SERVER_PATH,
  CHEMBL_MCP_SERVER_PATH,
  EMA_MCP_SERVER_PATH,
  ENSEMBL_MCP_SERVER_PATH,
  EU_FILINGS_MCP_SERVER_PATH,
  STRINGDB_MCP_SERVER_PATH,
  REACTOME_MCP_SERVER_PATH,
  KEGG_MCP_SERVER_PATH,
  ALPHAFOLD_MCP_SERVER_PATH,
  PDB_MCP_SERVER_PATH,
  HPO_MCP_SERVER_PATH,
  GTEX_MCP_SERVER_PATH,
  GENEONTOLOGY_MCP_SERVER_PATH,
  DEPMAP_MCP_SERVER_PATH,
  GNOMAD_MCP_SERVER_PATH,
  CBIOPORTAL_MCP_SERVER_PATH,
  BINDINGDB_MCP_SERVER_PATH,
  GEO_MCP_SERVER_PATH,
  CLINPGX_MCP_SERVER_PATH,
  MONARCH_MCP_SERVER_PATH,
  JASPAR_MCP_SERVER_PATH,
  CLINVAR_MCP_SERVER_PATH,
  COSMIC_MCP_SERVER_PATH,
  GWAS_MCP_SERVER_PATH,
  HMDB_MCP_SERVER_PATH,
  OPENALEX_MCP_SERVER_PATH,
  NCBI_MCP_SERVER_PATH,
  FINANCIALS_MCP_SERVER_PATH,
  SEC_MCP_SERVER_PATH,
  PATENTS_MCP_SERVER_PATH,
  UNIPROT_MCP_SERVER_PATH,
  FDA_MCP_SERVER_PATH,
  MEDICAID_MCP_SERVER_PATH,
  MEDICARE_MCP_SERVER_PATH,
  NLM_MCP_SERVER_PATH,
  OPENTARGETS_MCP_SERVER_PATH,
  PUBCHEM_MCP_SERVER_PATH,
  GROUPS_DIR,
  IDLE_TIMEOUT,
  PUBMED_MCP_SERVER_PATH,
  TIMEZONE,
} from './config.js';
import { readEnvFile } from './env.js';
import { resolveGroupFolderPath, resolveGroupIpcPath } from './group-folder.js';
import { logger } from './logger.js';
import {
  CONTAINER_RUNTIME_BIN,
  readonlyMountArgs,
  stopContainer,
} from './container-runtime.js';
import { validateAdditionalMounts } from './mount-security.js';
import { RegisteredGroup } from './types.js';

// Sentinel markers for robust output parsing (must match agent-runner)
const OUTPUT_START_MARKER = '---NANOCLAW_OUTPUT_START---';
const OUTPUT_END_MARKER = '---NANOCLAW_OUTPUT_END---';

export interface ContainerInput {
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

export interface ContainerOutput {
  status: 'success' | 'error';
  result: string | null;
  newSessionId?: string;
  error?: string;
}

interface VolumeMount {
  hostPath: string;
  containerPath: string;
  readonly: boolean;
}

const providers = [
  { envPath: FDA_MCP_SERVER_PATH, containerName: 'fda-mcp-server' },
  { envPath: CTGOV_MCP_SERVER_PATH, containerName: 'ctgov-mcp-server' },
  { envPath: PUBMED_MCP_SERVER_PATH, containerName: 'pubmed-mcp-server' },
  { envPath: DRUGBANK_MCP_SERVER_PATH, containerName: 'drugbank-mcp-server' },
  { envPath: EMA_MCP_SERVER_PATH, containerName: 'ema-mcp-server' },
  {
    envPath: OPENTARGETS_MCP_SERVER_PATH,
    containerName: 'opentargets-mcp-server',
  },
  { envPath: CHEMBL_MCP_SERVER_PATH, containerName: 'chembl-mcp-server' },
  { envPath: NLM_MCP_SERVER_PATH, containerName: 'nlm-mcp-server' },
  { envPath: CDC_MCP_SERVER_PATH, containerName: 'cdc-mcp-server' },
  { envPath: PUBCHEM_MCP_SERVER_PATH, containerName: 'pubchem-mcp-server' },
  { envPath: BIORXIV_MCP_SERVER_PATH, containerName: 'biorxiv-mcp-server' },
  { envPath: MEDICARE_MCP_SERVER_PATH, containerName: 'medicare-mcp-server' },
  { envPath: MEDICAID_MCP_SERVER_PATH, containerName: 'medicaid-mcp-server' },
  {
    envPath: EU_FILINGS_MCP_SERVER_PATH,
    containerName: 'eu-filings-mcp-server',
  },
  { envPath: ENSEMBL_MCP_SERVER_PATH, containerName: 'ensembl-mcp-server' },
  { envPath: UNIPROT_MCP_SERVER_PATH, containerName: 'uniprot-mcp-server' },
  { envPath: STRINGDB_MCP_SERVER_PATH, containerName: 'stringdb-mcp-server' },
  { envPath: REACTOME_MCP_SERVER_PATH, containerName: 'reactome-mcp-server' },
  { envPath: KEGG_MCP_SERVER_PATH, containerName: 'kegg-mcp-server' },
  {
    envPath: ALPHAFOLD_MCP_SERVER_PATH,
    containerName: 'alphafold-mcp-server',
  },
  { envPath: PDB_MCP_SERVER_PATH, containerName: 'pdb-mcp-server' },
  { envPath: HPO_MCP_SERVER_PATH, containerName: 'hpo-mcp-server' },
  { envPath: GTEX_MCP_SERVER_PATH, containerName: 'gtex-mcp-server' },
  {
    envPath: GENEONTOLOGY_MCP_SERVER_PATH,
    containerName: 'geneontology-mcp-server',
  },
  { envPath: DEPMAP_MCP_SERVER_PATH, containerName: 'depmap-mcp-server' },
  { envPath: GNOMAD_MCP_SERVER_PATH, containerName: 'gnomad-mcp-server' },
  {
    envPath: CBIOPORTAL_MCP_SERVER_PATH,
    containerName: 'cbioportal-mcp-server',
  },
  {
    envPath: BINDINGDB_MCP_SERVER_PATH,
    containerName: 'bindingdb-mcp-server',
  },
  { envPath: GEO_MCP_SERVER_PATH, containerName: 'geo-mcp-server' },
  { envPath: CLINPGX_MCP_SERVER_PATH, containerName: 'clinpgx-mcp-server' },
  { envPath: MONARCH_MCP_SERVER_PATH, containerName: 'monarch-mcp-server' },
  { envPath: JASPAR_MCP_SERVER_PATH, containerName: 'jaspar-mcp-server' },
  { envPath: CLINVAR_MCP_SERVER_PATH, containerName: 'clinvar-mcp-server' },
  { envPath: COSMIC_MCP_SERVER_PATH, containerName: 'cosmic-mcp-server' },
  { envPath: GWAS_MCP_SERVER_PATH, containerName: 'gwas-mcp-server' },
  { envPath: HMDB_MCP_SERVER_PATH, containerName: 'hmdb-mcp-server' },
  { envPath: OPENALEX_MCP_SERVER_PATH, containerName: 'openalex-mcp-server' },
  { envPath: NCBI_MCP_SERVER_PATH, containerName: 'ncbi-mcp-server' },
  {
    envPath: FINANCIALS_MCP_SERVER_PATH,
    containerName: 'financials-mcp-server',
  },
  { envPath: SEC_MCP_SERVER_PATH, containerName: 'sec-mcp-server' },
];
function readSecrets(): Record<string, string> {
  return readEnvFile([
    'CLAUDE_CODE_OAUTH_TOKEN',
    'ANTHROPIC_API_KEY',
    'ANTHROPIC_BASE_URL',
    'ANTHROPIC_AUTH_TOKEN',
    'OPENALEX_API_KEY',
    'OPENALEX_MAILTO',
    'COSMIC_EMAIL',
    'COSMIC_PASSWORD',
    'NCBI_EMAIL',
    'FRED_API_KEY',
    'SEC_USER_AGENT',
    'USPTO_API_KEY',
    'PATENTS_GOOGLE_CLOUD_PROJECT',
    'PATENTS_GOOGLE_APPLICATION_CREDENTIALS',
    'PATENTS_BIGQUERY_MAX_BYTES_BILLED',
  ]);
}

function sessionDirectory(folder: string) {
  const dir = path.join(DATA_DIR, 'sessions', folder, '.claude');
  fs.mkdirSync(dir, { recursive: true });
  const settings = path.join(dir, 'settings.json');
  if (!fs.existsSync(settings)) {
    const env = {
      CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS: '1',
      CLAUDE_CODE_ADDITIONAL_DIRECTORIES_CLAUDE_MD: '1',
      CLAUDE_CODE_DISABLE_AUTO_MEMORY: '0',
    };
    fs.writeFileSync(settings, JSON.stringify({ env }, null, 2) + '\n');
  }
  const skills = path.resolve('container', 'skills');
  if (fs.existsSync(skills)) {
    for (const name of fs.readdirSync(skills)) {
      const source = path.join(skills, name);
      if (fs.statSync(source).isDirectory())
        fs.cpSync(source, path.join(dir, 'skills', name), { recursive: true });
    }
  }
  const { APIFY_TOKEN } = readEnvFile(['APIFY_TOKEN']);
  if (APIFY_TOKEN)
    fs.writeFileSync(
      path.join(dir, '.env'),
      'APIFY_TOKEN=' + APIFY_TOKEN + '\n',
      { mode: 0o600 },
    );
  return dir;
}

function mountsFor(group: RegisteredGroup, main: boolean): VolumeMount[] {
  const mounts: VolumeMount[] = [];
  function mount(hostPath: string, containerPath: string, readonly = true) {
    mounts.push({ hostPath, containerPath, readonly });
  }

  const { folder } = group;
  const globalDir = path.join(GROUPS_DIR, 'global');
  if (main) {
    mount(process.cwd(), '/workspace/project');
    if (fs.existsSync(path.resolve('.env')))
      mount('/dev/null', '/workspace/project/.env');
  } else if (fs.existsSync(globalDir)) mount(globalDir, '/workspace/global');
  mount(resolveGroupFolderPath(folder), '/workspace/group', false);
  const session = sessionDirectory(folder);
  mount(session, '/home/node/.claude', false);

  // The Gmail integration needs write access for OAuth refreshes.
  const gmail = path.join(os.homedir(), '.gmail-mcp');
  if (fs.existsSync(gmail)) mount(gmail, '/home/node/.gmail-mcp', false);

  const ipc = resolveGroupIpcPath(folder);
  for (const dir of ['messages', 'tasks', 'input'])
    fs.mkdirSync(path.join(ipc, dir), { recursive: true });
  fs.rmSync(path.join(ipc, 'input', '_close'), { force: true });
  mount(ipc, '/workspace/ipc', false);

  const runner = path.resolve('container', 'agent-runner', 'src');
  const copy = path.join(path.dirname(session), 'agent-runner-src');
  if (fs.existsSync(runner)) fs.cpSync(runner, copy, { recursive: true });
  mount(copy, '/app/src', false);

  for (const { envPath, containerName } of providers) {
    if (envPath && fs.existsSync(envPath))
      mount(envPath, '/opt/' + containerName);
  }
  if (PATENTS_MCP_SERVER_PATH) {
    const source = path.join(
      PATENTS_MCP_SERVER_PATH,
      'src',
      'patent_mcp_server',
    );
    if (fs.existsSync(path.join(source, '__main__.py')))
      mount(source, '/opt/patents-mcp-server/src/patent_mcp_server');
    else
      logger.warn(
        'Patents checkout unavailable. Using the bundled server if present.',
      );
  }
  if (DRUGBANK_DATA_PATH) {
    if (!fs.existsSync(path.join(DRUGBANK_DATA_PATH, 'drugbank.db')))
      throw new Error('DRUGBANK_DATA_PATH must contain drugbank.db');
    mount(DRUGBANK_DATA_PATH, '/opt/drugbank-data');
  }
  const extra = group.containerConfig?.additionalMounts;
  if (extra) mounts.push(...validateAdditionalMounts(extra, group.name, main));
  return mounts;
}

function commandArgs(name: string, mounts: VolumeMount[]) {
  const args = ['run', '-i', '--rm', '--name', name, '-e', 'TZ=' + TIMEZONE];
  const uid = process.getuid?.(),
    gid = process.getgid?.();
  if (uid && uid !== 1000 && gid !== undefined)
    args.push('--user', uid + ':' + gid, '-e', 'HOME=/home/node');
  for (const { hostPath, containerPath, readonly } of mounts) {
    args.push(
      ...(readonly
        ? readonlyMountArgs(hostPath, containerPath)
        : ['-v', hostPath + ':' + containerPath]),
    );
  }
  return [...args, CONTAINER_IMAGE];
}

function decode(text: string): ContainerOutput {
  const output = JSON.parse(text);
  if (
    !['success', 'error'].includes(output?.status) ||
    (output.result !== null && typeof output.result !== 'string') ||
    (output.newSessionId !== undefined &&
      typeof output.newSessionId !== 'string')
  )
    throw new Error('Invalid container output');
  return output;
}

// Ignore ordinary stdout between frames and retain split markers across reads.
class Frames {
  private buffer = '';
  private inside = false;

  *read(chunk: string) {
    this.buffer += chunk;
    while (true) {
      const marker = this.inside ? OUTPUT_END_MARKER : OUTPUT_START_MARKER;
      const index = this.buffer.indexOf(marker);
      if (
        this.inside &&
        (index < 0 ? this.buffer.length : index) > CONTAINER_MAX_OUTPUT_SIZE
      )
        throw new Error('Container output exceeds the size limit');
      if (index < 0) {
        if (!this.inside) this.buffer = this.buffer.slice(1 - marker.length);
        return;
      }
      const frame = this.buffer.slice(0, index);
      this.buffer = this.buffer.slice(index + marker.length);
      this.inside = !this.inside;
      if (!this.inside) yield decode(frame);
    }
  }

  get incomplete() {
    return this.inside;
  }
}

type Delivery = (output: ContainerOutput) => Promise<void>;

export async function runContainerAgent(
  group: RegisteredGroup,
  input: ContainerInput,
  onProcess: (proc: ChildProcess, containerName: string) => void,
  onOutput?: Delivery,
): Promise<ContainerOutput> {
  const started = Date.now();
  const name =
    'nanoclaw-' + group.folder.replace(/[^a-zA-Z0-9-]/g, '-') + '-' + started;
  const logs = path.join(resolveGroupFolderPath(group.folder), 'logs');
  fs.mkdirSync(logs, { recursive: true });
  const args = commandArgs(name, mountsFor(group, input.isMain));
  const payload = JSON.stringify({ ...input, secrets: readSecrets() });
  const child = spawn(CONTAINER_RUNTIME_BIN, args, {
    stdio: ['pipe', 'pipe', 'pipe'],
  });
  const frames = new Frames();
  let last: ContainerOutput | undefined;
  let newSessionId: string | undefined;
  let failure: string | undefined;
  let stdout = '',
    stderr = '';
  let deliveries = Promise.resolve();
  let deliveryFailed = false;
  let timedOut = false;
  let stopping = false;
  const timeoutMs = Math.max(
    group.containerConfig?.timeout || CONTAINER_TIMEOUT,
    IDLE_TIMEOUT + 30000,
  );
  const timer = setTimeout(() => {
    timedOut = true;
    stop();
  }, timeoutMs);

  function stop() {
    if (stopping) return;
    stopping = true;
    clearTimeout(timer);
    exec(stopContainer(name), { timeout: 15000 }, (err) => {
      if (err) child.kill('SIGKILL');
    });
  }
  function fail(message: string, err: unknown) {
    failure ??= message;
    logger.error({ name, err }, message);
    stop();
  }

  child.stdin.on('error', (err) =>
    logger.warn({ name, err }, 'Failed to write container input'),
  );
  child.stderr.setEncoding('utf8').on('data', (text: string) => {
    stderr = (stderr + text).slice(-CONTAINER_MAX_OUTPUT_SIZE);
    logger.debug({ name }, text.trim());
  });
  child.stdout.setEncoding('utf8').on('data', (text: string) => {
    if (failure) return;
    if (!onOutput) stdout = (stdout + text).slice(-CONTAINER_MAX_OUTPUT_SIZE);
    try {
      for (const output of frames.read(text)) {
        last = output;
        if (output.newSessionId) newSessionId = output.newSessionId;
        if (!onOutput) continue;
        if (!stopping) timer.refresh();
        deliveries = deliveries.then(async () => {
          if (deliveryFailed) return;
          try {
            await onOutput(output);
          } catch (err) {
            deliveryFailed = true;
            fail('Failed to deliver container output', err);
          }
        });
      }
    } catch (err) {
      fail('Failed to parse streamed output', err);
    }
  });

  // Wait for queued deliveries even on exit failure so the caller can decide
  // whether replay would duplicate an already accepted message.
  const exit = new Promise<number | null>((resolve) => {
    child.once('close', resolve);
    child.once('error', (err) => {
      failure = 'Container spawn error: ' + err.message;
      resolve(null);
    });
  });
  onProcess(child, name);
  child.stdin.end(payload);
  const code = await exit;
  stopping = true;
  clearTimeout(timer);
  await deliveries;
  if (frames.incomplete) failure ??= 'Incomplete container output';
  if (timedOut) {
    if (!onOutput || !last) failure ??= 'Container timed out';
  } else if (code !== 0)
    failure ??=
      'Container exited with code ' + code + ': ' + stderr.slice(-200);
  if (!failure && !last && !onOutput && stdout.trim()) {
    try {
      last = decode(stdout.trim().split('\n').at(-1)!);
    } catch {
      failure = 'Failed to parse container output';
    }
  }
  if (!last) failure ??= 'Container exited without output';

  const summary = {
    name,
    code,
    timedOut,
    durationMs: Date.now() - started,
    received: !!last,
    status: failure ? 'error' : last?.status,
  };
  const stamp = new Date(started).toISOString().replace(/[:.]/g, '-');
  try {
    fs.writeFileSync(
      path.join(logs, 'container-' + stamp + '.log'),
      JSON.stringify(summary) + '\n',
    );
  } catch (err) {
    logger.warn({ name, err }, 'Could not write container log');
  }
  if (failure)
    return { status: 'error', result: null, error: failure, newSessionId };
  return onOutput ? { status: 'success', result: null, newSessionId } : last!;
}

function snapshot(folder: string, name: string, data: unknown) {
  const dir = resolveGroupIpcPath(folder);
  fs.mkdirSync(dir, { recursive: true });
  fs.writeFileSync(path.join(dir, name), JSON.stringify(data, null, 2));
}

export function writeTasksSnapshot<T extends { groupFolder: string }>(
  folder: string,
  main: boolean,
  tasks: T[],
) {
  snapshot(
    folder,
    'current_tasks.json',
    main ? tasks : tasks.filter((t) => t.groupFolder === folder),
  );
}

export interface AvailableGroup {
  jid: string;
  name: string;
  lastActivity: string;
  isRegistered: boolean;
}

export function writeGroupsSnapshot(
  folder: string,
  main: boolean,
  groups: AvailableGroup[],
  _registeredJids: Set<string>,
) {
  snapshot(folder, 'available_groups.json', {
    groups: main ? groups : [],
    lastSync: new Date().toISOString(),
  });
}
