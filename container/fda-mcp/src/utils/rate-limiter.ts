import { logger } from '../logging/index.js';
import { config } from '../config/index.js';

export interface RateLimitOptions {
  windowMs: number;
  maxRequests: number;
  keyGenerator?: (identifier: string) => string;
  skipSuccessfulRequests?: boolean;
  skipFailedRequests?: boolean;
}

export interface RateLimitInfo {
  limit: number;
  used: number;
  remaining: number;
  resetTime: number;
  isExceeded: boolean;
}

export interface RateLimitEntry {
  count: number;
  resetTime: number;
  firstRequestTime: number;
}

export class RateLimiter {
  private static instance?: RateLimiter;
  private readonly store = new Map<string, RateLimitEntry>();
  private readonly timer = setInterval(() => {
    const now = Date.now();
    for (const [key, entry] of this.store) {
      if (entry.resetTime <= now) this.store.delete(key);
    }
  }, 60_000).unref();

  private constructor(private options: RateLimitOptions) {}

  static getInstance(options?: RateLimitOptions) {
    return this.instance ??= new RateLimiter(options ?? {
      windowMs: 60_000, maxRequests: config.getRateLimitPerMinute()
    });
  }

  private quota(identifier: string, consume: boolean, requestId?: string): RateLimitInfo {
    const { keyGenerator, windowMs, maxRequests: limit } = this.options;
    const key = keyGenerator?.(identifier) ?? identifier;
    const now = Date.now();
    let entry = this.store.get(key);
    if (!entry || entry.resetTime <= now) {
      entry = { count: 0, resetTime: now - now % windowMs + windowMs, firstRequestTime: now };
      this.store.set(key, entry);
    }

    // The last permitted request succeeds, the next one is rejected.
    const isExceeded = entry.count >= limit;
    if (isExceeded) logger.rateLimitHit(identifier, limit, requestId);
    else if (consume) entry.count++;
    return {
      limit, used: entry.count, remaining: Math.max(0, limit - entry.count),
      resetTime: entry.resetTime, isExceeded
    };
  }

  check(id: string, requestId?: string) { return this.quota(id, false, requestId); }
  consume(id: string, requestId?: string) { return this.quota(id, true, requestId); }
  resetAll(_requestId?: string) { this.store.clear(); }
  setOptions(options: Partial<RateLimitOptions>) { this.options = { ...this.options, ...options }; }

  getStats() {
    const { windowMs, maxRequests } = this.options;
    return { activeEntries: this.store.size, totalWindowMs: windowMs, maxRequestsPerWindow: maxRequests };
  }

  dispose() {
    clearInterval(this.timer);
    this.resetAll();
  }
}

// The embedded server shares the configured per-minute quota.
export const apiRateLimiter = RateLimiter.getInstance({ windowMs: 60_000,
  maxRequests: config.getRateLimitPerMinute(), keyGenerator: id => `api:${id}` });
export const toolRateLimiter = apiRateLimiter;
export const promptRateLimiter = apiRateLimiter;
