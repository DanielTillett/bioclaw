/**
 * Enhanced Drug Safety Intelligence Prompt for FDA MCP Server
 * Implements AI Assistant Prompt Enhancement PRD specifications
 */

import { SchemaPrompt } from './enhanced-base.js';
import { PromptExecutionResult } from '../types/index.js';
import { DrugSafetyArgsSchema } from '../types/fda.js';

interface DrugSafetyArgs {
  drug_name: string;
}

export class DrugSafetyPrompt extends SchemaPrompt<DrugSafetyArgs> {
  constructor() {
    super(
      'fda_drug_safety_profile',
      'Comprehensive drug safety analysis using FDA adverse events data (FAERS database). Analyzes safety profile with total reports, top reactions, serious events by demographics, and age patterns for deaths.',
      {
        drug_name: DrugSafetyArgsSchema.shape.drug_name.describe('Name of the drug to analyze (generic or brand name)')
      }
    );
  }

  protected async execute(
    params: DrugSafetyArgs,
    _requestId: string
  ): Promise<PromptExecutionResult> {
    const { drug_name } = params;

    // Base prompt content for drug safety analysis
    const basePrompt = `Analyze ${drug_name} safety profile with these strategic queries:

1. Total reports breakdown for ${drug_name}:
   - Tool: fda_info
   - EXECUTE EXACTLY:
   {
     "method": "lookup_drug",
     "search_term": "patient.drug.medicinalproduct:${drug_name}",
     "search_type": "adverse_events",
     "count": "serious",
     "limit": 2
   }

2. Top adverse reactions reported for ${drug_name}:
   - Tool: fda_info
   - EXECUTE EXACTLY:
   {
     "method": "lookup_drug",
     "search_term": "patient.drug.medicinalproduct:${drug_name}",
     "search_type": "adverse_events",
     "count": "patient.reaction.reactionmeddrapt.exact",
     "limit": 10
   }

3. Serious events by gender for ${drug_name}:
   - Tool: fda_info
   - EXECUTE EXACTLY:
   {
     "method": "lookup_drug",
     "search_term": "patient.drug.medicinalproduct:${drug_name} AND serious:1",
     "search_type": "adverse_events",
     "count": "patient.patientsex",
     "limit": 3
   }

4. Death age patterns for ${drug_name}:
   - Tool: fda_info
   - EXECUTE EXACTLY:
   {
     "method": "lookup_drug",
     "search_term": "patient.drug.medicinalproduct:${drug_name} AND seriousnessdeath:1",
     "search_type": "adverse_events",
     "count": "patient.patientonsetage",
     "limit": 5
   }

notes:
- Sex codes (1=male, 2=female, 0=unknown)
- Focus on count statistics, not individual cases
- Optimized limits for 90% token reduction while maintaining comprehensive safety intelligence

**Output Format:**
1. **Safety Overview** (1 paragraph + 2 bullets): Overall safety assessment with key statistics
2. **Top Reactions Table** (10 most frequent): Adverse reactions with frequency counts
3. **Demographics Summary + Risk Assessment** (2 concise paragraphs): Gender patterns and age-related mortality risks

Execute each query sequentially and provide comprehensive drug safety intelligence covering statistical analysis, reaction profiles, and demographic risk assessment for pharmaceutical safety analysis.`;

    return this.withSchema(
      `Drug Safety Intelligence Report for ${drug_name}`,
      basePrompt,
      '- fields_for_adverse_events accepts single field names for targeted searches'
    );
  }
}
