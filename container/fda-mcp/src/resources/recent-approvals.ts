import { tally, ranked } from './counts.js';
import { report, isoDate } from './report.js';
import { BaseResource, ResourceContent } from './base.js';
import { logger } from '../logging/index.js';
import { FdaApiClient, getSharedFdaClient } from '../api/client.js';

export class RecentApprovalsResource extends BaseResource {
  constructor(private readonly fdaClient: FdaApiClient = getSharedFdaClient()) {
    super(
      'fda://approvals/recent',
      'Recent FDA Drug Approvals',
      'Latest drug and biologic approvals with market intelligence and competitive analysis',
      'application/json'
    );
  }

  private async approvals(cutoff: string) {
    const id = `approvals-${Date.now()}`;
    const search = (term: string) => this.fdaClient.search({
      method: 'lookup_drug', search_term: term, search_type: 'general', limit: 50,
    }, id);
    try {
      return await search(`submissions.submission_type:ORIG AND submissions.submission_status:AP AND submissions.submission_status_date:[${cutoff} TO 20991231]`);
    } catch (error) {
      logger.warn('Complex approval search failed, falling back to simple search',
        { error: (error as Error).message }, { component: 'RECENT_APPROVALS_RESOURCE' });
      return search('*');
    }
  }

  async getContent(): Promise<ResourceContent> {
    try {
      const cutoffDate = new Date();
      cutoffDate.setDate(cutoffDate.getDate() - 90);
      const year = cutoffDate.toISOString().slice(0, 4);
      const month = String(cutoffDate.getMonth() + 1).padStart(2, '0');
      const day = String(cutoffDate.getDate()).padStart(2, '0');
      const approvalResponse = await this.approvals(year + month + day);
      const results = approvalResponse.results || [];

      const recentApprovals = [];
      for (const drug of results) {
        const approval = drug?.submissions?.find(sub =>
          sub.submission_type === 'ORIG' && sub.submission_status === 'AP');
        if (!approval?.submission_status_date) continue;
        const approvalDate = isoDate(approval.submission_status_date);
        if (Date.now() - Date.parse(approvalDate) > 90 * 86_400_000) continue;

        const label = drug.openfda;
        const product = drug.products?.[0];
        const ingredients = product?.active_ingredients;
        const genericName = label?.generic_name?.[0] || ingredients?.[0]?.name || 'Unknown Generic';
        const reviewType = approval.review_priority === 'PRIORITY' ? 'Priority Review' : 'Standard Review';
        recentApprovals.push({
          applicationNumber: drug.application_number || 'Unknown',
          approvalDate,
          tradeName: label?.brand_name?.[0] || product?.brand_name || 'Unknown Brand',
          genericName,
          applicant: label?.manufacturer_name?.[0] || drug.sponsor_name || 'Unknown Manufacturer',
          therapeuticClass: label?.pharm_class_epc?.[0] || label?.pharm_class_moa?.[0] || 'General Medicine',
          indication: `FDA approved for ${ingredients?.map(item => item.name).join(', ') || genericName}`,
          reviewType,
          designations: [],
          regulatoryNotes: `FDA approval date: ${approvalDate} (${reviewType} pathway)`,
        });
        if (recentApprovals.length === 10) break;
      }

      recentApprovals.sort((a, b) => Date.parse(b.approvalDate) - Date.parse(a.approvalDate));
      const priorityCount = recentApprovals.filter(row => row.reviewType === 'Priority Review').length;

      const approvalData = {
        reportPeriod: 'Last 90 days (live FDA data)',
        lastUpdated: new Date().toISOString(),
        totalApprovals: recentApprovals.length,

        summary: {
          totalApprovals: recentApprovals.length,
          priorityReviews: priorityCount,
          standardReviews: recentApprovals.length - priorityCount
        },

        recentApprovals,

        applicantAnalysis: ranked(tally(recentApprovals, row => row.applicant))
          .slice(0, 5).map(([company, approvals]) => ({ company, approvals })),
        therapeuticClassAnalysis: ranked(tally(recentApprovals, row => row.therapeuticClass))
          .map(([therapeuticClass, count]) => ({ therapeuticClass, count })),

        metadata: {
          dataSource: 'FDA OpenFDA API - Drug Applications Database',
          analysisScope: 'Last 90 days only - real FDA approval dates',
          updateFrequency: 'Dynamic - fetched live on every request',
          methodology: 'No caching - fresh FDA API call each time',
          queryWindow: `${cutoffDate.toISOString().split('T')[0]} to ${new Date().toISOString().split('T')[0]}`,
          apiCallsUsed: {
            drugApprovals: 'success',
            totalRecords: results.length,
            actualApprovals: recentApprovals.length
          }
        }
      };

      return report(this, approvalData, 'live-dynamic', {
        totalApprovals: approvalData.totalApprovals, queryWindow: approvalData.metadata.queryWindow,
      });
    } catch (error) {
      logger.error('Failed to generate recent approvals resource', error as Error, {
        component: 'RECENT_APPROVALS_RESOURCE'
      });

      const errorResponse = {
        error: 'Failed to retrieve recent approval data',
        message: (error as Error).message,
        timestamp: new Date().toISOString(),
        fallbackRecommendation: 'Check FDA Orange Book and Purple Book directly'
      };

      return report(this, errorResponse, 'error');
    }
  }
}
