import '../src/channels/index.js';
import { getRegisteredChannelNames } from '../src/channels/registry.js';
import { emitStatus } from './status.js';

export async function run(): Promise<void> {
  const names = getRegisteredChannelNames();
  emitStatus('CHANNELS', {
    CHANNELS: names.toSorted().join(', '),
    COUNT: names.length,
  });
}
