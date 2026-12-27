import { LogLevel } from '../types/index.js';
import { config } from '../config/index.js';

export interface LogEntry {
  timestamp: string;
  level: LogLevel;
  message: string;
  component?: string;
  requestId?: string;
  data?: Record<string, unknown>;
  error?: Error;
}

export interface LogContext {
  component?: string;
  requestId?: string;
  userId?: string;
  operation?: string;
}

const levels: LogLevel[] = ['error', 'warn', 'info', 'debug'];
type Data = Record<string, unknown>;

export class Logger {
  private static instance?: Logger;
  private constructor() {}
  static getInstance() { return this.instance ??= new Logger(); }

  private write(level: LogLevel, message: string, data?: Data, context?: LogContext, error?: Error) {
    if (levels.indexOf(level) > levels.indexOf(config.getLogLevel())) return;
    const timestamp = new Date().toISOString();
    const { requestId, component } = context ?? {};
    if (!config.isDevelopment()) {
      process.stderr.write(JSON.stringify({ timestamp, level, message, data, ...context, error: error?.message }) + '\n');
      return;
    }
    const prefix = (component ? `[${component}]` : '') + (requestId ? `{${requestId.slice(0, 8)}}` : '');
    const info = data && Object.keys(data).length ? `\n  Data: ${JSON.stringify(data, null, 2)}` : '';
    const failure = error ? `\n  Error: ${error.stack || error.message}` : '';
    process.stderr.write(`${timestamp} ${level.toUpperCase()} ${prefix} ${message}${info}${failure}\n`);
  }

  error(message: string, error?: Error, context?: LogContext) { this.write('error', message, undefined, context, error); }
  warn(message: string, data?: Data, context?: LogContext) { this.write('warn', message, data, context); }
  info(message: string, data?: Data, context?: LogContext) { this.write('info', message, data, context); }
  debug(message: string, data?: Data, context?: LogContext) { this.write('debug', message, data, context); }

  response(status: number, requestId: string, duration: number, size?: number) {
    if (config.isRequestLoggingEnabled()) this.info(`Response ${status}`,
      { duration: `${duration}ms`, size: size ? `${size} bytes` : undefined }, { component: 'HTTP', requestId });
  }

  apiCall(endpoint: string, params: Data, requestId: string) {
    this.debug('FDA API call', { endpoint, params }, { component: 'FDA_API', requestId });
  }

  apiResponse(endpoint: string, status: number, duration: number, requestId: string) {
    this.debug('FDA API response', { endpoint, status, duration: `${duration}ms` }, { component: 'FDA_API', requestId });
  }

  toolExecution(operation: string, params: Data, requestId: string) {
    this.info(`Tool execution: ${operation}`, { params }, { component: 'TOOL', requestId, operation });
  }

  cacheHit(key: string, requestId?: string) { this.debug('Cache hit', { key }, { component: 'CACHE', requestId }); }
  cacheMiss(key: string, requestId?: string) { this.debug('Cache miss', { key }, { component: 'CACHE', requestId }); }

  rateLimitHit(identifier: string, limit: number, requestId?: string) {
    this.warn('Rate limit exceeded', { identifier, limit }, { component: 'RATE_LIMIT', requestId });
  }

  serverStart({ version }: Data) {
    this.info('FDA MCP Server starting', { version, nodeEnv: process.env.NODE_ENV, logLevel: config.getLogLevel() }, { component: 'SERVER' });
  }

  serverReady(port?: number) { this.info('FDA MCP Server ready', { port }, { component: 'SERVER' }); }
  serverShutdown() { this.info('FDA MCP Server shutting down', {}, { component: 'SERVER' }); }
}

export const logger = Logger.getInstance();
