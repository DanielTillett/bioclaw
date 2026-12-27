import { BaseResource } from './base.js';
// ServerInfoResource removed - not needed
import { CurrentSafetyAlertsResource } from './current-safety-alerts.js';
import { TopDrugsByAdverseEventsResource } from './trending-adverse-events.js';
import { RecentSafetyAlertsResource } from './emerging-safety-signals.js';
import { RecentApprovalsResource } from './recent-approvals.js';
import { ActiveRecallsResource } from './active-recalls.js';
import { CurrentShortagesResource } from './current-shortages.js';
import { HighRiskTherapeuticAreasResource } from './high-risk-therapeutic-areas.js';
import { RegulatoryPathwaysResource } from './regulatory-pathways.js';
import type { McpServer } from '@modelcontextprotocol/sdk/server/mcp.js';
import { settingsManager } from '../config/settings.js';

const resources = {
  current_safety_alerts: CurrentSafetyAlertsResource,
  trending_adverse_events: TopDrugsByAdverseEventsResource,
  emerging_safety_signals: RecentSafetyAlertsResource,
  recent_approvals: RecentApprovalsResource,
  active_recalls: ActiveRecallsResource,
  current_shortages: CurrentShortagesResource,
  high_risk_therapeutic_areas: HighRiskTherapeuticAreasResource,
  regulatory_pathways: RegulatoryPathwaysResource
};

class ResourceRegistry {
  private readonly entries = new Map<string, BaseResource>();
  register(resource: BaseResource) { this.entries.set(resource.getUri(), resource); }
  get(uri: string) { return this.entries.get(uri); }
  has(uri: string) { return this.entries.has(uri); }
  count() { return this.entries.size; }
  clear() { this.entries.clear(); }
}

export const resourceRegistry = new ResourceRegistry();

export async function registerDefaultResources(server?: McpServer) {
  const enabled = settingsManager.getEnabledResources();
  for (const [key, Resource] of Object.entries(resources)) {
    if (!enabled.includes(key)) continue;
    const resource = new Resource();
    if (server) resource.register(server);
    resourceRegistry.register(resource);
  }
}

export {
  BaseResource,
  CurrentSafetyAlertsResource,
  TopDrugsByAdverseEventsResource,
  RecentSafetyAlertsResource,
  RecentApprovalsResource,
  ActiveRecallsResource,
  CurrentShortagesResource,
  HighRiskTherapeuticAreasResource,
  RegulatoryPathwaysResource
};
