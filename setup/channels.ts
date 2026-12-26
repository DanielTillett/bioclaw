import '../src/channels/index.js';
import { getRegisteredChannelNames } from '../src/channels/registry.js';
import { emitStatus } from './status.js';

export async function run(): Promise<void> {
  const channels = getRegisteredChannelNames().sort();
  emitStatus('CHANNELS', {
    CHANNELS: channels.join(', '),
    COUNT: channels.length,
  });
}
