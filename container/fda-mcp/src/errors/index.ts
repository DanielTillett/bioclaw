import { FdaError, FdaErrorType as Kind } from '../types/index.js';
import { logger } from '../logging/index.js';

const httpErrors: Record<number, [Kind, string, string]> = {
  400: [Kind.VALIDATION_ERROR, 'Invalid request parameters', 'FDA_BAD_REQUEST'],
  401: [Kind.API_ERROR, 'FDA API authentication failed', 'FDA_UNAUTHORIZED'],
  403: [Kind.API_ERROR, 'FDA API access forbidden', 'FDA_FORBIDDEN'],
  404: [Kind.API_ERROR, 'FDA API endpoint not found', 'FDA_NOT_FOUND'],
  429: [Kind.RATE_LIMIT_ERROR, 'FDA API rate limit exceeded', 'FDA_RATE_LIMITED']
};

export class ErrorHandler {
  private static instance?: ErrorHandler;
  private constructor() {}
  static getInstance() { return this.instance ??= new ErrorHandler(); }

  createError(type: Kind, message: string, code: string, details?: Record<string, unknown>,
    cause?: Error, requestId?: string): FdaError {
    const error = Object.assign(new Error(message, { cause }), { name: 'FdaError', type, code, details, requestId });
    if (cause) error.stack = cause.stack;
    return error;
  }

  isFdaError(error: unknown): error is FdaError {
    return error instanceof Error && 'code' in error && 'type' in error && Object.values(Kind).includes(error.type as Kind);
  }

  handleApiError(error: unknown, endpoint: string, requestId?: string): FdaError {
    if (this.isFdaError(error)) return error;
    const cause = error instanceof Error ? error : undefined;
    const details = { endpoint, originalError: cause?.message ?? String(error) };
    logger.error('FDA API error', cause, { requestId, component: 'ERROR_HANDLER' });
    if (!cause) return this.createError(Kind.API_ERROR, 'Unknown FDA API error', 'FDA_UNKNOWN_ERROR', details, cause, requestId);

    if ('response' in cause && cause.response && typeof cause.response === 'object') {
      const response = cause.response as { status?: number; statusCode?: number };
      const status = response.status || response.statusCode;
      const known = status && httpErrors[status];
      if (known) return this.createError(...known, details, cause, requestId);
      const serverError = status !== undefined && [500, 502, 503, 504].includes(status);
      return this.createError(Kind.API_ERROR, serverError ? 'FDA API server error' : `FDA API error: ${cause.message}`,
        serverError ? 'FDA_SERVER_ERROR' : 'FDA_API_ERROR', { ...details, status }, cause, requestId);
    }

    const inner = cause.cause as NodeJS.ErrnoException | undefined;
    const causeCode = inner?.code;
    const network = /ECONNREFUSED|ENOTFOUND|ECONNRESET|ETIMEDOUT|EAI_AGAIN|UND_ERR_CONNECT_TIMEOUT|UND_ERR_SOCKET/;
    if (cause.message === 'fetch failed' || network.test([cause.message, causeCode, inner?.message].join(' '))) {
      const suffix = causeCode ? ` (${causeCode})` : '';
      return this.createError(Kind.NETWORK_ERROR, 'Unable to connect to FDA API' + suffix,
        'FDA_CONNECTION_ERROR', { ...details, causeCode }, cause, requestId);
    }
    if (cause.name === 'TimeoutError' || cause.message.includes('timeout')) {
      return this.createError(Kind.TIMEOUT_ERROR, 'FDA API request timeout', 'FDA_TIMEOUT', details, cause, requestId);
    }
    return this.createError(Kind.API_ERROR, cause.message, 'FDA_UNKNOWN_ERROR', details, cause, requestId);
  }

  handleValidationError(validationErrors: string[], requestId?: string) {
    return this.createError(Kind.VALIDATION_ERROR, `Validation failed: ${validationErrors.join(', ')}`,
      'VALIDATION_FAILED', { validationErrors }, undefined, requestId);
  }

  handleRateLimitError(limit: number, window: number, requestId?: string) {
    return this.createError(Kind.RATE_LIMIT_ERROR, `Rate limit exceeded: ${limit} requests per ${window}ms`,
      'RATE_LIMIT_EXCEEDED', { limit, window }, undefined, requestId);
  }

  handleUnexpectedError(error: unknown, context: string, requestId?: string) {
    if (this.isFdaError(error)) return error;
    const cause = error instanceof Error ? error : undefined;
    const originalError = cause?.message ?? String(error);
    logger.error('Unexpected error', cause, { requestId, operation: context });
    return this.createError(Kind.API_ERROR, `Unexpected error in ${context}: ${originalError}`,
      'UNEXPECTED_ERROR', { context, originalError }, cause, requestId);
  }

  isRetryableError({ type, details }: FdaError) {
    if (type === Kind.RATE_LIMIT_ERROR) return !(typeof details?.retryAfterMs === 'number' && details.retryAfterMs > 60_000);
    if (type === Kind.API_ERROR) return Number(details?.status) >= 500;
    return type === Kind.NETWORK_ERROR || type === Kind.TIMEOUT_ERROR;
  }

  getRetryDelay({ type, details }: FdaError, attempt: number) {
    if (type === Kind.RATE_LIMIT_ERROR) {
      const delay = details?.retryAfterMs;
      return typeof delay === 'number' && Number.isFinite(delay) && delay > 0
        ? Math.min(delay, 60_000) : Math.min(1000 * 2 ** attempt, 30_000);
    }
    if (type === Kind.API_ERROR) return Math.min(500 * 2 ** attempt, 5000);
    if (type === Kind.NETWORK_ERROR || type === Kind.TIMEOUT_ERROR) return Math.min(1000 * (attempt + 1), 10_000);
    return 1000;
  }
}

export const errorHandler = ErrorHandler.getInstance();
