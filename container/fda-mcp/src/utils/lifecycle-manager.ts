import type { ConnectionState, LifecycleManager, ServerCapabilities } from '../types/lifecycle.js';

export class FdaLifecycleManager implements LifecycleManager {
  private state: ConnectionState = 'disconnected';

  getConnectionState() { return this.state; }
  updateConnectionState(state: ConnectionState) { this.state = state; }

  getServerCapabilities(): ServerCapabilities {
    return {
      tools: { listChanged: true },
      prompts: { listChanged: true },
      resources: { subscribe: true, listChanged: true },
      logging: {},
      completions: {},
      experimental: { progressNotifications: true, cancellationSupport: true, extendedMetadata: true }
    };
  }
}
