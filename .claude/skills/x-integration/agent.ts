import { tool } from '@anthropic-ai/claude-agent-sdk';
import { randomUUID } from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { setTimeout as pause } from 'node:timers/promises';
import { z } from 'zod';

export interface SkillToolsContext {
  groupFolder: string;
  isMain: boolean;
}

const ipc = '/workspace/ipc';
const tweet_url = z.string().describe('Tweet URL or numeric ID');
const content = z.string().max(280);

function reply(text: string, isError: boolean) {
  return { content: [{ type: 'text' as const, text }], isError };
}

export function createXTools({ groupFolder, isMain }: SkillToolsContext) {
  async function request(type: string, args: object) {
    if (!isMain) return reply('Only the main group can interact with X.', true);
    const requestId = randomUUID();
    const task = {
      type,
      requestId,
      groupFolder,
      timestamp: new Date().toISOString(),
      ...args,
    };
    const file = path.join(ipc, 'tasks', requestId + '.json');
    fs.mkdirSync(path.dirname(file), { recursive: true });
    fs.writeFileSync(file + '.tmp', JSON.stringify(task));
    fs.renameSync(file + '.tmp', file);

    const result = path.join(ipc, 'x_results', requestId + '.json');
    // Give the host time to publish its own 120-second timeout result.
    const deadline = Date.now() + 125000;
    while (Date.now() < deadline) {
      if (!fs.existsSync(result)) {
        await pause(1000);
        continue;
      }
      try {
        const { message, success } = JSON.parse(
          fs.readFileSync(result, 'utf8'),
        );
        fs.unlinkSync(result);
        return reply(message, !success);
      } catch {
        return reply('Failed to read result', true);
      }
    }
    return reply('Request timed out', true);
  }

  return [
    tool('x_post', 'Post a tweet. Main group only.', { content }, (args) =>
      request('x_post', args),
    ),
    tool('x_like', 'Like a tweet. Main group only.', { tweet_url }, (args) =>
      request('x_like', { tweetUrl: args.tweet_url }),
    ),
    tool(
      'x_reply',
      'Reply to a tweet. Main group only.',
      { tweet_url, content },
      (args) =>
        request('x_reply', { tweetUrl: args.tweet_url, content: args.content }),
    ),
    tool(
      'x_retweet',
      'Retweet a post. Main group only.',
      { tweet_url },
      (args) => request('x_retweet', { tweetUrl: args.tweet_url }),
    ),
    tool(
      'x_quote',
      'Quote a tweet. Main group only.',
      { tweet_url, comment: content },
      (args) =>
        request('x_quote', { tweetUrl: args.tweet_url, comment: args.comment }),
    ),
  ];
}
