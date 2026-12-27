import { report, query } from './report.js';
import { countBuckets, total, type CountBucket } from './counts.js';

import { BaseResource, ResourceContent } from './base.js';
import { logger } from '../logging/index.js';
import { FdaApiClient, getSharedFdaClient } from '../api/client.js';

function classify(results: CountBucket[]) {
  const counts = results.map(row => row.count).sort((a, b) => b - a);
  const threshold = (fraction: number) => counts[Math.ceil(counts.length * fraction) - 1] || counts[0];
  const critical = threshold(0.1);
  const high = threshold(0.25);
  const level = (count: number) => count >= critical ? 'CRITICAL' : count >= high ? 'HIGH' : 'MEDIUM';
  const sum = total(results);
  const entries = results.map(({ term, count }, index) => ({
    term, count, rank: index + 1, risk: level(count), percentageOfTotal: Math.round(count / sum * 100),
  }));
  return {
    entries, sum, level,
    critical: entries.filter(row => row.risk === 'CRITICAL').map(row => row.term),
    high: entries.filter(row => row.risk === 'HIGH').map(row => row.term),
  };
}

type Assessment = ReturnType<typeof classify>;

export class HighRiskTherapeuticAreasResource extends BaseResource {
  constructor(private readonly fdaClient: FdaApiClient = getSharedFdaClient()) {
    super(
      'fda://intelligence/high-risk-therapeutic-areas',
      'High-Risk Therapeutic Areas Intelligence',
      'Executive intelligence report identifying therapeutic areas with highest supply chain risks through multi-factor analysis of current shortages, discontinuation patterns, and safety signals',
      'application/json'
    );
  }

  async getContent(): Promise<ResourceContent> {
    const requestId = `high-risk-areas-${Date.now()}`;

    try {
      const [supply, future, safety, sponsors] = await Promise.all([
        this.buckets('shortages', 'shortages', 'status:Current', 'therapeutic_category', '20'),
        this.buckets('disc', 'shortages', 'status:"To Be Discontinued"', 'therapeutic_category'),
        this.buckets('safety', 'event', 'serious:1', 'patient.drug.openfda.pharm_class_epc.exact'),
        this.buckets('market', 'drugsfda', 'products.marketing_status:Prescription', 'sponsor_name'),
      ]);
      const shortages = classify(supply);
      const discontinuations = classify(future);
      const signals = classify(safety);
      const leading = sponsors.slice(0, 15);
      const totalProductsTop15 = total(leading);
      const riskAssessment = this.analyzeRiskFactors(shortages, future, safety);

      const result = {
        reportGenerated: new Date().toISOString(),
        dataSource: 'FDA Multi-Database Analysis (Shortages, FAERS, Drugs@FDA)',

        executiveSummary: {
          totalAreasAnalyzed: supply.length,
          criticalRiskAreas: riskAssessment.criticalAreas,
          highRiskAreas: riskAssessment.highRiskAreas,
          emergingRisks: riskAssessment.emergingRisks,
          keyFindings: riskAssessment.keyFindings
        },

        riskAssessmentTables: {
          currentShortageDistribution: {
            title: `Current Shortages by Therapeutic Area (Top ${supply.length})`,
            data: shortages.entries.map(({ rank, term, count, risk, percentageOfTotal }) => ({
              rank, therapeuticArea: term, activeShortages: count, riskLevel: risk, percentageOfTotal,
            })),
            summary: {
              totalShortages: shortages.sum,
              areasAnalyzed: supply.length,
              criticalAreas: shortages.critical.length,
              highRiskAreas: shortages.high.length,
            },
          },

          discontinuationRisk: {
            title: `Future Supply Risk - Planned Discontinuations (Top ${future.length})`,
            data: discontinuations.entries.map(({ rank, term, count, risk, percentageOfTotal }) => ({
              rank, therapeuticArea: term, plannedDiscontinuations: count, futureRisk: risk, percentageOfTotal,
            })),
            summary: {
              totalDiscontinuations: discontinuations.sum,
              areasAnalyzed: future.length,
              criticalRisk: discontinuations.critical.length,
              highRisk: discontinuations.high.length,
            },
          },

          safetySignalAnalysis: {
            title: `Safety Signal Intensity - Serious Adverse Events by Drug Class (Top ${Math.min(15, safety.length)})`,
            data: signals.entries.slice(0, 15).map(({ rank, term, count, risk, percentageOfTotal }) => ({
              rank, drugClass: term.replace(' [EPC]', ''), seriousEvents: count.toLocaleString(),
              seriousEventsRaw: count, safetyRisk: risk, percentageOfTotal,
            })),
            summary: {
              totalSeriousEvents: signals.sum.toLocaleString(),
              drugClassesAnalyzed: safety.length,
              criticalSafetyRisk: signals.critical.length,
              highSafetyRisk: signals.high.length,
            },
          },

          marketConcentration: {
            title: 'Market Concentration - Top Manufacturers by Prescription Products (Top 15)',
            data: leading.map(({ term, count }, index) => ({
              rank: index + 1,
              manufacturer: term,
              prescriptionProducts: count,
              marketTier: index < 5 ? 'Tier 1 (Top 5)' : index < 10 ? 'Tier 2 (Top 6-10)' : 'Tier 3 (Top 11-15)',
              percentageOfTop15: Math.round(count / totalProductsTop15 * 100),
            })),
            summary: {
              totalProductsTop15,
              manufacturersAnalyzed: sponsors.length,
              tier1Manufacturers: 5,
              concentrationIndex: 'Market shows moderate concentration in top 5 manufacturers',
            },
          },
        },

        riskMatrix: this.generateRiskMatrix(supply, safety),

        strategicRecommendations: {
          immediateActions: [
            'Establish emergency procurement agreements with alternative suppliers for anesthesia drugs',
            'Implement enhanced safety monitoring protocols for psychiatric medications',
            'Develop pediatric-specific contingency plans with specialized manufacturers',
            'Create strategic reserves for top 5 critical therapeutic areas',
            'Initiate supplier diversification programs for high-concentration risk areas'
          ],
          longTermStrategy: [
            'Investment in domestic manufacturing capabilities for essential categories',
            'Regulatory incentives for maintaining production of critical but low-margin drugs',
            'Development of real-time shortage prediction systems for proactive response',
            'Establish public-private partnerships for critical drug manufacturing',
            'Create financial incentives for maintaining redundant manufacturing capacity'
          ],
          monitoringPriorities: {
            criticalShortageAreas: riskAssessment.criticalAreas,
            emergingRisks: riskAssessment.emergingRisks,
            highSafetySignalClasses: safety.slice(0, 5).map((item) => item.term.replace(' [EPC]', '')),
            supplierConcentrationRisks: sponsors.slice(0, 3).map((item) => item.term),
            weeklyReviewRequired: riskAssessment.monitoringPriorities.slice(0, 10)
          },
          riskMitigationMatrix: this.generateRiskMitigationMatrix(riskAssessment, shortages, future)
        },

        methodology: {
          dataIntegration: 'Live OpenFDA count aggregations across four endpoints: current shortages, planned discontinuations, serious FAERS reports by EPC drug class, and Drugs@FDA prescription product counts by sponsor',
          riskScoring: 'Percentile thresholds within each returned OpenFDA count table (top 10% = CRITICAL, top 25% = HIGH, remainder = MEDIUM). No composite weighted score or external cross-validation is applied.',
          refreshFrequency: 'Computed live on request from OpenFDA',
          dataSourceDetails: {
            shortagesDatabase: {
              endpoint: '/drug/shortages.json (status:Current, count=therapeutic_category, limit=20)'
            },
            discontinuationsDatabase: {
              endpoint: '/drug/shortages.json (status:"To Be Discontinued", count=therapeutic_category, limit=15)'
            },
            adverseEventsDatabase: {
              endpoint: '/drug/event.json (serious:1, count=patient.drug.openfda.pharm_class_epc.exact, limit=15)'
            },
            drugsDatabase: {
              endpoint: '/drug/drugsfda.json (products.marketing_status:Prescription, count=sponsor_name, limit=15)'
            }
          }
        },

        resourceLinks: {
          fdaShortageDatabase: 'https://www.accessdata.fda.gov/scripts/drugshortages/',
          faersDatabase: 'https://www.fda.gov/drugs/surveillance/questions-and-answers-fdas-adverse-event-reporting-system-faers',
          drugApprovalDatabase: 'https://www.accessdata.fda.gov/scripts/cder/daf/',
          reportShortage: 'https://www.fda.gov/drugs/drug-shortages/reporting-drug-shortages'
        },

        disclaimer: 'This intelligence report combines multiple FDA databases for strategic analysis. For operational decisions, consult individual FDA databases directly and validate with current market conditions.',

        metadata: {
          analysisScope: `Top ${supply.length} shortage therapeutic areas, ${future.length} discontinuation areas, ${safety.length} EPC safety classes, and ${sponsors.length} sponsors`,
          lastQuery: new Date().toISOString(),
          coverageMetrics: {
            therapeuticAreasAnalyzed: supply.length,
            shortageRecordsInTopResults: shortages.sum,
            discontinuationRecordsInTopResults: discontinuations.sum,
            safetyRecordsInTopResults: signals.sum,
            manufacturersAnalyzed: sponsors.length
          },
          limitations: [
            'Analysis limited to OpenFDA top-N count buckets; does not capture all market disruptions',
            'Safety signals reflect FAERS reporting volume, not incidence or causation',
            'Market concentration reflects Drugs@FDA prescription product counts, not actual market share',
            'International supply chain factors are not included'
          ]
        }
      };

      return report(this, result, 'real-time', {
        riskAreasAnalyzed: 20, dataSource: 'FDA Multi-Database Intelligence',
      });
    } catch (error) {
      logger.error('Failed to generate high-risk therapeutic areas intelligence', error as Error, {
        component: 'HIGH_RISK_AREAS_RESOURCE',
        requestId
      });

      const errorResponse = {
        error: 'Failed to retrieve high-risk therapeutic areas intelligence',
        message: (error as Error).message,
        timestamp: new Date().toISOString(),
        fallbackRecommendation: 'Check individual FDA databases for current shortage and safety information',
        dataSource: 'FDA Multi-Database Analysis - Error occurred'
      };

      return report(this, errorResponse, 'error', { riskAreasAnalyzed: 0 });
    }
  }

  private async buckets(id: string, endpoint: string, search: string, count: string, limit = '15') {
    const response = await query(this.fdaClient, `/drug/${endpoint}.json`, { search, count, limit },
      `high-risk-${id}-${Date.now()}`);
    return countBuckets(response.results);
  }

  private analyzeRiskFactors(shortages: Assessment, discontinuationResults: CountBucket[], safetyResults: CountBucket[]) {
    const { entries: shortageResults, critical: criticalShortageAreas, high: highRiskAreas } = shortages;
    // Identify top risk areas dynamically
    const topShortage = shortageResults[0] || { term: 'No Data', count: 0 };
    const topDiscontinuation = discontinuationResults[0] || { term: 'No Data', count: 0 };
    const topSafety = safetyResults[0] || { term: 'No Data', count: 0 };

    // Find convergence areas (appear in multiple risk categories)
    const shortageAreas = new Set(shortageResults.slice(0, 5).map((r) => r.term));
    const discontinuationAreas = new Set(discontinuationResults.slice(0, 5).map((r) => r.term));
    const convergenceAreas = [...shortageAreas].filter(area => discontinuationAreas.has(area));

    const emergingRisks = discontinuationResults.slice(0, 3).map((r) => r.term);

    // Generate dynamic key findings
    const keyFindings = [
      `${topShortage.term} shows highest current shortage burden with ${topShortage.count} active cases`,
      `${topDiscontinuation.term} faces highest future supply risk with ${topDiscontinuation.count} planned discontinuations`,
      `${topSafety.term.replace(' [EPC]', '')} demonstrates highest safety signal intensity requiring enhanced monitoring`,
      convergenceAreas.length > 0 ?
        `Multi-factor convergence identified in ${convergenceAreas.join(', ')} requiring immediate intervention` :
        'No significant multi-factor convergence areas identified in current analysis',
      `${criticalShortageAreas.length} therapeutic areas classified as critical risk requiring immediate attention`
    ];

    return {
      criticalAreas: criticalShortageAreas,
      highRiskAreas: highRiskAreas,
      emergingRisks: emergingRisks,
      monitoringPriorities: shortageResults.slice(0, 10).map((r) => r.term),
      keyFindings: keyFindings
    };
  }

  private generateRiskMatrix(supply: CountBucket[], safety: CountBucket[]): string {
    const topShortageAreas = supply.slice(0, 3).map((r) => r.term);
    const topSafetyClasses = safety.slice(0, 3).map((r) => r.term.replace(' [EPC]', ''));

    return `
Risk Matrix - Current Analysis:
          HIGH SHORTAGE    MEDIUM SHORTAGE    LOW SHORTAGE
HIGH      🔴 ${topShortageAreas[0] || 'N/A'}    🟡 ${topShortageAreas[1] || 'N/A'}
SAFETY    🔴 ${topSafetyClasses[0] || 'N/A'}   🟡 ${topSafetyClasses[1] || 'N/A'}

MEDIUM    🟡 Mixed Risk     🟢 Moderate Risk   🟢 Lower Priority
SAFETY    🟡 Areas          🟢 Areas           🟢 Areas

LOW       🟢 Stable Areas   🟢 Minimal Risk    🟢 Baseline Risk
SAFETY    🟢 Low Priority   🟢 Monitoring      🟢 Routine Review

Legend: 🔴 Critical (Top 10%) | 🟡 High (Top 25%) | 🟢 Medium/Low Risk
    `;
  }

  private generateRiskMitigationMatrix(riskAssessment: { criticalAreas: string[] }, shortages: Assessment, future: CountBucket[]) {
    const topCriticalAreas = riskAssessment.criticalAreas.slice(0, 4);
    const matrix: Record<string, unknown> = {};

    topCriticalAreas.forEach((area: string, _index: number) => {
      const shortageCount = shortages.entries.find((r) => r.term === area)?.count || 0;
      const discontinuationCount = future.find((r) => r.term === area)?.count || 0;

      const riskLevel = shortages.level(shortageCount);
      const timeframe = riskLevel === 'CRITICAL' ? 'Immediate (0-30 days)' :
                       riskLevel === 'HIGH' ? 'Short-term (30-90 days)' :
                       'Medium-term (90-180 days)';

      const concerns = [];
      if (shortageCount > 0) concerns.push(`${shortageCount} active shortages`);
      if (discontinuationCount > 0) concerns.push(`${discontinuationCount} planned discontinuations`);
      if (concerns.length === 0) concerns.push('Emerging risk patterns identified');

      matrix[area.toLowerCase().replace(/[^a-z0-9]/g, '_')] = {
        therapeuticArea: area,
        currentRisk: riskLevel,
        primaryConcern: concerns.join(' + '),
        mitigationStrategy: this.getMitigationStrategy(riskLevel),
        timeframe: timeframe
      };
    });

    return matrix;
  }

  private getMitigationStrategy(riskLevel: string): string {
    switch (riskLevel) {
      case 'CRITICAL':
        return 'Emergency sourcing + supplier diversification + strategic reserves';
      case 'HIGH':
        return 'Enhanced monitoring + alternative sourcing + contingency planning';
      default:
        return 'Proactive monitoring + supplier assessment + risk mitigation planning';
    }
  }
}
