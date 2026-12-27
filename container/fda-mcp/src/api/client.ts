import { setTimeout as pause } from 'node:timers/promises';
import { config } from '../config/index.js';
import { FDA_API_ENDPOINTS } from '../config/defaults.js';
import { errorHandler } from '../errors/index.js';
import { logger } from '../logging/index.js';
import { FdaErrorType } from '../types/index.js';
import type { FdaDrugRecord, FdaRequestParams, FdaResponse, FdaSearchType } from '../types/fda.js';
import { fieldValidator } from './field-definitions.js';
import { queryParams, searchType } from './query.js';

export { FAERS_FILTER_KEYS, getProvidedFaersFilters } from './query.js';

export interface ApiClientOptions {
  timeout?: number;
  retryAttempts?: number;
  retryDelay?: number;
  userAgent?: string;
  deduplicationEnabled?: boolean;
}

export interface RequestOptions {
  timeout?: number;
  signal?: AbortSignal;
}

interface Payload {
  results?: unknown[];
  meta?: Record<string, unknown>;
  [key: string]: unknown;
}

interface Flight {
  controller: AbortController;
  result: Promise<FdaResponse>;
  subscribers: number;
}

function cancelled(requestId: string) {
  return errorHandler.createError(FdaErrorType.API_ERROR, 'Request cancelled by caller',
    'OPERATION_CANCELLED', undefined, undefined, requestId);
}

function retryAfter(value: string | null) {
  if (!value) return;
  const ms = Number.isFinite(Number(value)) ? Number(value) * 1000 : Date.parse(value) - Date.now();
  return ms > 0 ? ms : undefined;
}

async function readPayload(response: Response, requestId: string): Promise<Payload> {
  if (response.ok) {
    try {
      return await response.json();
    } catch (cause) {
      const error = cause as Error;
      throw errorHandler.createError(FdaErrorType.API_ERROR, 'Invalid JSON response from FDA API',
        'FDA_INVALID_RESPONSE', { originalError: error.message }, error, requestId);
    }
  }

  const { status, statusText } = response;
  const text = await response.text().catch(() => '');
  let detail: { code?: string; message?: string } | undefined;
  try {
    detail = JSON.parse(text)?.error;
  } catch {
    // Some upstream errors have a plain text or HTML body.
  }
  if (status === 404 && (detail?.code === 'NOT_FOUND' || /no matches found/i.test(text))) {
    return { results: [], meta: { results: { total: 0, skip: 0, limit: 0 } }, _notFound: true };
  }
  const message = `${status} ${statusText}${detail?.message ? ': ' + detail.message : ''}`;
  const info = { status, statusText, body: text.slice(0, 500) };
  if (status === 429) {
    throw errorHandler.createError(FdaErrorType.RATE_LIMIT_ERROR,
      `FDA API rate limit exceeded (${message})`, 'FDA_429',
      { ...info, retryAfterMs: retryAfter(response.headers.get('retry-after')) }, undefined, requestId);
  }
  const type = status >= 500 ? FdaErrorType.API_ERROR : FdaErrorType.VALIDATION_ERROR;
  throw errorHandler.createError(type, `FDA API error: ${message}`, `FDA_${status}`,
    { ...info, openFdaCode: detail?.code }, undefined, requestId);
}

function searchResponse(data: Payload, params: FdaRequestParams, query: URLSearchParams): FdaResponse {
  const { results, meta } = data;
  if (!Array.isArray(results) || results.some(row =>
    !row || typeof row !== 'object' || Array.isArray(row) || !Object.keys(row).length
  )) throw new Error('Invalid openFDA results');

  const page = meta?.results as Record<string, unknown> | undefined;
  const total = typeof page?.total === 'number' ? page.total : results.length;
  const skip = typeof page?.skip === 'number' ? page.skip : params.skip || 0;
  const limit = typeof page?.limit === 'number' ? page.limit : params.limit || 10;
  if (!Number.isSafeInteger(total) || total < results.length || (total > skip && !results.length && limit > 0)) {
    throw new Error('Inconsistent openFDA page');
  }
  return {
    success: true,
    query: params.search_term || '',
    effective_query: query.get('search') || '',
    search_type: searchType(params),
    total_results: total,
    results: results as FdaDrugRecord[],
    metadata: { total, skip, limit },
  };
}

function endpoint(params: FdaRequestParams) {
  const type = searchType(params);
  const { drug, device } = FDA_API_ENDPOINTS;
  if (params.method === 'lookup_drug') return drug[type as keyof typeof drug] ?? drug.general;
  return device[type.replace(/^device_/, '') as keyof typeof device] ?? device.registration;
}

export class FdaApiClient {
  private readonly base = new URL(config.getApiBaseUrl());
  private readonly flights = new Map<string, Flight>();
  private readonly userAgent: string;
  private timeout: number;
  private retryAttempts: number;
  private totalRequests = 0;
  private deduplicatedRequests = 0;

  constructor(private readonly options: ApiClientOptions = {}) {
    this.userAgent = options.userAgent || `fda-mcp-server/${config.getConfig().version}`;
    this.timeout = options.timeout ?? config.getRequestTimeout();
    this.retryAttempts = options.retryAttempts ?? config.getRetryAttempts();
  }

  setTimeout(timeout: number) {
    this.timeout = timeout;
  }

  setRetryAttempts(attempts: number) {
    this.retryAttempts = attempts;
  }

  getValidFields(type: FdaSearchType) {
    return fieldValidator.getValidFields(type);
  }

  getRequestStats() {
    const { totalRequests, deduplicatedRequests } = this;
    const rate = totalRequests ? deduplicatedRequests / totalRequests : 0;
    return { totalRequests, deduplicatedRequests, deduplicationRate: Math.round(rate * 10000) / 100 };
  }

  getOngoingRequestsStatus() {
    const keys = Array.from(this.flights.keys(), key => key.length > 100 ? key.slice(0, 100) + '...' : key);
    return { count: keys.length, keys };
  }

  private buildQueryParams(params: FdaRequestParams) {
    return queryParams(params);
  }

  private generateRequestKey(params: FdaRequestParams) {
    const display = ['detail', 'sections', 'fields', 'max_bytes'];
    const entries = Object.entries(params)
      .filter(([key, value]) => !display.includes(key) && value !== undefined && value !== '')
      .sort(([a], [b]) => a.localeCompare(b));
    return JSON.stringify(Object.fromEntries(entries));
  }

  private async fetchPage(path: string, query: URLSearchParams, requestId: string, options: RequestOptions) {
    const url = new URL(path, this.base);
    for (const [name, value] of query) url.searchParams.append(name, value);
    const headers: Record<string, string> = {
      'User-Agent': this.userAgent, Accept: 'application/json', 'Content-Type': 'application/json',
    };
    const key = process.env.FDA_API_KEY?.trim();
    if (key && url.origin === this.base.origin) {
      headers.Authorization = url.hostname === 'api.fda.gov'
        ? `Basic ${Buffer.from(key + ':').toString('base64')}` : `Bearer ${key}`;
    }

    const deadline = new AbortController();
    const timeoutMs = options.timeout ?? this.timeout;
    const timer = setTimeout(() => deadline.abort(), timeoutMs);
    const signal = options.signal ? AbortSignal.any([options.signal, deadline.signal]) : deadline.signal;
    try {
      logger.apiCall(url.href, {}, requestId);
      const start = Date.now();
      const response = await fetch(url.href, { method: 'GET', headers, signal });
      logger.apiResponse(url.href, response.status, Date.now() - start, requestId);
      // Keep the deadline active until the response body has been consumed.
      const page = await readPayload(response, requestId);
      signal.throwIfAborted();
      return page;
    } catch (cause) {
      if (deadline.signal.aborted) {
        throw errorHandler.createError(FdaErrorType.TIMEOUT_ERROR, `Request timeout after ${timeoutMs}ms`,
          'FDA_TIMEOUT', { url: url.href, timeoutMs }, undefined, requestId);
      }
      if (signal.aborted) throw cancelled(requestId);
      throw cause;
    } finally {
      clearTimeout(timer);
    }
  }

  private async retry<T>(operation: string, requestId: string, signal: AbortSignal | undefined, run: () => Promise<T>) {
    for (let attempt = 0; ; attempt++) {
      if (signal?.aborted) throw cancelled(requestId);
      try {
        return await run();
      } catch (cause) {
        const error = errorHandler.handleApiError(cause, operation, requestId);
        if (signal?.aborted || error.code === 'OPERATION_CANCELLED' ||
            attempt >= this.retryAttempts || !errorHandler.isRetryableError(error)) throw error;
        const delay = errorHandler.getRetryDelay(error, attempt);
        logger.warn(`Retrying ${operation} after ${delay}ms`, { requestId, attempt: attempt + 1 });
        await pause(delay, undefined, { signal }).catch(() => { throw cancelled(requestId); });
      }
    }
  }

  rawQuery(path: string, query: URLSearchParams, requestId: string, options: RequestOptions = {}) {
    return this.retry('rawQuery', requestId, options.signal, () => this.fetchPage(path, query, requestId, options));
  }

  async search(params: FdaRequestParams, requestId: string, options: RequestOptions = {}): Promise<FdaResponse> {
    this.totalRequests++;
    if (options.signal?.aborted) throw cancelled(requestId);
    const run = (signal?: AbortSignal) => this.retry('search', requestId, signal, async () => {
      const query = this.buildQueryParams(params);
      const data = await this.fetchPage(endpoint(params), query, requestId, { ...options, signal });
      return searchResponse(data, params, query);
    });
    if (this.options.deduplicationEnabled === false) return run(options.signal);

    const key = this.generateRequestKey(params);
    let flight = this.flights.get(key);
    if (flight) {
      this.deduplicatedRequests++;
    } else {
      const controller = new AbortController();
      flight = { controller, result: run(controller.signal), subscribers: 0 };
      this.flights.set(key, flight);
    }
    return this.subscribe(key, flight, requestId, options.signal);
  }

  private subscribe(key: string, flight: Flight, requestId: string, signal?: AbortSignal) {
    flight.subscribers++;
    return new Promise<FdaResponse>((resolve, reject) => {
      let active = true;
      const release = () => {
        if (!active) return;
        active = false;
        signal?.removeEventListener('abort', abort);
        if (--flight.subscribers === 0) {
          // Evict synchronously so an immediate retry starts a new request.
          this.flights.delete(key);
          if (signal?.aborted) flight.controller.abort();
        }
      };
      const abort = () => {
        release();
        reject(cancelled(requestId));
      };
      signal?.addEventListener('abort', abort, { once: true });
      flight.result.then(resolve, reject).finally(release);
      if (signal?.aborted) abort();
    });
  }
}

let shared: FdaApiClient | undefined;

export function getSharedFdaClient(): FdaApiClient {
  return shared ??= new FdaApiClient();
}
