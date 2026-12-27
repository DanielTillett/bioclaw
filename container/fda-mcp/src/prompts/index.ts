import { McpServer } from '@modelcontextprotocol/sdk/server/mcp.js';
import { BasePrompt } from './base.js';
import { DrugSafetyPrompt } from './drug-safety.js';
import { CompetitiveIntelPrompt } from './competitive-intel.js';
import { GenericCompetitionPrompt } from './generic-competition.js';
import { SupplyChainPrompt } from './supply-chain.js';
import { RegulatoryIntelPrompt } from './regulatory-intel.js';
import { WeeklyMonitoringPrompt } from './weekly-monitoring.js';
import { MarketIntelPrompt } from './market-intel.js';
import { Registry } from '../utils/registry.js';
import { settingsManager } from '../config/settings.js';

export interface PromptRegistry {
  prompts: Map<string, BasePrompt>;
  register(prompt: BasePrompt): void;
  registerAll(server: McpServer): void;
  get(name: string): BasePrompt | undefined;
  clearCaches(requestId?: string): void;
}

export class FdaPromptRegistry extends Registry<BasePrompt> implements PromptRegistry {
  readonly prompts = this.entries;

  constructor() {
    super([
      new DrugSafetyPrompt(),
      new CompetitiveIntelPrompt(),
      new GenericCompetitionPrompt(),
      new SupplyChainPrompt(),
      new RegulatoryIntelPrompt(),
      new WeeklyMonitoringPrompt(),
      new MarketIntelPrompt()
    ]);
  }
}

export const promptRegistry = new FdaPromptRegistry();
export { BasePrompt, DrugSafetyPrompt, CompetitiveIntelPrompt, GenericCompetitionPrompt, SupplyChainPrompt, RegulatoryIntelPrompt, WeeklyMonitoringPrompt, MarketIntelPrompt };

export async function registerDefaultPrompts(server: McpServer) {
  promptRegistry.registerAll(server, settingsManager.getEnabledPrompts());
}
