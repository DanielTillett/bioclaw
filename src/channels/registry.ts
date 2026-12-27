import type {
  Channel,
  OnChatMetadata,
  OnInboundMessage,
  RegisteredGroup,
} from '../types.js';

export interface ChannelOpts {
  onMessage: OnInboundMessage;
  onChatMetadata: OnChatMetadata;
  registeredGroups: () => Record<string, RegisteredGroup>;
}

export type ChannelFactory = (opts: ChannelOpts) => Channel | null;

const factories = new Map<string, ChannelFactory>();

export function registerChannel(name: string, factory: ChannelFactory): void {
  factories.set(name, factory);
}

export function getChannelFactory(name: string): ChannelFactory | undefined {
  return factories.get(name);
}

export function getRegisteredChannelNames(): string[] {
  return Array.from(factories.keys());
}
