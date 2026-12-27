import { FdaApiClient, getSharedFdaClient } from '../api/client.js';
import { errorHandler } from '../errors/index.js';
import type { ToolExecutionResult } from '../types/index.js';
import { BaseTool, CancellationToken, checkCancellation } from './base.js';
import type { z } from 'zod';

export abstract class ApiTool<T> extends BaseTool<T> {
  constructor(name: string, description: string, schema: z.ZodSchema, protected readonly apiClient: FdaApiClient = getSharedFdaClient()) {
    super(name, description, schema);
  }

  protected abstract query(params: T, requestId: string, token?: CancellationToken): Promise<{
    data: Record<string, unknown>;
    metadata?: Record<string, unknown>;
  }>;

  protected async execute(params: T, requestId: string, token?: CancellationToken): Promise<ToolExecutionResult> {
    const start = Date.now();
    try {
      checkCancellation(token);
      const { data, metadata } = await this.query(params, requestId, token);
      checkCancellation(token);
      return { success: true, data, metadata: { executionTime: Date.now() - start, requestId, ...metadata } };
    } catch (cause) {
      const failure = errorHandler.handleUnexpectedError(cause, `${this.constructor.name}.execute`, requestId);
      const cancelled = token?.isCancelled || failure.code === 'OPERATION_CANCELLED' || /cancelled|aborted/i.test(failure.message);
      return {
        success: false,
        error: { error: failure.message, code: cancelled ? 'OPERATION_CANCELLED' : failure.code, success: false },
        metadata: { executionTime: Date.now() - start, requestId, cancelled }
      };
    }
  }
}

export function formatDate(raw?: string) {
  return raw && typeof raw === 'string' ? raw.trim().replace(/^(\d{4})(\d{2})(\d{2})$/, '$1-$2-$3') : null;
}

export function escapePhrase(value: string) {
  return value.trim().replace(/["\\]/g, '\\$&');
}
