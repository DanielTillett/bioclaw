import { compactReport } from './report.js';
import type { FdaRecallRecord } from '../types/fda.js';
import { BaseResource, ResourceContent } from './base.js';
import { logger } from '../logging/index.js';
import { FdaApiClient, getSharedFdaClient } from '../api/client.js';

function mapRecallRecord(record: FdaRecallRecord, fallbackClass: string) {
  return {
    recallNumber: record.recall_number ?? null,
    eventId: record.event_id ?? null,
    classification: record.classification || fallbackClass,
    status: record.status ?? null,
    reportDate: record.report_date ?? null,
    recallInitiationDate: record.recall_initiation_date ?? null,
    productDescription: record.product_description ?? null,
    recallingFirm: record.recalling_firm ?? null,
    reasonForRecall: record.reason_for_recall ?? null,
    distributionPattern: record.distribution_pattern ?? null,
    productQuantity: record.product_quantity ?? null,
    state: record.state ?? null,
    country: record.country ?? null
  };
}

export class ActiveRecallsResource extends BaseResource {
  constructor(private readonly fdaClient: FdaApiClient = getSharedFdaClient()) {
    super(
      'fda://recalls/active',
      'Active FDA Recalls',
      'Ongoing FDA drug recalls from OpenFDA Drug Enforcement database by classification',
      'application/json'
    );
  }

  async getContent(): Promise<ResourceContent> {
    const requestId = `recalls-${Date.now()}`;

    try {
      const classes = [
        { label: 'Class I', limit: 15 },
        { label: 'Class II', limit: 20 },
        { label: 'Class III', limit: 10 },
      ];
      const responses = await Promise.allSettled(classes.map(({ label, limit }, index) =>
        this.fdaClient.search({
          method: 'lookup_drug', search_type: 'recalls', limit,
          search_term: `status:"Ongoing" AND classification:"${label}"`,
        }, `${requestId}-class${index + 1}`)
      ));
      if (responses.every(response => response.status === 'rejected')) {
        const reason = responses.find(response => response.reason)?.reason;
        throw reason instanceof Error ? reason : new Error('All FDA recall API requests failed');
      }

      const groups = responses.map((response, index) => {
        const page = response.status === 'fulfilled' ? response.value : null;
        const rows = (page?.results ?? []).map(row => mapRecallRecord(row as FdaRecallRecord, classes[index].label));
        const total = page ? page.metadata?.total ?? rows.length : null;
        return {
          rows, outcome: page ? 'success' : 'failed',
          summary: { status: page ? 'ok' : 'failed', total, returned: page ? rows.length : null },
        };
      });
      const [first, second, third] = groups;
      const partialFailure = groups.some(group => group.summary.total === null);
      const knownOngoingDrugRecalls = groups.reduce((sum, group) => sum + (group.summary.total ?? 0), 0);
      const totalOngoingDrugRecalls = partialFailure ? null : knownOngoingDrugRecalls;

      const activeRecalls = {
        reportGenerated: new Date().toISOString(),
        scope: 'FDA Drug Enforcement API (status:"Ongoing")',
        partialFailure,
        totalOngoingDrugRecalls,
        ...(partialFailure ? { knownOngoingDrugRecallsFromSucceededClasses: knownOngoingDrugRecalls } : {}),
        classificationSummary: { classI: first.summary, classII: second.summary, classIII: third.summary },
        criticalRecalls: first.rows,
        classIIRecallsSample: second.rows,
        classIIIRecallsSample: third.rows,
        metadata: {
          dataSource: 'FDA OpenFDA API - Drug Enforcement Database (/drug/enforcement.json)',
          filterApplied: 'status:"Ongoing"',
          coverage: 'FDA-regulated drug products only (devices, biologics, and food are not queried by this resource)',
          apiCallsUsed: {
            classIRecalls: first.outcome,
            classIIRecalls: second.outcome,
            classIIIRecalls: third.outcome
          }
        }
      };

      return compactReport(this, activeRecalls, partialFailure ? 'partial' : 'real-time', {
        classIRecalls: first.summary.total, totalRecalls: totalOngoingDrugRecalls,
      }, activeRecalls.reportGenerated);
    } catch (error) {
      logger.error('Failed to generate active recalls resource', error as Error, {
        component: 'ACTIVE_RECALLS_RESOURCE'
      });

      const errorResponse = {
        error: 'Failed to retrieve active recalls data',
        message: (error as Error).message,
        timestamp: new Date().toISOString(),
        fallbackRecommendation: 'Check FDA recall database directly'
      };
      return compactReport(this, errorResponse, 'error', {}, errorResponse.timestamp);
    }
  }
}
