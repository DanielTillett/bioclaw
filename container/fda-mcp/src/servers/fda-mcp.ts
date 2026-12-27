import { McpServer } from '@modelcontextprotocol/sdk/server/mcp.js';
import { config } from '../config/index.js';
import { logger } from '../logging/index.js';
import { mcpLogger } from '../logging/mcp-logger.js';
import { errorHandler } from '../errors/index.js';
import { registerDefaultTools, toolRegistry } from '../tools/index.js';
import { registerDefaultPrompts, promptRegistry } from '../prompts/index.js';
import { registerDefaultResources, resourceRegistry } from '../resources/index.js';
import { cacheService } from '../utils/cache.js';
import { apiRateLimiter, promptRateLimiter, toolRateLimiter } from '../utils/rate-limiter.js';
import { getOrangePurpleBookService } from '../services/orange-purple-book/index.js';
import { FdaLifecycleManager } from '../utils/lifecycle-manager.js';

export interface ServerStats {
  uptime: number;
  version: string;
  toolsRegistered: number;
  promptsRegistered: number;
  resourcesRegistered: number;
  cacheStats: Record<string, unknown>;
  memoryUsage: NodeJS.MemoryUsage;
  connectionState: string;
  protocolCompliance: string;
}

export class FdaMcpServer {
  private readonly started = Date.now();
  private readonly lifecycle = new FdaLifecycleManager();
  private readonly server: McpServer;
  private closing?: Promise<void>;

  constructor() {
    const { name, version } = config.getConfig();
    const { experimental, ...capabilities } = this.lifecycle.getServerCapabilities();
    this.server = new McpServer({
      name, version,
      description: 'FDA MCP Server for drug and device information lookup with comprehensive safety and regulatory intelligence'
    }, { capabilities: {
      ...capabilities,
      experimental: Object.fromEntries(Object.entries(experimental ?? {}).map(([key, enabled]) => [key, { enabled }]))
    } });

    const sdk = this.server.server;
    const { oninitialized, onclose } = sdk;
    sdk.oninitialized = () => {
      this.lifecycle.updateConnectionState('ready');
      oninitialized?.call(sdk);
    };
    sdk.onclose = () => {
      this.lifecycle.updateConnectionState('disconnected');
      onclose?.call(sdk);
    };
  }

  async initialize(): Promise<void> {
    this.lifecycle.updateConnectionState('initializing');
    try {
      config.validateConfig();
      logger.serverStart({ ...config.getConfig() });
      const level = config.getLogLevel();
      mcpLogger.setLevel(level === 'warn' ? 'warning' : level);
      mcpLogger.setNotificationCallback(message => {
        if (!this.server.isConnected()) return;
        this.server.sendLoggingMessage({ ...message }).catch(error => {
          process.stderr.write(`Failed to send MCP log notification: ${error}\n`);
        });
      });
      await registerDefaultTools(this.server);
      await registerDefaultPrompts(this.server);
      await registerDefaultResources(this.server);
      this.lifecycle.updateConnectionState('initialized');
      logger.serverReady();
    } catch (error) {
      this.lifecycle.updateConnectionState('disconnected');
      throw errorHandler.handleUnexpectedError(error, 'FdaMcpServer.initialize');
    }
  }

  getServer() { return this.server; }
  getUptime() { return Date.now() - this.started; }
  getVersion() { return config.getConfig().version; }

  getStats(): ServerStats {
    return {
      uptime: this.getUptime(),
      version: this.getVersion(),
      toolsRegistered: toolRegistry.tools.size,
      promptsRegistered: promptRegistry.prompts.size,
      resourcesRegistered: resourceRegistry.count(),
      cacheStats: { ...cacheService.getStats() },
      memoryUsage: process.memoryUsage(),
      connectionState: this.lifecycle.getConnectionState(),
      protocolCompliance: 'MCP 2025-06-18'
    };
  }

  async clearCaches(requestId?: string) {
    cacheService.clear(requestId);
    toolRegistry.clearCaches(requestId);
    promptRegistry.clearCaches(requestId);
  }

  shutdown(): Promise<void> {
    return this.closing ??= this.close();
  }

  private async close() {
    this.lifecycle.updateConnectionState('disconnected');
    logger.serverShutdown();
    try {
      await this.server.close();
    } finally {
      toolRegistry.dispose();
      promptRegistry.dispose();
      resourceRegistry.clear();
      cacheService.dispose();
      for (const limiter of [apiRateLimiter, promptRateLimiter, toolRateLimiter]) limiter.dispose();
      getOrangePurpleBookService().close();
    }
  }
}

export const fdaMcpServer = new FdaMcpServer();
