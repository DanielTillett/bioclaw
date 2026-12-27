import { z } from 'zod';
import { EnvironmentSchema, validateEnvironment } from '../types/schemas.js';

export const EnvironmentConfigSchema = EnvironmentSchema.extend({ DEBUG: z.string().optional() });
export type EnvironmentConfig = z.infer<typeof EnvironmentConfigSchema>;
export type ProcessedEnvironment = ReturnType<typeof validateAndProcessEnvironment>;

export function validateAndProcessEnvironment() {
  const env = validateEnvironment();
  return {
    nodeEnv: env.NODE_ENV,
    logLevel: env.LOG_LEVEL,
    fdaApiKey: env.FDA_API_KEY,
    fdaApiBaseUrl: env.FDA_API_BASE_URL,
    requestTimeout: env.REQUEST_TIMEOUT,
    retryAttempts: env.RETRY_ATTEMPTS,
    maxConcurrentRequests: env.MAX_CONCURRENT_REQUESTS,
    rateLimitPerMinute: env.RATE_LIMIT_PER_MINUTE,
    isDebugEnabled: process.env.DEBUG === 'true' || env.NODE_ENV === 'development'
  };
}
