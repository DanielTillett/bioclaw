import { tally, ranked } from './counts.js';
import { report, isoDate, query } from './report.js';
import type { FdaRecallRecord } from '../types/fda.js';
import { BaseResource, ResourceContent } from './base.js';
import { logger } from '../logging/index.js';
import { FdaApiClient, getSharedFdaClient } from '../api/client.js';

export class RecentSafetyAlertsResource extends BaseResource {
  constructor(private readonly fdaClient: FdaApiClient = getSharedFdaClient()) {
    super(
      'fda://safety/alerts/recent',
      'Recent Safety Alerts',
      'Recent FDA enforcement actions and safety alerts from the last 90 days',
      'application/json'
    );
  }

  async getContent(): Promise<ResourceContent> {
    const requestId = `safety-alerts-${Date.now()}`;

    try {
      const response = await query(this.fdaClient, '/drug/enforcement.json', {
        search: 'classification:("Class I" OR "Class II")', sort: 'recall_initiation_date:desc', limit: '50',
      }, requestId);
      const cutoff = new Date();
      cutoff.setDate(cutoff.getDate() - 90);
      type Action = FdaRecallRecord & { recall_initiation_date: string };
      const recentSafetyActions = ((response?.results ?? []) as FdaRecallRecord[]).filter((row): row is Action =>
        !!row.recall_initiation_date && new Date(isoDate(row.recall_initiation_date)) >= cutoff && row.status !== 'Terminated'
      );
      const alertsByClass = tally(recentSafetyActions, row => row.classification || 'Unknown');
      const alertsByReason = tally(recentSafetyActions, row => this.extractMainReason(row.reason_for_recall || 'Unknown'));
      const alerts = (classification: string, limit: number) => recentSafetyActions
        .filter(action => action.classification === classification)
        .slice(0, limit)
        .map(action => ({
          productName: action.product_description || 'Not specified',
          classification,
          reason: action.reason_for_recall || 'Not specified',
          recallingFirm: action.recalling_firm || 'Not specified',
          initiationDate: this.formatDate(action.recall_initiation_date),
          distributionPattern: action.distribution_pattern || 'Not specified',
          status: action.status || 'Unknown',
          ...(classification === 'Class I' ? { recallNumber: action.recall_number || 'Not available' } : {}),
        }));

      const safetyAlerts = {
        reportGenerated: new Date().toISOString(),
        analysisWindow: 'Last 90 days',
        totalActiveAlerts: recentSafetyActions.length,
        dataSource: 'FDA Drug Enforcement Database (OpenFDA)',

        urgentSafetyAlerts: alerts('Class I', 10),
        criticalSafetyAlerts: alerts('Class II', 15),
        alertsByClassification: alertsByClass,
        alertsByReason,

        topSafetyReasons: ranked(alertsByReason)
          .slice(0, 10)
          .map(([reason, count]) => ({
            reason: reason,
            alertCount: count,
            severity: this.assessReasonSeverity(reason)
          })),

        recentCriticalUpdates: recentSafetyActions
          .sort((a, b) => b.recall_initiation_date.localeCompare(a.recall_initiation_date))
          .slice(0, 5)
          .map((action) => ({
            date: this.formatDate(action.recall_initiation_date),
            classification: action.classification,
            product: action.product_description,
            reason: action.reason_for_recall,
            firm: action.recalling_firm
          })),

        summary: {
          totalAlerts: recentSafetyActions.length,
          classI: alertsByClass['Class I'] || 0,
          classII: alertsByClass['Class II'] || 0,
          ongoingActions: recentSafetyActions.filter((a) => a.status === 'Ongoing').length,
          completedActions: recentSafetyActions.filter((a) => a.status === 'Completed').length
        }
      };

      return report(this, safetyAlerts, 'current', {
        dataSource: 'FDA OpenFDA Enforcement API', lastQuery: new Date().toISOString(),
      });
    } catch (error) {
      logger.error('Failed to fetch current safety alerts', error as Error, {
        component: 'CURRENT_SAFETY_ALERTS_RESOURCE',
        requestId
      });

      const errorResponse = {
        error: 'Failed to retrieve current safety alerts data',
        message: (error as Error).message,
        timestamp: new Date().toISOString(),
        dataSource: 'FDA Drug Enforcement Database (OpenFDA) - Error occurred',
        fallbackRecommendation: 'Check FDA enforcement database directly at https://www.accessdata.fda.gov/scripts/ires/'
      };

      return report(this, errorResponse, 'error');
    }
  }

  private extractMainReason(fullReason: string): string {
    const reason = fullReason.toLowerCase();

    if (reason.includes('sterility') || reason.includes('contamination') || reason.includes('microbiological')) {
      return 'Sterility/Contamination';
    } else if (reason.includes('potency') || reason.includes('strength') || reason.includes('dose')) {
      return 'Potency/Strength Issues';
    } else if (reason.includes('labeling') || reason.includes('label')) {
      return 'Labeling Defects';
    } else if (reason.includes('stability') || reason.includes('degradation') || reason.includes('impurity')) {
      return 'Stability/Impurity';
    } else if (reason.includes('manufacturing') || reason.includes('production') || reason.includes('facility')) {
      return 'Manufacturing Defects';
    } else if (reason.includes('packaging') || reason.includes('container')) {
      return 'Packaging Defects';
    } else if (reason.includes('cgmp') || reason.includes('compliance') || reason.includes('deviation')) {
      return 'CGMP/Compliance Issues';
    } else {
      return 'Other Safety Issues';
    }
  }

  private assessReasonSeverity(reason: string): string {
    const highRisk = ['Sterility/Contamination', 'Potency/Strength Issues', 'CGMP/Compliance Issues'];
    const mediumRisk = ['Manufacturing Defects', 'Stability/Impurity'];
    const lowRisk = ['Labeling Defects', 'Packaging Defects'];

    if (highRisk.includes(reason)) return 'High';
    if (mediumRisk.includes(reason)) return 'Medium';
    if (lowRisk.includes(reason)) return 'Low';
    return 'Medium';
  }

  private formatDate(dateString: string): string {
    if (!dateString || dateString.length !== 8) return 'Unknown';

    return isoDate(dateString);
  }
}
