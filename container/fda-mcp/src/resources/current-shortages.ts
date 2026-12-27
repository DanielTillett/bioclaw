import { tally, ranked } from './counts.js';
import { compactReport, query } from './report.js';
import { BaseResource, ResourceContent } from './base.js';
import { logger } from '../logging/index.js';
import { FdaApiClient, getSharedFdaClient } from '../api/client.js';

interface Shortage {
  package_ndc?: string;
  presentation?: string;
  therapeutic_category?: string[];
  resolved_note?: string;
  status?: string;
  generic_name?: string;
  proprietary_name?: string;
  company_name?: string;
  update_date?: string;
  change_date?: string;
}

export class CurrentShortagesResource extends BaseResource {
  constructor(private readonly fdaClient: FdaApiClient = getSharedFdaClient()) {
    super(
      'fda://shortages/current',
      'Current Drug Shortages',
      'Current active drug shortages from FDA Drug Shortage Database with accurate total and sample disclosures',
      'application/json'
    );
  }

  async getContent(): Promise<ResourceContent> {
    const requestId = `shortages-current-${Date.now()}`;

    try {
      const shortageResponse = await query(this.fdaClient, '/drug/shortages.json', {
        search: 'status:"Current"', limit: '100',
      }, requestId);
      const shortageData = (shortageResponse?.results || []) as Shortage[];
      const totalMatching = (shortageResponse?.meta?.results as { total?: number } | undefined)?.total ?? shortageData.length;

      const drugs = tally(shortageData, row => row.generic_name);
      const therapeuticAreas = {
        mostAffectedDrugsInSample: ranked(drugs).slice(0, 10)
          .map(([genericName, shortageCountInSample]) => ({ genericName, shortageCountInSample })),
        distinctGenericsInSample: Object.keys(drugs).length,
      };
      const shortagesByStatus = tally(shortageData, row => row.status || 'Unknown');
      const returnedList = shortageData.slice(0, 20);
      const isUpstreamSampleTruncated = totalMatching > shortageData.length;
      const isReturnedListTruncated = totalMatching > returnedList.length;

      const result = {
        reportGenerated: new Date().toISOString(),
        totalCurrentShortages: totalMatching,
        sampledCount: shortageData.length,
        returnedCount: returnedList.length,
        isTruncated: isReturnedListTruncated,
        isUpstreamSampleTruncated,
        isReturnedListTruncated,
        dataSource: 'FDA Drug Shortage Database (OpenFDA)',

        currentShortages: returnedList.map((shortage) => ({
          productName: shortage.proprietary_name || shortage.generic_name || 'Unknown Product',
          genericName: shortage.generic_name || 'Not specified',
          ndc: shortage.package_ndc || 'Not available',
          presentation: shortage.presentation || 'Not specified',
          status: shortage.status || 'Unknown',
          company: shortage.company_name || 'Not specified',
          therapeuticCategory: shortage.therapeutic_category?.join(', ') || 'Not specified',
          lastUpdate: shortage.update_date || shortage.change_date || null,
          resolvedNote: shortage.resolved_note || null
        })),

        sampleBreakdownByStatus: shortagesByStatus,
        sampleTherapeuticImpact: therapeuticAreas,

        recentUpdatesInSample: [...shortageData]
          .sort((a, b) => new Date(b.update_date || b.change_date || 0).getTime() - new Date(a.update_date || a.change_date || 0).getTime())
          .slice(0, 10)
          .map((shortage) => ({
            productName: shortage.proprietary_name || shortage.generic_name,
            genericName: shortage.generic_name,
            status: shortage.status,
            company: shortage.company_name,
            lastUpdate: shortage.update_date || shortage.change_date || null,
            resolvedNote: shortage.resolved_note || null
          })),

        summary: {
          totalCurrentShortagesInFda: totalMatching,
          recordsExaminedInSample: shortageData.length,
          returnedSampleSize: returnedList.length,
          isTruncated: isReturnedListTruncated,
          isUpstreamSampleTruncated,
          isReturnedListTruncated
        },

        resourceLinks: {
          fdaShortageDatabase: 'https://www.accessdata.fda.gov/scripts/drugshortages/',
          reportShortage: 'https://www.fda.gov/drugs/drug-shortages/reporting-drug-shortages',
          guidanceDocuments: 'https://www.fda.gov/drugs/drug-shortages'
        },

        disclaimer: 'This data is sourced from the FDA Drug Shortage Database via OpenFDA API. Summary breakdowns reflect the sampled records returned by OpenFDA, not necessarily all records when truncated.',

        metadata: {
          apiSource: 'OpenFDA Drug Shortages endpoint (/drug/shortages.json?search=status:"Current"&limit=100)',
          updateFrequency: 'Updated as manufacturers report to FDA',
          lastQuery: new Date().toISOString()
        }
      };

      return compactReport(this, result, 'real-time', {
        totalShortages: totalMatching, sampledShortages: shortageData.length, dataSource: 'FDA OpenFDA API',
      }, result.reportGenerated);
    } catch (error) {
      logger.error('Failed to fetch current drug shortages', error as Error, {
        component: 'CURRENT_SHORTAGES_RESOURCE',
        requestId
      });

      const errorResponse = {
        error: 'Failed to retrieve current drug shortage data',
        message: (error as Error).message,
        timestamp: new Date().toISOString(),
        fallbackRecommendation: 'Check FDA Drug Shortage Database directly at https://www.accessdata.fda.gov/scripts/drugshortages/',
        dataSource: 'FDA Drug Shortage Database (OpenFDA) - Error occurred'
      };
      return compactReport(this, errorResponse, 'error', { totalShortages: 0 }, errorResponse.timestamp);
    }
  }
}
