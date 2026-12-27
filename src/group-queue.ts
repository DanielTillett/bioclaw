import type { ChildProcess } from 'child_process';
import { randomUUID } from 'crypto';
import fs from 'fs';
import path from 'path';

import { MAX_CONCURRENT_CONTAINERS } from './config.js';
import { resolveGroupIpcPath } from './group-folder.js';
import { logger } from './logger.js';

interface Run {
  task?: string;
  idle: boolean;
  inbox?: string;
  container?: string;
}

class Group {
  run?: Run;
  messages = false;
  tasks = new Map<string, () => Promise<void>>();
  failures = 0;
  retry?: ReturnType<typeof setTimeout>;
}

export class GroupQueue {
  private groups = new Map<string, Group>();
  // Insertion order gives each waiting group a turn, regardless of its backlog.
  private ready = new Set<string>();
  private active = 0;
  private closed = false;
  private processMessages?: (jid: string) => Promise<boolean>;

  setProcessMessagesFn(fn: (jid: string) => Promise<boolean>) {
    this.processMessages = fn;
  }

  private group(jid: string) {
    const group = this.groups.get(jid) ?? new Group();
    this.groups.set(jid, group);
    return group;
  }

  enqueueMessageCheck(jid: string) {
    if (this.closed) return;
    const group = this.group(jid);
    clearTimeout(group.retry);
    group.messages = true;
    this.schedule(jid, group);
  }

  enqueueTask(jid: string, id: string, fn: () => Promise<void>) {
    if (this.closed) return;
    const group = this.group(jid);
    if (group.run?.task === id || group.tasks.has(id)) return;
    group.tasks.set(id, fn);
    this.schedule(jid, group);
  }

  private schedule(jid: string, group: Group) {
    if (this.closed) return;
    if (group.run) {
      if (
        group.run.idle &&
        (group.tasks.size || (group.run.task === undefined && group.messages))
      )
        this.closeStdin(jid);
      return;
    }
    if (group.tasks.size || group.messages) this.ready.add(jid);
    while (this.ready.size && this.active < MAX_CONCURRENT_CONTAINERS) {
      const next = this.ready.values().next().value!;
      this.ready.delete(next);
      void this.run(next, this.groups.get(next)!);
    }
  }

  private async run(jid: string, group: Group) {
    const task = group.tasks.keys().next().value;
    group.run = { task, idle: false };
    this.active++;
    try {
      if (task !== undefined) {
        const execute = group.tasks.get(task)!;
        group.tasks.delete(task);
        await execute();
      } else {
        group.messages = false;
        const ok = await this.processMessages?.(jid);
        if (ok === false) this.retry(jid, group);
        else group.failures = 0;
      }
    } catch (err) {
      logger.error({ jid, task, err }, 'Group processing failed');
      if (task === undefined) this.retry(jid, group);
    } finally {
      group.run = undefined;
      this.active--;
      this.schedule(jid, group);
    }
  }

  private retry(jid: string, group: Group) {
    if (this.closed || group.messages) return;
    if (group.failures === 5) {
      group.failures = 0;
      logger.error({ jid }, 'Leaving messages pending until the next arrival');
      return;
    }
    const delay = 5000 * 2 ** group.failures++;
    group.retry = setTimeout(() => this.enqueueMessageCheck(jid), delay);
  }

  registerProcess(
    jid: string,
    _proc: ChildProcess,
    name: string,
    folder?: string,
  ) {
    const run = this.groups.get(jid)?.run;
    if (!run) return;
    run.container = name;
    if (folder) run.inbox = path.join(resolveGroupIpcPath(folder), 'input');
  }

  notifyIdle(jid: string) {
    const group = this.groups.get(jid);
    if (!group?.run) return;
    group.run.idle = true;
    this.schedule(jid, group);
  }

  sendMessage(jid: string, text: string): boolean {
    const run = this.groups.get(jid)?.run;
    if (!run?.inbox || run.task !== undefined || this.closed) return false;
    try {
      fs.mkdirSync(run.inbox, { recursive: true });
      const file = path.join(
        run.inbox,
        Date.now() + '-' + randomUUID() + '.json',
      );
      fs.writeFileSync(
        file + '.tmp',
        JSON.stringify({ type: 'message', text }),
      );
      fs.renameSync(file + '.tmp', file);
      run.idle = false;
      return true;
    } catch (err) {
      logger.warn({ jid, err }, 'Could not forward chat input');
      return false;
    }
  }

  closeStdin(jid: string) {
    const run = this.groups.get(jid)?.run;
    if (!run?.inbox) return;
    try {
      fs.mkdirSync(run.inbox, { recursive: true });
      fs.writeFileSync(path.join(run.inbox, '_close'), '');
      run.inbox = undefined;
    } catch (err) {
      logger.warn({ jid, err }, 'Could not signal container shutdown');
    }
  }

  async shutdown(_gracePeriodMs: number) {
    this.closed = true;
    for (const group of this.groups.values()) clearTimeout(group.retry);
    logger.info({ active: this.active }, 'Detached active containers');
  }
}
