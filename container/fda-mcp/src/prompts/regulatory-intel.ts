/**
 * Enhanced FDA Regulatory Intelligence Prompt
 * Implements AI Assistant Prompt Enhancement PRD specifications
 * Comprehensive FDA regulatory intelligence analysis combining approval timeline,
 * safety surveillance, recent regulatory activity, and supply chain status
 */

import { SchemaPrompt } from './enhanced-base.js';
import { PromptExecutionResult } from '../types/index.js';
import { RegulatoryIntelArgsSchema } from '../types/fda.js';

interface RegulatoryIntelArgs {
  drug_name?: string;
  company_name?: string;
}

export class RegulatoryIntelPrompt extends SchemaPrompt<RegulatoryIntelArgs> {
  constructor() {
    super(
      'fda_regulatory_due_diligence',
      'Comprehensive regulatory intelligence analysis using FDA databases by brand name or company name. Analyzes originator identification, safety surveillance, demographic risks, regulatory timeline, and supply chain assessment for pharmaceutical regulatory analysis.',
      {
        drug_name: RegulatoryIntelArgsSchema.innerType().shape.drug_name.describe('Name of the drug to analyze (Brand name)'),
        company_name: RegulatoryIntelArgsSchema.innerType().shape.company_name.describe('Name of the company to analyze')
      }
    );
  }

  protected async execute(
    params: RegulatoryIntelArgs,
    _requestId: string
  ): Promise<PromptExecutionResult> {
    const { drug_name, company_name } = params;

    // Use placeholders if not provided
    const brandName = drug_name || '[BRAND_NAME]';
    const genericName = drug_name || '[GENERIC_NAME]';
    const applicationNumber = '[APPLICATION_NUMBER]';

    // Base prompt content with optimized 5-query framework from fda-guide.md
    const basePrompt = `Analyze regulatory intelligence for ${drug_name || company_name} with these optimized queries:

1. Originator identification and brand positioning:
   - Tool: fda_info
   - EXECUTE EXACTLY:
   {
     "method": "lookup_drug",
     "search_term": "products.brand_name:${brandName}",
     "search_type": "general",
     "count": "sponsor_name",
     "limit": 1
   }

2. Safety surveillance profile from adverse events:
   - Tool: fda_info
   - EXECUTE EXACTLY:
   {
     "method": "lookup_drug",
     "search_term": "patient.drug.medicinalproduct:${genericName}",
     "search_type": "adverse_events",
     "count": "patient.reaction.reactionmeddrapt.exact",
     "limit": 15
   }

3. Serious adverse events by demographics:
   - Tool: fda_info
   - EXECUTE EXACTLY:
   {
     "method": "lookup_drug",
     "search_term": "patient.drug.medicinalproduct:${genericName} AND serious:1",
     "search_type": "adverse_events",
     "count": "patient.patientsex",
     "limit": 15
   }

4. Complete regulatory timeline and activity patterns:
   - Tool: fda_info
   - EXECUTE EXACTLY:
   {
     "method": "lookup_drug",
     "search_term": "application_number:${applicationNumber}",
     "search_type": "general",
     "count": "submissions.submission_status_date",
     "limit": 15
   }

5. Supply chain risk assessment:
   - Tool: fda_info
   - EXECUTE EXACTLY:
   {
     "method": "lookup_drug",
     "search_term": "generic_name:${genericName}",
     "search_type": "shortages",
     "count": "status",
     "limit": 15
   }

**Token-Optimized Analysis Framework:**
- **Safety surveillance**: Top adverse events, serious event patterns, demographic risks
- **Regulatory momentum**: Complete chronological timeline
- **Supply security**: Immediate shortage status assessment

**Output Format:**
1. **Current Regulatory Status** (1 paragraph + 3 bullets): Overall regulatory standing and originator information
2. **Regulatory Timeline** (table): Key approval milestones and submission history
3. **Safety Profile** (3 bullets): Top adverse events, serious event rates, risk demographics

Execute each query sequentially and provide comprehensive regulatory intelligence covering originator identification, safety surveillance, regulatory timeline, and supply chain assessment for pharmaceutical regulatory analysis.`;

    return this.withSchema(
      `Regulatory Intelligence Analysis for ${drug_name || company_name}`,
      basePrompt,
      `- fields_for_general accepts comma-separated field names for targeted searches
- fields_for_adverse_events accepts single field names for targeted searches
- fields_for_shortages accepts comma-separated field names for targeted shortage searches`
    );
  }
}
