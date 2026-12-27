/**
 * Enhanced Generic Competition Assessment Prompt
 * Implements AI Assistant Prompt Enhancement PRD specifications
 * Comprehensive generic competition assessment for Orange Book FDA analysis
 */

import { SchemaPrompt } from './enhanced-base.js';
import { PromptExecutionResult } from '../types/index.js';
import { GenericCompetitionArgsSchema } from '../types/fda.js';

interface GenericCompetitionArgs {
  brand_drug?: string;
  generic_name?: string;
}

export class GenericCompetitionPrompt extends SchemaPrompt<GenericCompetitionArgs> {
  constructor() {
    super(
      'fda_generic_competition_landscape',
      'Comprehensive generic competition assessment for Orange Book FDA analysis. Evaluates market entry patterns, competitive landscape, reference vs generic drug distinction, and market maturity indicators.',
      {
        brand_drug: GenericCompetitionArgsSchema.innerType().shape.brand_drug.describe('Brand name of the drug to analyze for generic competition (provide either brand_drug or generic_name)'),
        generic_name: GenericCompetitionArgsSchema.innerType().shape.generic_name.describe('Generic name of the drug to analyze for generic competition (provide either brand_drug or generic_name)')
      }
    );
  }

  protected async execute(
    params: GenericCompetitionArgs,
    _requestId: string
  ): Promise<PromptExecutionResult> {
    const { brand_drug, generic_name } = params;

    // For the prompt, we need both brand drug and generic name placeholders
    const brandDrugName = brand_drug || '[BRAND_DRUG]';
    const genericDrugName = generic_name || '[GENERIC_NAME]';

    // Base prompt content with optimized 5-query framework from fda-guide.md
    const basePrompt = `Assess generic competition for ${brandDrugName} with these optimized queries:

1. Brand drug details and originator sponsor:
   - Tool: fda_info
   - EXECUTE EXACTLY:
   {
     "method": "lookup_drug",
     "search_term": "products.brand_name:${brandDrugName} OR openfda.generic_name:${genericDrugName}",
     "limit": 1,
     "fields_for_general": "openfda.brand_name"
   }

2. Total competitive landscape:
   - Tool: fda_info
   - EXECUTE EXACTLY:
   {
     "method": "lookup_drug",
     "search_term": "openfda.generic_name:${genericDrugName} AND products.marketing_status:Prescription",
     "count": "sponsor_name",
     "limit": 15
   }

3. Reference vs generic distinction:
   - Tool: fda_info
   - EXECUTE EXACTLY:
   {
     "method": "lookup_drug",
     "search_term": "openfda.generic_name:${genericDrugName} AND products.marketing_status:Prescription",
     "count": "products.reference_drug",
     "limit": 15
   }

4. Latest generic entries:
   - Tool: fda_info
   - EXECUTE EXACTLY:
   {
     "method": "lookup_drug",
     "search_term": "openfda.generic_name:${genericDrugName} AND products.reference_drug:No",
     "count": "sponsor_name",
     "limit": 15
   }

5. Market timeline efficiency:
   - Tool: fda_info
   - EXECUTE EXACTLY:
   {
     "method": "lookup_drug",
     "search_term": "openfda.generic_name:${genericDrugName} AND products.marketing_status:Prescription",
     "count": "submissions.submission_status_date",
     "limit": 15
   }

notes:
- Focus on statistical patterns for competitive positioning analysis

**Output Format:**
1. **Competition Status** (1 short paragraph): Total manufacturers, originator vs generics, market maturity + Full list of manufacturers (table): just the name of each manufacturer indicating the originator
2. **Competitive Timeline** (table): Shows Market entry progression over time
3. **Market Assessment** (2 paragraphs): Competition intensity, recent entries, strategic implications

Execute each query sequentially and provide comprehensive Orange Book FDA analysis covering market entry patterns, competitive landscape, and market maturity indicators.`;

    return this.withSchema(
      `Orange Book FDA Generic Competition Assessment for ${brandDrugName}`,
      basePrompt,
      '- fields_for_general accepts single field names for targeted searches'
    );
  }
}
