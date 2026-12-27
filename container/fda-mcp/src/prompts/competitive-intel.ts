/**
 * Enhanced Competitive Intelligence Prompt for FDA MCP Server
 * Implements AI Assistant Prompt Enhancement PRD specifications
 */

import { SchemaPrompt } from './enhanced-base.js';
import { PromptExecutionResult } from '../types/index.js';
import { CompetitiveIntelArgsSchema } from '../types/fda.js';

interface CompetitiveIntelArgs {
  company_name: string;
}

export class CompetitiveIntelPrompt extends SchemaPrompt<CompetitiveIntelArgs> {
  constructor() {
    super(
      'fda_company_portfolio_analysis',
      'Generate competitive intelligence reports analyzing company drug portfolios, market positions, and regulatory activities for pharmaceutical market analysis.',
      {
        company_name: CompetitiveIntelArgsSchema.shape.company_name.describe('Name of the pharmaceutical company to analyze')
      }
    );
  }

  protected async execute(
    params: CompetitiveIntelArgs,
    _requestId: string
  ): Promise<PromptExecutionResult> {
    const { company_name } = params;

    // Base prompt content with tested and optimized queries
    const basePrompt = `Analyze ${company_name} competitive position with these strategic queries:

1. Company's position among pharmaceutical competitors with active prescription products:
   - Tool: fda_info
   - EXECUTE EXACTLY:
   {
     "method": "lookup_drug",
     "search_term": "sponsor_name:${company_name} AND products.marketing_status:Prescription",
     "count": "application_number",
     "limit": 15
   }

2. Company's top active prescription brands and generic names:
   - Brand analysis - Tool: fda_info
   - EXECUTE EXACTLY:
   {
     "method": "lookup_drug",
     "search_term": "sponsor_name:${company_name} AND products.marketing_status:Prescription",
     "count": "openfda.brand_name.exact"
   }

   - Generic analysis - Tool: fda_info
   - EXECUTE EXACTLY:
   {
     "method": "lookup_drug",
     "search_term": "sponsor_name:${company_name} AND products.marketing_status:Prescription",
     "count": "openfda.generic_name.exact"
   }

3. Company's formulation specializations and delivery methods:
   - Route analysis - Tool: fda_info
   - EXECUTE EXACTLY:
   {
     "method": "lookup_drug",
     "search_term": "openfda.manufacturer_name:${company_name}",
     "count": "openfda.route.exact"
   }

   - Dosage form analysis - Tool: fda_info
   - EXECUTE EXACTLY:
   {
     "method": "lookup_drug",
     "search_term": "openfda.manufacturer_name:${company_name}",
     "count": "products.dosage_form.exact"
   }

4. Company's complete regulatory submissions:
   - Tool: fda_info
   - EXECUTE EXACTLY:
   {
     "method": "lookup_drug",
     "search_term": "sponsor_name:${company_name}",
     "count": "submissions.submission_status_date",
     "limit": 1
   }

notes:
- Portfolio strength: Active prescription drugs vs discontinued products
- Regulatory momentum: Recent approvals/submissions in past 2 years
- Competitive focus: Dosage form specialization and therapeutic class concentration

Output Format:
1. Market Position (1 paragraph): Company's position, relative size, competitive tier
2. Full Portfolio (table): All products with status and approval dates and all
3. Strategic Assessment (2 paragraphs): Regulatory activity, dosage focus, competitive advantages

Execute each query sequentially and provide comprehensive competitive intelligence covering market positioning, portfolio analysis, and strategic assessment for pharmaceutical competitive analysis.`;

    return this.withSchema(
      `Pharmaceutical Competitive Intelligence Report for ${company_name}`,
      basePrompt,
      '- fields_for_general accepts single field names for targeted searches'
    );
  }
}
