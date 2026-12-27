import type { FdaServerConfig } from '../types/index.js';
import { FdaServerConfigSchema } from '../types/schemas.js';
import { validateAndProcessEnvironment } from './environment.js';

export class ConfigManager {
  private static instance?: ConfigManager;
  private readonly config: FdaServerConfig;

  static getInstance() { return this.instance ??= new ConfigManager(); }

  private constructor() {
    const { nodeEnv, fdaApiBaseUrl, requestTimeout, retryAttempts, logLevel,
      maxConcurrentRequests, rateLimitPerMinute } = validateAndProcessEnvironment();
    this.config = {
      name: 'fda-mcp-server',
      version: process.env.npm_package_version || '1.0.0',
      fdaApiBaseUrl, requestTimeout, retryAttempts, logLevel, maxConcurrentRequests, rateLimitPerMinute,
      enableRequestLogging: nodeEnv === 'development'
    };
  }

  getConfig() { return { ...this.config }; }
  getApiBaseUrl() { return this.config.fdaApiBaseUrl; }
  getRequestTimeout() { return this.config.requestTimeout; }
  getRetryAttempts() { return this.config.retryAttempts; }
  getLogLevel() { return this.config.logLevel; }
  isRequestLoggingEnabled() { return this.config.enableRequestLogging; }
  getRateLimitPerMinute() { return this.config.rateLimitPerMinute; }
  isDevelopment() { return process.env.NODE_ENV === 'development'; }
  validateConfig() { FdaServerConfigSchema.parse(this.config); }
  toJSON() { return this.getConfig(); }
}

export const config = ConfigManager.getInstance();
