import { McpLogLevel } from '../types/index.js';

export interface McpLogMessage {
  level: McpLogLevel;
  logger?: string;
  data: unknown;
}

export interface McpLoggerConfig {
  minimumLevel: McpLogLevel;
  rateLimitPerSecond?: number;
  loggerName?: string;
}

/**
 * MCP-compliant logging service that sends log notifications
 * following the 2025-06-18 specification
 */
const levels: McpLogLevel[] = ['emergency', 'alert', 'critical', 'error', 'warning', 'notice', 'info', 'debug'];
const sensitive = /^(password|token|secret|key|credential|authorization|cookie|session|api_?key|private_key|access_token|refresh_token)$/i;

function redact(data: unknown): unknown {
  if (!data || typeof data !== 'object') return data;
  if (Array.isArray(data)) return data.map(redact);
  return Object.fromEntries(Object.entries(data).map(([key, value]) =>
    [key, sensitive.test(key) ? '[REDACTED]' : redact(value)]));
}

export class McpLogger {
  private second = 0;
  private messagesThisSecond = 0;
  private callback?: (message: McpLogMessage) => void;
  private readonly settings: McpLoggerConfig;

  constructor(config: McpLoggerConfig = { minimumLevel: 'info' }) { this.settings = { ...config }; }
  setLevel(level: McpLogLevel) { this.settings.minimumLevel = level; }
  setNotificationCallback(callback: (message: McpLogMessage) => void) { this.callback = callback; }

  private log(level: McpLogLevel, message: string, data?: unknown) {
    const { minimumLevel, loggerName, rateLimitPerSecond = 10 } = this.settings;
    if (levels.indexOf(level) > levels.indexOf(minimumLevel)) return;
    const now = Math.floor(Date.now() / 1000);
    if (now !== this.second) {
      this.messagesThisSecond = 0;
      this.second = now;
    }
    if (this.messagesThisSecond >= rateLimitPerSecond) return;
    this.messagesThisSecond++;
    try {
      this.callback?.({ level, logger: loggerName, data: redact({ message, timestamp: new Date().toISOString(), ...data as object }) });
    } catch (error) {
      process.stderr.write(`Failed to send MCP log notification: ${error}\n`);
    }
  }

  info(message: string, data?: unknown) { this.log('info', message, data); }
  error(message: string, data?: unknown) { this.log('error', message, data); }
  debug(message: string, data?: unknown) { this.log('debug', message, data); }
  getStats() {
    const { minimumLevel, loggerName, rateLimitPerSecond = 10 } = this.settings;
    return { minimumLevel, loggerName, rateLimitPerSecond, messagesThisSecond: this.messagesThisSecond };
  }
}

export const mcpLogger = new McpLogger({ minimumLevel: 'info', loggerName: 'fda-mcp-server' });
