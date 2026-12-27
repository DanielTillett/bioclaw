import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { logger } from '../logging/index.js';

export interface FeatureConfig {
  enabled: boolean;
  description?: string;
}

export interface ToolsConfig {
  enabled: boolean;
  fda_info: FeatureConfig;
}

export interface PromptsConfig {
  enabled: boolean;
  fda_company_portfolio_analysis: FeatureConfig;
  fda_drug_safety_profile: FeatureConfig;
  fda_generic_competition_landscape: FeatureConfig;
  fda_supply_chain_risk_assessment: FeatureConfig;
  fda_regulatory_due_diligence: FeatureConfig;
  fda_market_access_analysis: FeatureConfig;
  fda_weekly_surveillance_report: FeatureConfig;
}

export interface ResourcesConfig {
  enabled: boolean;
  current_safety_alerts: FeatureConfig;
  trending_adverse_events: FeatureConfig;
  emerging_safety_signals: FeatureConfig;
  recent_approvals: FeatureConfig;
  active_recalls: FeatureConfig;
  current_shortages: FeatureConfig;
  high_risk_therapeutic_areas: FeatureConfig;
  regulatory_pathways: FeatureConfig;
}

export interface FeaturesConfig {
  tools: ToolsConfig;
  prompts: PromptsConfig;
  resources: ResourcesConfig;
}

export interface ServerConfig {
  name: string;
  version: string;
  description: string;
  enableLogging: boolean;
  logLevel: string;
}

export interface ApiConfig {
  fda: {
    enabled: boolean;
    baseUrl: string;
    rateLimiting: {
      enabled: boolean;
      requestsPerMinute: number;
      requestsPerDay: number;
    };
    timeout: number;
    retries: number;
  };
}

export interface CachingConfig {
  enabled: boolean;
  defaultTtl: number;
  maxSize: number;
  cleanupInterval: number;
}

export interface PerformanceConfig {
  enableMetrics: boolean;
  enableProfiling: boolean;
  maxConcurrentRequests: number;
}

export interface SecurityConfig {
  enableInputValidation: boolean;
  enableOutputSanitization: boolean;
  maxPayloadSize: string;
}

export interface DevelopmentConfig {
  enableDebugMode: boolean;
  enableVerboseLogging: boolean;
  enableTestMode: boolean;
}

export interface FdaServerSettings {
  server: ServerConfig;
  features: FeaturesConfig;
  api: ApiConfig;
  caching: CachingConfig;
  performance: PerformanceConfig;
  security: SecurityConfig;
  development: DevelopmentConfig;
}

const defaults: FdaServerSettings = {
  server: {
    name: 'FDA MCP Server',
    version: '1.0.0',
    description: 'FDA MCP Server for drug and device information lookup',
    enableLogging: true,
    logLevel: 'info'
  },
  features: {
    tools: {
      enabled: true,
      fda_info: { enabled: true }
    },
    prompts: {
      enabled: true,
      fda_company_portfolio_analysis: { enabled: true },
      fda_drug_safety_profile: { enabled: true },
      fda_generic_competition_landscape: { enabled: true },
      fda_supply_chain_risk_assessment: { enabled: true },
      fda_regulatory_due_diligence: { enabled: true },
      fda_market_access_analysis: { enabled: true },
      fda_weekly_surveillance_report: { enabled: false }
    },
    resources: {
      enabled: true,
      current_safety_alerts: { enabled: true },
      trending_adverse_events: { enabled: true },
      emerging_safety_signals: { enabled: false },
      recent_approvals: { enabled: false },
      active_recalls: { enabled: true },
      current_shortages: { enabled: true },
      high_risk_therapeutic_areas: { enabled: true },
      regulatory_pathways: { enabled: false }
    }
  },
  api: {
    fda: {
      enabled: true,
      baseUrl: 'https://api.fda.gov',
      rateLimiting: {
        enabled: true,
        requestsPerMinute: 240,
        requestsPerDay: 120000
      },
      timeout: 30000,
      retries: 3
    }
  },
  caching: {
    enabled: true,
    defaultTtl: 300000,
    maxSize: 1000,
    cleanupInterval: 600000
  },
  performance: {
    enableMetrics: false,
    enableProfiling: false,
    maxConcurrentRequests: 10
  },
  security: {
    enableInputValidation: true,
    enableOutputSanitization: true,
    maxPayloadSize: '10mb'
  },
  development: {
    enableDebugMode: false,
    enableVerboseLogging: false,
    enableTestMode: false
  }
};

function merge(base: object, overrides: object): object {
  const result: Record<string, unknown> = { ...base };
  for (const [key, value] of Object.entries(overrides)) {
    const existing = result[key];
    if (Object.hasOwn(base, key) && existing && typeof existing === 'object') {
      if (value && typeof value === 'object' && !Array.isArray(value)) result[key] = merge(existing, value);
    } else if (key !== '__proto__' && (existing === undefined || typeof existing === typeof value)) {
      result[key] = value;
    }
  }
  return result;
}

class SettingsManager {
  private settings?: FdaServerSettings;

  loadSettings(): FdaServerSettings {
    if (this.settings) return this.settings;
    try {
      const path = join(process.cwd(), 'fda-config.json');
      const parsed = JSON.parse(readFileSync(path, 'utf8'));
      this.settings = merge(defaults, parsed) as FdaServerSettings;
    } catch (error) {
      logger.warn('Using default FDA settings', { reason: String(error) });
      this.settings = structuredClone(defaults);
    }
    return this.settings;
  }

  getSettings() { return this.loadSettings(); }

  private enabled(section: keyof FeaturesConfig): string[] {
    const features = this.getSettings().features[section];
    if (!features.enabled) return [];
    return Object.entries(features)
      .filter(([, value]) => value?.enabled === true)
      .map(([name]) => name);
  }

  getEnabledTools() { return this.enabled('tools'); }
  getEnabledResources() { return this.enabled('resources'); }
  getEnabledPrompts() { return this.enabled('prompts'); }
  isResourceEnabled(name: keyof ResourcesConfig) { return this.getEnabledResources().includes(name); }
}

export const settingsManager = new SettingsManager();
