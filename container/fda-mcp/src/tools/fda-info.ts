import { CancellationToken, checkCancellation } from './base.js';
import { FdaRequestParams } from '../types/fda.js';
import { McpFdaRequestParamsSchema } from '../types/mcp-schemas.js';
import { ApiTool } from './api-tool.js';
import { FdaApiClient, getProvidedFaersFilters } from '../api/client.js';
import { cacheService } from '../utils/cache.js';
import { toolRateLimiter } from '../utils/rate-limiter.js';
import { logger } from '../logging/index.js';
import { errorHandler } from '../errors/index.js';
import { getOrangePurpleBookService } from '../services/orange-purple-book/index.js';
import { shapeAndCapResults } from '../utils/response-shaper.js';

const ENDPOINT_CACHE_TTL_MS: Record<string, number> = {
  general: 10 * 60 * 1000,
  label: 10 * 60 * 1000,
  substance: 10 * 60 * 1000,
  adverse_events: 5 * 60 * 1000,
  recalls: 2 * 60 * 1000,
  shortages: 2 * 60 * 1000
};

const DISPLAY_PARAM_KEYS = new Set(['detail', 'sections', 'fields', 'max_bytes']);

export class FdaInfoTool extends ApiTool<FdaRequestParams> {
  constructor(apiClient?: FdaApiClient) {
    super(
      'fda_info',
      'Unified tool for FDA drug and medical device information lookup. Access drug labels, adverse events, regulatory information, recalls, shortages, device registration data, Orange Book (patents/exclusivity), and Purple Book (biosimilars) from the FDA.',
      McpFdaRequestParamsSchema, apiClient
    );
  }

  protected async query(input: FdaRequestParams, requestId: string, token?: CancellationToken) {
    const { method } = input;
    if (method !== 'lookup_drug' && method !== 'lookup_device') {
      const filters = getProvidedFaersFilters(input);
      if (filters.length) throw errorHandler.handleValidationError([
        `Adverse event filter(s) [${filters.join(', ')}] are not supported for ${method}`
      ], requestId);
      const drug = (input.drug_name || input.search_term || '').trim();
      const nda = (input.nda_number || input.search_term || '').trim();
      const reference = (input.reference_product || drug).trim();
      const books = getOrangePurpleBookService();
      const queries = {
        search_orange_book: () => books.searchOrangeBook(drug, input.include_generics ?? true),
        get_therapeutic_equivalents: () => books.getTherapeuticEquivalents(drug),
        get_patent_exclusivity: () => books.getPatentExclusivity(nda),
        analyze_patent_cliff: () => books.analyzePatentCliff(drug, input.years_ahead ?? 5),
        search_purple_book: () => books.searchPurpleBook(drug),
        get_biosimilar_interchangeability: () => books.getBiosimilarInterchangeability(reference)
      };
      if (method === 'get_patent_exclusivity') {
        if (!nda) throw new Error('nda_number is required for get_patent_exclusivity');
      } else if (method === 'get_biosimilar_interchangeability') {
        if (!reference) throw new Error('reference_product, drug_name, or search_term is required for get_biosimilar_interchangeability');
      } else if (!drug) throw new Error(`drug_name or search_term is required for ${method}`);
      await books.ensureReady();
      checkCancellation(token);
      return { data: { ...queries[method]() }, metadata: {
        fromCache: false, tool: this.toolName, timestamp: new Date().toISOString(), mcpSpecVersion: '2025-06-18'
      } };
    }

    const params: FdaRequestParams = {
      ...input, search_type: input.search_type || (method === 'lookup_device' ? 'device_registration' : 'general')
    };
    this.validateSearchParams(params);
    const key = this.buildCacheKey(params);
    const cached = cacheService.get<Record<string, unknown>>(key, requestId);
    if (cached) return { data: this.processApiResponse(cached, params), metadata: { fromCache: true } };

    const quota = toolRateLimiter.consume('fda_api', requestId);
    if (quota.isExceeded) throw errorHandler.handleRateLimitError(quota.limit, 60_000, requestId);
    logger.toolExecution(this.toolName, { ...params }, requestId);
    const response = await this.apiClient.search(params, requestId, { signal: token?.signal });
    checkCancellation(token);
    cacheService.set(key, response, ENDPOINT_CACHE_TTL_MS[params.search_type!] ?? 300_000, requestId);
    return { data: this.processApiResponse({ ...response }, params), metadata: { fromCache: false } };
  }

  private buildCacheKey(params: FdaRequestParams): string {
    // Exclude display-only shaping params so different detail/sections/fields views share one cached upstream response
    const entries = Object.entries(params as unknown as Record<string, unknown>)
      .filter(([key, value]) => !DISPLAY_PARAM_KEYS.has(key) && value !== undefined && value !== '')
      .sort(([a], [b]) => a.localeCompare(b));
    return `fda_tool:${JSON.stringify(Object.fromEntries(entries))}`;
  }

  private validateSearchParams(params: FdaRequestParams): void {
    const errors: string[] = [];
    const searchTerm = params.search_term || '';

    // Validate search term length
    if (searchTerm.length > 500) {
      errors.push('Search term must be 500 characters or less');
    }

    // Validate search term is not empty after trimming
    if (!searchTerm.trim()) {
      errors.push('Search term cannot be empty');
    }

    // Validate method and search_type compatibility
    if (params.method === 'lookup_drug') {
      const validDrugTypes = ['general', 'label', 'adverse_events', 'recalls', 'shortages', 'substance'];
      if (params.search_type && !validDrugTypes.includes(params.search_type)) {
        errors.push(`Invalid search_type for drug lookup: ${params.search_type}`);
      }
    } else if (params.method === 'lookup_device') {
      const validDeviceTypes = [
        'device_registration', 'device_pma', 'device_510k', 'device_udi',
        'device_recalls', 'device_adverse_events', 'device_classification'
      ];
      if (params.search_type && !validDeviceTypes.includes(params.search_type)) {
        errors.push(`Invalid search_type for device lookup: ${params.search_type}`);
      }
    }

    // Validate FAERS filter compatibility before rate limiting or API call
    const providedFaersFilters = getProvidedFaersFilters(params);
    if (providedFaersFilters.length > 0 && params.search_type !== 'adverse_events') {
      errors.push(
        `Adverse event filter(s) [${providedFaersFilters.join(', ')}] are only supported when search_type is "adverse_events" (got "${params.search_type || 'general'}")`
      );
    }

    // Validate limit bounds
    if (params.limit !== undefined && (params.limit < 1 || params.limit > 100)) {
      errors.push('Limit must be between 1 and 100');
    }

    if (errors.length > 0) {
      throw errorHandler.handleValidationError(errors);
    }
  }

  private processApiResponse(response: Record<string, unknown>, params: FdaRequestParams) {
    const searchType = params.search_type ?? (params.method === 'lookup_device' ? 'device_registration' : 'general');
    const raw = Array.isArray(response.results) ? response.results : [];
    const meta = response.metadata as { total?: number; skip?: number } | undefined;
    const total = meta?.total ?? raw.length;
    const skip = meta?.skip ?? params.skip ?? 0;
    const { maxBytes, detail, results: shaped } = shapeAndCapResults(raw, params, searchType);
    const search_parameters = {
      method: params.method, search_term: params.search_term, search_type: searchType,
      limit: params.limit || 10, detail, sections: params.sections, fields: params.fields,
      skip: params.skip || undefined, count: params.count
    };
    const categories = params.count ? {} : {
      search_categories: this.categorizeResults(raw, params.method),
      data_quality_score: this.calculateDataQuality(raw)
    };

    // Reserve a UUID and the longest execution time in the actual MCP text format.
    const fits = (data: Record<string, unknown>) => {
      const [content] = this.formatSuccessResponse(data, {
        executionTime: Number.MAX_SAFE_INTEGER, requestId: '0'.repeat(36), cancelled: false
      }).content;
      return content.type === 'text' && Buffer.byteLength(content.text) <= maxBytes;
    };
    function metadata(size: number, compact: boolean) {
      const truncated = size < raw.length;
      const oversized = truncated && !size;
      const common = {
        truncated_by_byte_cap: truncated,
        ...(oversized && { oversized_first_record: true }),
        ...(!compact && truncated && { returned_before_cap: raw.length, max_bytes: maxBytes })
      };
      if (params.count) return {
        ...common, result_type: 'count_aggregation', bucket_count: size,
        ...(!compact && { count_field: params.count })
      };
      return {
        ...common, result_count: size, total_matching: total, has_more_results: skip + size < total,
        ...(truncated && size > 0 && { next_skip: skip + size }),
        ...(!compact && { detail, ...categories }),
        ...(!compact && truncated && { truncation_hint: oversized
          ? 'First matching record exceeded max_bytes. Retry with detail:"summary", narrower sections/fields, or a higher max_bytes.'
          : 'Use detail:"summary", sections:[...], fields:[...], or smaller limit/skip to retrieve remaining records.' })
      };
    }

    for (const compact of [false, true]) {
      const shell = compact
        ? { success: true, query: params.search_term ?? '', search_type: searchType, total_results: total }
        : { ...response, search_parameters };
      const results = [...shaped];
      for (;;) {
        const candidate = {
          ...shell, results,
          summary: this.generateSummary({ ...response, results }, params, !results.length && raw.length ? maxBytes : undefined),
          enhanced_metadata: metadata(results.length, compact)
        };
        if (fits(candidate)) return candidate;
        if (!results.length) break;
        results.pop();
      }
    }

    return {
      success: true, search_type: searchType, total_results: total, results: [],
      summary: `Matched ${total} ${params.count ? 'count buckets' : 'records'}; exceeded max_bytes (${maxBytes}). Increase max_bytes.`,
      enhanced_metadata: { ...metadata(0, true), truncated_by_byte_cap: true }
    };
  }

  private generateSummary(
    apiResponse: Record<string, unknown>,
    params: FdaRequestParams,
    oversizedMaxBytes?: number
  ): string {
    const resultCount = Array.isArray(apiResponse.results) ? apiResponse.results.length : 0;
    const { metadata } = apiResponse;
    const totalResults = metadata && typeof metadata === 'object' && 'total' in metadata
      && typeof metadata.total === 'number' ? metadata.total : resultCount;
    const searchType = params.search_type || 'general';
    const entity = params.method === 'lookup_drug' ? 'drugs' : 'devices';

    if (params.count) {
      if (oversizedMaxBytes !== undefined && resultCount === 0 && totalResults > 0) {
        return `Matched ${totalResults} count buckets grouped by ${params.count}, but the response exceeded max_bytes (${oversizedMaxBytes} bytes). Retry with a higher max_bytes or smaller limit.`;
      }
      if (resultCount === 0) {
        return `No count buckets found for "${params.search_term}" grouped by ${params.count} in ${searchType} search.`;
      }
      return `Returned ${resultCount} count buckets grouped by ${params.count} for "${params.search_term}" in ${searchType} search.`;
    }

    if (oversizedMaxBytes !== undefined && resultCount === 0 && totalResults > 0) {
      return `Found ${totalResults} ${entity} matching "${params.search_term}" in ${searchType} search, but the first record exceeded the max_bytes budget (${oversizedMaxBytes} bytes). Retry with detail:"summary", narrower sections/fields, or a higher max_bytes.`;
    }

    if (resultCount === 0) {
      return `No ${entity} found matching "${params.search_term}" in ${searchType} search.`;
    }

    if (resultCount === 1 && totalResults <= 1) {
      return `Found 1 ${entity.slice(0, -1)} matching "${params.search_term}" in ${searchType} search.`;
    }

    if (totalResults > resultCount) {
      return `Found ${resultCount} of ${totalResults} ${entity} matching "${params.search_term}" in ${searchType} search. Use limit or skip parameters to paginate.`;
    }

    return `Found ${resultCount} ${entity} matching "${params.search_term}" in ${searchType} search.`;
  }

  private categorizeResults(results: Record<string, unknown>[], method: string): Record<string, number> {
    const categories: Record<string, number> = {};

    if (method === 'lookup_drug') {
      results.forEach(result => {
        // Categorize by marketing status
        const product = Array.isArray(result.products) ? result.products[0] : undefined;
        const status = String(product?.marketing_status || 'Unknown');
        categories[status] = (categories[status] || 0) + 1;
      });
    } else {
      results.forEach(result => {
        // Categorize by device class or type
        const deviceClass = String(result.device_class || result.medical_specialty_description || 'Unknown');
        categories[deviceClass] = (categories[deviceClass] || 0) + 1;
      });
    }

    return categories;
  }

  private calculateDataQuality(results: Record<string, unknown>[]): number {
    if (!results || results.length === 0) return 0;

    let totalScore = 0;
    results.forEach(result => {
      let score = 0;

      // Check for key fields presence
      if (result.sponsor_name || result.applicant) score += 20;
      if (result.products || result.device_name) score += 20;
      if (result.submissions || result.decision_date) score += 20;
      if (result.openfda) score += 20;
      if (result.application_number || result.k_number) score += 20;

      totalScore += score;
    });

    return Math.round(totalScore / results.length);
  }

  // Method to get tool statistics
  public getStats(): {
    cacheStats: Record<string, unknown>;
    rateLimitStats: Record<string, unknown>;
    apiClientStats: Record<string, unknown>;
  } {
    return {
      cacheStats: { ...cacheService.getStats() },
      rateLimitStats: { ...toolRateLimiter.getStats() },
      apiClientStats: {
        ...this.apiClient.getRequestStats(),
        ongoingRequests: this.apiClient.getOngoingRequestsStatus()
      }
    };
  }

  // Method to clear caches
  public clearCache(requestId?: string): void {
    // Clear only FDA-related cache entries
    const keys = cacheService.getKeys();
    const fdaKeys = keys.filter(key => key.startsWith('fda_tool:'));

    fdaKeys.forEach(key => cacheService.delete(key, requestId));

    logger.info(`Cleared ${fdaKeys.length} FDA tool cache entries`, {
      clearedKeys: fdaKeys.length
    }, {
      component: 'FDA_TOOL',
      requestId
    });
  }
}
