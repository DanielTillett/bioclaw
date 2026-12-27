import { logger } from '../logging/index.js';

export interface CacheEntry<T = unknown> {
  value: T;
  timestamp: number;
  ttl: number;
  hits: number;
  byteSize: number;
}

export interface CacheStats {
  size: number;
  maxSize: number;
  currentBytes: number;
  maxBytes: number;
  maxEntryBytes: number;
  hits: number;
  misses: number;
  hitRate: number;
  evictions: number;
  oversizedSkips: number;
  utilizationPercent?: number;
  byteUtilizationPercent?: number;
  memoryPressure?: 'low' | 'medium' | 'high';
}

export interface CacheOptions {
  maxSize?: number;
  maxBytes?: number;
  maxEntryBytes?: number;
  defaultTtl?: number;
  cleanupInterval?: number;
}

const counters = () => ({ hits: 0, misses: 0, evictions: 0, oversizedSkips: 0 });

function sizeOf(value: unknown) {
  try {
    return Buffer.byteLength(typeof value === 'string' ? value : JSON.stringify(value) ?? '');
  } catch {
    return 1024;
  }
}

export class CacheService {
  private static instance?: CacheService;
  private readonly entries = new Map<string, CacheEntry>();
  private readonly timer: NodeJS.Timeout;
  private readonly defaultTtl: number;
  private bytes = 0;
  private stats = counters();
  private maxSize: number;
  private maxBytes: number;
  private maxEntryBytes: number;

  static getInstance(options?: CacheOptions) { return this.instance ??= new CacheService(options); }

  private constructor(options: CacheOptions = {}) {
    this.maxSize = options.maxSize ?? 1000;
    this.maxBytes = options.maxBytes ?? 32 * 1024 * 1024;
    this.maxEntryBytes = options.maxEntryBytes ?? 4 * 1024 * 1024;
    this.defaultTtl = options.defaultTtl ?? 300_000;
    this.timer = setInterval(() => {
      const now = Date.now();
      for (const key of this.entries.keys()) this.lookup(key, now);
    }, options.cleanupInterval ?? 60_000).unref();
  }

  private lookup(key: string, now = Date.now()) {
    const entry = this.entries.get(key);
    if (!entry || now < entry.timestamp + entry.ttl) return entry;
    this.delete(key);
    return undefined;
  }

  private trim() {
    while (this.entries.size > this.maxSize || this.bytes > this.maxBytes) {
      const oldest = this.entries.keys().next();
      if (oldest.done) break;
      this.delete(oldest.value);
      this.stats.evictions++;
    }
  }

  set<T>(key: string, value: T, ttl = this.defaultTtl, _requestId?: string) {
    if (Math.min(this.maxSize, this.maxBytes, this.maxEntryBytes) <= 0) return;
    if (ttl <= 0) {
      this.delete(key);
      return;
    }
    const byteSize = sizeOf(value);
    if (byteSize > Math.min(this.maxEntryBytes, this.maxBytes)) {
      this.stats.oversizedSkips++;
      return;
    }
    this.delete(key);
    this.entries.set(key, { value, timestamp: Date.now(), ttl, hits: 0, byteSize });
    this.bytes += byteSize;
    this.trim();
  }

  get<T>(key: string, requestId?: string): T | undefined {
    const entry = this.lookup(key);
    if (!entry) {
      this.stats.misses++;
      logger.cacheMiss(key, requestId);
      return undefined;
    }
    // Map order tracks recency independently of absolute expiry.
    this.entries.delete(key);
    this.entries.set(key, entry);
    entry.hits++;
    this.stats.hits++;
    logger.cacheHit(key, requestId);
    return entry.value as T;
  }

  has(key: string) { return this.lookup(key) !== undefined; }
  getKeys() { return [...this.entries.keys()]; }
  getEntries() { return [...this.entries]; }

  delete(key: string, _requestId?: string) {
    const entry = this.entries.get(key);
    if (!entry) return false;
    this.bytes -= entry.byteSize;
    return this.entries.delete(key);
  }

  clear(_requestId?: string) {
    this.entries.clear();
    this.bytes = 0;
    this.stats = counters();
  }

  setMaxSize(size: number) {
    this.maxSize = Math.max(0, Math.floor(size));
    this.trim();
  }

  setMaxBytes(size: number) {
    this.maxBytes = Math.max(0, Math.floor(size));
    this.trim();
  }

  setMaxEntryBytes(size: number) { this.maxEntryBytes = Math.max(0, Math.floor(size)); }

  getCacheUtilization() {
    const currentSize = this.entries.size;
    const byCount = this.maxSize > 0 ? currentSize * 100 / this.maxSize : 0;
    const byBytes = this.maxBytes > 0 ? this.bytes * 100 / this.maxBytes : 0;
    const peak = Math.max(byCount, byBytes);
    const memoryPressure: 'high' | 'medium' | 'low' = peak >= 90 ? 'high' : peak >= 70 ? 'medium' : 'low';
    return {
      currentSize, maxSize: this.maxSize, currentBytes: this.bytes, maxBytes: this.maxBytes,
      utilizationPercent: Math.round(byCount), byteUtilizationPercent: Math.round(byBytes), memoryPressure
    };
  }

  getStats(): CacheStats {
    const { currentSize, ...usage } = this.getCacheUtilization();
    const { hits, misses } = this.stats;
    return { ...usage, size: currentSize, maxEntryBytes: this.maxEntryBytes, ...this.stats, hitRate: hits / (hits + misses || 1) };
  }

  dispose() {
    clearInterval(this.timer);
    this.clear();
  }
}

export const cacheService = CacheService.getInstance();
