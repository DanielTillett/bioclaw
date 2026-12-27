import { compactReport, isoDate } from './report.js';
import type { FdaLabelRecord, FdaRecallRecord } from '../types/fda.js';
import { BaseResource, ResourceContent } from './base.js';
import { logger } from '../logging/index.js';
import { FdaApiClient, getSharedFdaClient } from '../api/client.js';

function formatOpenFdaDate(raw?: string): string | null {
  if (!raw || typeof raw !== 'string') return null;
  const trimmed = raw.trim();
  if (/^\d{8}$/.test(trimmed)) {
    return isoDate(trimmed);
  }
  return trimmed;
}

export class CurrentSafetyAlertsResource extends BaseResource {
  constructor(private readonly fdaClient: FdaApiClient = getSharedFdaClient()) {
    super(
      'fda://safety/alerts/current',
      'Current FDA Safety Alerts',
      'Sample of FDA boxed-warning drug labels and ongoing Class I drug recalls from OpenFDA',
      'application/json'
    );
  }

  async getContent(): Promise<ResourceContent> {
    const requestId = `safety-alerts-${Date.now()}`;

    try {
      const [warnings, recalls] = await Promise.allSettled([
        this.fdaClient.search({
          method: 'lookup_drug', search_type: 'label', search_term: '_exists_:boxed_warning', limit: 10,
        }, `${requestId}-blackbox`),
        this.fdaClient.search({
          method: 'lookup_drug', search_type: 'recalls', limit: 5,
          search_term: 'status:"Ongoing" AND classification:"Class I"',
        }, `${requestId}-recalls`),
      ]);
      const blackBoxData = warnings.status === 'fulfilled' ? warnings.value : null;
      const recallData = recalls.status === 'fulfilled' ? recalls.value : null;
      const recentAlerts = [
        ...(blackBoxData?.results ?? []).slice(0, 5).flatMap(row => warningAlert({ ...row })),
        ...(recallData?.results ?? []).slice(0, 5).map(row => recallAlert(row as FdaRecallRecord)),
      ];
      const criticalCount = recentAlerts.filter(alert => alert.severity === 'critical').length;

      const safetyAlerts = {
        retrievedAt: new Date().toISOString(),
        alertCount: recentAlerts.length,
        criticalAlerts: criticalCount,
        totalMatchingBoxedWarningLabels: blackBoxData?.metadata?.total ?? null,
        totalMatchingOngoingClassIRecalls: recallData?.metadata?.total ?? null,
        recentAlerts,
        metadata: {
          dataSource: 'FDA OpenFDA API - Drug Labels (/drug/label.json) and Drug Enforcement (/drug/enforcement.json)',
          note: 'Boxed warning labels are an unsorted OpenFDA sample; dates reflect label effective_time or recall report_date when present.',
          apiCallsUsed: {
            blackBoxWarnings: blackBoxData ? 'success' : 'failed',
            recalls: recallData ? 'success' : 'failed'
          }
        }
      };

      return compactReport(this, safetyAlerts, 'real-time', {
        criticalAlertsCount: safetyAlerts.criticalAlerts,
      }, safetyAlerts.retrievedAt);
    } catch (error) {
      logger.error('Failed to generate safety alerts resource', error as Error, {
        component: 'SAFETY_ALERTS_RESOURCE'
      });

      const errorResponse = {
        error: 'Failed to retrieve current safety alerts',
        message: (error as Error).message,
        timestamp: new Date().toISOString(),
        fallbackRecommendation: 'Check FDA.gov safety communications directly'
      };
      return compactReport(this, errorResponse, 'error', {}, errorResponse.timestamp);
    }
  }
}

function summary(text: string) {
  return text.length > 200 ? text.slice(0, 200) + '...' : text;
}

function warningAlert(label: FdaLabelRecord) {
  const text = label.boxed_warning?.[0];
  if (!text) return [];
  const brand = label.openfda?.brand_name?.[0] || 'Unknown Brand';
  const generic = label.openfda?.generic_name?.[0] || 'Unknown Generic';
  return [{
    id: label.set_id || label.id || null,
    effectiveDate: formatOpenFdaDate(label.effective_time),
    type: 'Black Box Warning',
    severity: /death|life-threatening/i.test(text) ? 'critical' : 'warning',
    title: `Black Box Warning for ${brand} (${generic})`,
    summary: summary(text),
    affectedProducts: [brand],
    fdaUrl: 'https://www.fda.gov/drugs/drug-safety-and-availability',
  }];
}

function recallAlert(recall: FdaRecallRecord) {
  const product = recall.product_description || 'Unknown Product';
  return {
    id: recall.recall_number || recall.event_id || null,
    reportDate: formatOpenFdaDate(recall.report_date),
    recallInitiationDate: formatOpenFdaDate(recall.recall_initiation_date),
    status: recall.status || null,
    type: 'Class I Recall Alert',
    severity: 'critical',
    title: `Class I Recall: ${product}`,
    summary: summary(recall.reason_for_recall || 'Safety concern'),
    affectedProducts: [product],
    fdaUrl: 'https://www.fda.gov/safety/recalls-market-withdrawals-safety-alerts',
  };
}
