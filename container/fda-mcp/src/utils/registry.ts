import type { McpServer } from '@modelcontextprotocol/sdk/server/mcp.js';
import { logger } from '../logging/index.js';

interface Registrable {
  getName(): string;
  register(server: McpServer): void;
  clearCache?(requestId?: string): void;
  dispose?(): void;
}

export class Registry<T extends Registrable> {
  protected readonly entries = new Map<string, T>();

  constructor(items: T[]) {
    for (const item of items) this.register(item);
  }

  register(item: T) { this.entries.set(item.getName(), item); }
  get(name: string) { return this.entries.get(name); }

  registerAll(server: McpServer, enabled?: string[]) {
    for (const [name, item] of this.entries) {
      if (!enabled || enabled.includes(name)) item.register(server);
    }
  }

  private clean(action: (item: T) => void) {
    for (const [name, item] of this.entries) {
      try {
        action(item);
      } catch (error) {
        logger.error(`Could not clean up ${name}`, error as Error);
      }
    }
  }

  clearCaches(requestId?: string) { this.clean(item => item.clearCache?.(requestId)); }
  dispose() {
    this.clean(item => item.dispose?.());
    this.entries.clear();
  }
}
