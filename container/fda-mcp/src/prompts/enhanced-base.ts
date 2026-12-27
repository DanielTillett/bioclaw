import { BasePrompt } from './base.js';
import { fieldValidator } from '../api/field-definitions.js';
import { FdaSearchType } from '../types/fda.js';

/**
 * Working example structure for AI assistant guidance
 */
export interface WorkingExample {
  name: string;
  description: string;
  query: {
    method: string;
    search_term: string;
    search_type: string;
    [key: string]: unknown;
  };
  expectedFields: string[];
  notes: string;
}

const schemaHeader = (icons: boolean) => `${icons ? '🚨 ' : ''}EXECUTE EXACTLY: Use the fda_info tool with the provided JSON parameters below.

${icons ? '📋 ' : ''}SCHEMA REFERENCE:
- Use the fda_info tool schema parameters: method, search_term, search_type, count, limit
- For field validation, check the tool's built-in schema validation
- Available search_type options: "general", "label", "adverse_events", "recalls", "shortages"
- count parameter accepts field names from the FDA database
`;

const INSTRUCTIONS = `
🚨 IMPORTANT: Execute these queries EXACTLY as specified. Do not modify parameter names, field names, or syntax.

CRITICAL REQUIREMENTS:
- Copy-paste JSON examples without changes
- Validate all fields against FDA definitions before execution
- Test with limit=1 before running full queries
- Follow exact search term escaping rules
- Use only ONE field in fields_for_general parameter
`;

const PITFALLS = `
COMMON MISTAKES TO AVOID:
❌ DON'T: "count": "sponsor_name.exact"
✅ DO: "count": "sponsor_name"

❌ DON'T: "fields_for_general": "sponsor_name,openfda.brand_name"
✅ DO: "fields_for_general": "sponsor_name"

❌ DON'T: "search_term": "sponsor_name:Lilly"
✅ DO: "search_term": "sponsor_name:\\"Lilly\\""

❌ DON'T: "search_term": "products.marketing_status:Prescription"
✅ DO: "search_term": "products.marketing_status:Prescription" (this one is correct)

❌ DON'T: Skip field validation
✅ DO: Check field exists in field-definitions.ts

❌ DON'T: Use .exact suffix in count parameters
✅ DO: Use base field names only
`;

const PROTOCOL = `
EXECUTION PROTOCOL:
1. VALIDATE each query against FDA field definitions first
2. TEST with limit=1 if unsure about syntax
3. EXECUTE the full query only after validation passes
4. If any query fails, STOP and review field definitions
5. Reference src/api/field-definitions.ts for valid fields
6. Use exact JSON format from working examples

VALIDATION CHECKLIST:
□ Field name exists in getValidFields() for search type
□ Count parameter uses base field name (no .exact)
□ Search terms with company names are properly quoted
□ Only one field specified in fields_for_general
□ Boolean operators have proper spacing
□ Limit parameter is reasonable (1-50)
`;

const DEBUGGING = `
DEBUGGING STEPS FOR FAILURES:
1. "Invalid field" error → Check field exists in getDrugsFDAFields() array
2. "404 Not Found" error → Verify count parameter uses base field name
3. Syntax error → Check search term escaping and boolean operators
4. Empty results → Simplify search term, test with basic drug name
5. Validation error → Reference field-definitions.ts lines 59-112

TESTING APPROACH:
- Start with simple search: "search_term": "aspirin"
- Add complexity incrementally
- Validate each parameter before execution
- Use working examples as templates

ERROR RESOLUTION:
- Invalid field → Use exact field name from validation list
- 404 with count → Remove .exact suffix, use base name
- Syntax error → Check quotes around company names
- Empty results → Try broader search terms
- API timeout → Reduce limit parameter
`;

export abstract class SchemaPrompt<T> extends BasePrompt<T> {
  protected withSchema(title: string, prompt: string, fields: string, icons = false) {
    return this.createPromptResult(title, schemaHeader(icons) + fields + '\n\n' + prompt);
  }
}

function formatExample(example: WorkingExample, index: number) {
  return `
${index + 1}. ${example.name} - ${example.description}
   COPY THIS JSON:
   ${JSON.stringify(example.query, null, 2)}

   Expected fields: ${example.expectedFields.join(', ')}
   Notes: ${example.notes}
`;
}

export abstract class EnhancedPrompt<TParams = Record<string, unknown>> extends BasePrompt<TParams> {
  protected abstract getPromptSpecificExamples(): WorkingExample[];
  protected abstract getPrimarySearchType(): FdaSearchType;

  protected withExamples(title: string, prompt: string) {
    const searchType = this.getPrimarySearchType();
    const validFields = fieldValidator.getValidFields(searchType);
    const validCountFields = this.getValidCountFields(searchType);
    const firstTenFields = validFields.slice(0, 10);
    const rules = `
FIELD VALIDATION RULES FOR ${searchType.toUpperCase()}:
- fields_for_general accepts ONE field only (not comma-separated)
- count parameter must use exact field names from validation list
- All search terms with spaces must be quoted: "sponsor_name:\\"Company\\""
- Boolean operators require proper spacing: " AND ", " OR "

VALID COUNT FIELDS: ${validCountFields.join(', ')}
VALID ${searchType.toUpperCase()} FIELDS (first 10): ${firstTenFields.join(', ')}...
TOTAL VALID FIELDS: ${validFields.length} available
`;
    const reference = `
FIELD REFERENCE FOR ${searchType.toUpperCase()} SEARCHES:

VALID COUNT FIELDS (use these exact names):
${validCountFields.map(field => `- ${field}`).join('\n')}

VALID fields_for_general OPTIONS (first 15):
${validFields.slice(0, 15).map(field => `- ${field}`).join('\n')}
... and ${Math.max(0, validFields.length - 15)} more

FIELD VALIDATION SOURCE:
- File: src/api/field-definitions.ts
- Method: getValidFields('${searchType}')
- Count fields: Base field names only, no .exact suffix
`;
    const examples = '\nWORKING EXAMPLES (copy exactly):\n' +
      this.getPromptSpecificExamples().map(formatExample).join('');
    const sections = [INSTRUCTIONS, rules, PITFALLS, examples, PROTOCOL, reference, DEBUGGING, prompt];
    return this.createPromptResult(title, '\n' + sections.join('\n\n') + '\n');
  }

  protected getValidCountFields(searchType: FdaSearchType = 'general'): string[] {
    switch (searchType) {
      case 'general':
        return [
          'sponsor_name',
          'application_number',
          'openfda.brand_name',
          'openfda.generic_name',
          'openfda.manufacturer_name',
          'products.dosage_form',
          'products.marketing_status',
          'products.route'
        ];
      case 'adverse_events':
        return [
          'patient.drug.medicinalproduct',
          'patient.reaction.reactionmeddrapt',
          'patient.drug.drugcharacterization',
          'receivedate',
          'serious'
        ];
      case 'recalls':
        return [
          'classification',
          'status',
          'recalling_firm',
          'product_type'
        ];
      case 'shortages':
        return [
          'status',
          'therapeutic_category',
          'company_name'
        ];
      default:
        return ['sponsor_name', 'application_number'];
    }
  }
}
