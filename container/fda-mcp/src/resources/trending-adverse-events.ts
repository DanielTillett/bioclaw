import { compactReport, query, isoDate } from './report.js';
import { countBuckets, total, type CountBucket } from './counts.js';
import { BaseResource, ResourceContent } from './base.js';
import { logger } from '../logging/index.js';
import { FdaApiClient, getSharedFdaClient } from '../api/client.js';

export class TopDrugsByAdverseEventsResource extends BaseResource {
  constructor(private readonly fdaClient: FdaApiClient = getSharedFdaClient()) {
    super(
      'fda://safety/top-drugs-aes',
      'Top Drugs by Adverse Events',
      'Top 10 drugs with the most adverse event drug mentions in FAERS over the most recent available window',
      'application/json'
    );
  }

  private formatDate(date: Date): string {
    return date.getFullYear().toString() +
           (date.getMonth() + 1).toString().padStart(2, '0') +
           date.getDate().toString().padStart(2, '0');
  }

  private calculateDateRange(days: number): { startDate: string; endDate: string } {
    const today = new Date();
    const start = new Date(today);
    // OpenFDA [start TO end] is inclusive of both endpoints, so an N-day window spans (N - 1) days back
    start.setDate(today.getDate() - Math.max(0, days - 1));
    return {
      startDate: this.formatDate(start),
      endDate: this.formatDate(today)
    };
  }

  private async fetchTopDrugsByAdverseEvents(requestId: string) {
    for (const days of [30, 90, 365]) {
      const { startDate, endDate } = this.calculateDateRange(days);
      const search = `receivedate:[${startDate} TO ${endDate}]`;
      const response = await query(this.fdaClient, '/drug/event.json', {
        search, count: 'patient.drug.medicinalproduct.exact', limit: '10',
      }, `${requestId}-w${days}`);

      // A valid empty response or a service error must not silently change the window.
      if (response._notFound && days !== 365) continue;
      const error = response.error as { message?: string; code?: string } | undefined;
      if (error) throw new Error(`FDA API error: ${error.message || error.code || 'Unknown error'}`);
      if (!response.results?.length) break;
      return {
        topDrugs: countBuckets(response.results), search, windowDays: days,
        analysisWindow: `${isoDate(startDate)} to ${isoDate(endDate)}`,
      };
    }
    throw new Error('No adverse events data found in the specified time period');
  }

  private async seriousEvents(drugs: CountBucket[], dates: string, requestId: string) {
    const rows = await Promise.all(drugs.slice(0, 5).map(async ({ term: drug }, index) => {
      try {
        const escaped = drug.replace(/["\\]/g, '\\$&');
        const data = await query(this.fdaClient, '/drug/event.json', {
          search: `patient.drug.medicinalproduct:"${escaped}" AND serious:1 AND ${dates}`,
          count: 'patient.reaction.reactionmeddrapt.exact', limit: '5',
        }, `${requestId}-serious-${index}`);
        if (data.results?.length) return { drug, topReactions: countBuckets(data.results) };
      } catch (error) {
        logger.warn(`Failed to fetch serious events for drug: ${drug}`, {
          error: error instanceof Error ? error.message : String(error),
        }, { component: 'TOP_DRUGS_AES_RESOURCE' });
      }
      return null;
    }));
    return rows.filter(row => row !== null);
  }

  async getContent(): Promise<ResourceContent> {
    const requestId = `trending-aes-${Date.now()}`;

    try {
      logger.info('Fetching top drugs by adverse events', {
        component: 'TOP_DRUGS_AES_RESOURCE',
        requestId
      });

      const { topDrugs, search, windowDays, analysisWindow } = await this.fetchTopDrugsByAdverseEvents(requestId);
      const seriousEventsData = await this.seriousEvents(topDrugs, search, requestId);
      const totalDrugMentionsTop10 = total(topDrugs);

      const trendingAnalysis = {
        reportGenerated: new Date().toISOString(),
        analysisWindow,
        analysisPeriod: `Last ${windowDays} days`,
        windowDays,
        fellBackFrom30Days: windowDays !== 30,
        dataSource: 'FDA Adverse Event Reporting System (FAERS)',

        summary: {
          totalTopDrugs: topDrugs.length,
          totalDrugMentionsTop10,
          averageMentionsPerDrug: topDrugs.length > 0 ? Math.round(totalDrugMentionsTop10 / topDrugs.length) : 0,
          countUnit: 'drug_mentions (not unique reports; a single report can list multiple drugs)',
          dataFreshness: 'Real-time from FAERS database'
        },

        topDrugsByAdverseEvents: topDrugs.map((drug, index: number) => ({
          rank: index + 1,
          drugName: drug.term,
          drugMentionCount: drug.count,
          percentageOfTop10Mentions: totalDrugMentionsTop10 > 0
            ? ((drug.count / totalDrugMentionsTop10) * 100).toFixed(1)
            : '0.0'
        })),

        seriousEventsAnalysis: seriousEventsData.map(drugData => ({
          drugName: drugData.drug,
          windowDays,
          topSeriousReactions: drugData.topReactions.slice(0, 3).map((reaction) => ({
            reaction: reaction.term,
            count: reaction.count
          }))
        })),

        trendingInsights: this.generateTrendingInsights(topDrugs, totalDrugMentionsTop10, windowDays),

        methodology: {
          dataSource: 'FDA FAERS (Adverse Event Reporting System)',
          countMethod: 'Aggregated by medicinalproduct.exact using OpenFDA count API',
          timeWindow: `Rolling ${windowDays}-day window (${analysisWindow})`,
          includedEvents: 'All adverse events (serious and non-serious); serious breakdown filtered by serious:1 over the same window',
          limitations: [
            'Voluntary reporting system - underreporting expected',
            'Counts reflect drug mention volume, not incidence rates or unique patient reports',
            'FAERS data has a reporting lag, so 30-day queries may fall back to 90 or 365 days',
            'Drug name variations may affect aggregation'
          ]
        },

        metadata: {
          queryDate: new Date().toISOString(),
          fdaApiEndpoint: 'drug/event.json with count parameter',
          processingNote: 'Data includes all medicinal products reported in adverse events',
          updateFrequency: 'Real-time (updated when resource is accessed)'
        }
      };

      return compactReport(this, trendingAnalysis, 'real-time', {
        analysisWindow, windowDays, totalDrugsAnalyzed: topDrugs.length,
      }, trendingAnalysis.reportGenerated);
    } catch (error) {
      logger.error('Failed to fetch top drugs by adverse events data', error as Error, {
        component: 'TOP_DRUGS_AES_RESOURCE',
        requestId
      });

      const errorResponse = {
        error: 'Failed to retrieve top drugs by adverse events data',
        message: (error as Error).message,
        timestamp: new Date().toISOString(),
        fallbackRecommendation: 'Check FDA FAERS database directly or try again later',
        dataSource: 'FDA Adverse Event Reporting System (FAERS)'
      };
      return compactReport(this, errorResponse, 'error', {}, errorResponse.timestamp);
    }
  }

  private generateTrendingInsights(topDrugs: CountBucket[], totalMentions: number, windowDays: number): string[] {
    const insights: string[] = [];

    if (topDrugs.length > 0 && totalMentions > 0) {
      const topDrug = topDrugs[0];
      const topDrugPercentage = ((topDrug.count / totalMentions) * 100).toFixed(1);
      insights.push(`${topDrug.term} leads with ${topDrug.count} drug mentions (${topDrugPercentage}% of top 10 mentions over the last ${windowDays} days)`);
    }

    if (topDrugs.length >= 3 && totalMentions > 0) {
      const top3Total = total(topDrugs.slice(0, 3));
      const top3Percentage = ((top3Total / totalMentions) * 100).toFixed(1);
      insights.push(`Top 3 drugs account for ${top3Percentage}% of top-10 drug mentions in this ${windowDays}-day window`);
    }

    insights.push(`Analysis based on ${totalMentions} total drug mentions across the top ${topDrugs.length} drugs in FAERS`);
    return insights;
  }
}
