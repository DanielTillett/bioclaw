import type { FdaSubmission } from '../types/fda.js';
import { z } from 'zod';
import { CancellationToken } from './base.js';
import { ApiTool, formatDate, escapePhrase } from './api-tool.js';
import { FdaApiClient } from '../api/client.js';

export const GetApprovalHistoryParamsSchema = z.object({
  drug_name: z
    .string()
    .trim()
    .min(1)
    .max(200)
    .optional()
    .describe('Brand name, generic name, or active ingredient (provide drug_name or application_number)'),
  application_number: z
    .string()
    .trim()
    .min(1)
    .max(30)
    .optional()
    .describe('FDA NDA, ANDA, or BLA application number (e.g. "NDA205552", "205552", "BLA125514")'),
  include_supplements: z
    .boolean()
    .optional()
    .default(true)
    .describe('Include supplement submissions and supplement documents in addition to original submissions (default true)'),
  limit: z
    .number()
    .int()
    .min(1)
    .max(10)
    .optional()
    .default(5)
    .describe('Maximum number of FDA applications to return (1-10, default 5)')
}).superRefine((data, ctx) => {
  if (!data.drug_name && !data.application_number) {
    ctx.addIssue({
      code: z.ZodIssueCode.custom,
      path: ['drug_name'],
      message: 'Either drug_name or application_number is required'
    });
  }
});

export type GetApprovalHistoryParams = z.infer<typeof GetApprovalHistoryParamsSchema>;

function normalizeAppQuery(raw: string): string {
  const upper = raw.trim().toUpperCase().replace(/\s+/g, '');
  if (/^(NDA|ANDA|BLA)\d+$/.test(upper)) {
    const prefix = upper.match(/^(NDA|ANDA|BLA)/)![1];
    const digits = upper.slice(prefix.length).padStart(6, '0');
    return `application_number:"${prefix}${digits}"`;
  }
  if (/^\d+$/.test(upper)) {
    const padded = upper.padStart(6, '0');
    return `(application_number:"NDA${padded}" OR application_number:"BLA${padded}" OR application_number:"ANDA${padded}")`;
  }
  return `application_number:"${escapePhrase(upper)}"`;
}

function classifyDocumentFormat(url?: string): 'pdf' | 'webpage' {
  if (!url) return 'webpage';
  return url.toLowerCase().split('?')[0].endsWith('.pdf') ? 'pdf' : 'webpage';
}

export class GetApprovalHistoryTool extends ApiTool<GetApprovalHistoryParams> {

  constructor(apiClient?: FdaApiClient) {
    super(
      'get_approval_history',
      'Retrieve Drugs@FDA approval history, final original approvals (AP) vs tentative approvals (TA), review priority, supplement timeline, and FDA review document links (distinguishing direct PDFs from review index pages).',
      GetApprovalHistoryParamsSchema, apiClient
    );
  }

  protected async query(params: GetApprovalHistoryParams, requestId: string, cancellationToken?: CancellationToken) {

    const searchExpr = params.application_number
      ? normalizeAppQuery(params.application_number)
      : `(openfda.brand_name:"${escapePhrase(params.drug_name!)}" OR openfda.generic_name:"${escapePhrase(params.drug_name!)}" OR products.brand_name:"${escapePhrase(params.drug_name!)}" OR products.active_ingredients.name:"${escapePhrase(params.drug_name!)}")`;

    const response = await this.apiClient.search(
      {
        method: 'lookup_drug',
        search_type: 'general',
        search_term: searchExpr,
        limit: params.limit
      },
      requestId,
      { signal: cancellationToken?.signal }
    );

    const includeSupplements = params.include_supplements ?? true;

    const applications = response.results.map((rec) => {
      const rawSubmissions: FdaSubmission[] = Array.isArray(rec.submissions) ? rec.submissions : [];
      const sortedSubs = [...rawSubmissions].sort((a, b) =>
        String(b.submission_status_date || '').localeCompare(String(a.submission_status_date || ''))
      );

      const formatSub = (s: FdaSubmission) => ({
        submission_type: s.submission_type ?? null,
        submission_number: s.submission_number ?? null,
        status: s.submission_status ?? null,
        status_date: formatDate(s.submission_status_date),
        review_priority: s.review_priority ?? null,
        submission_class: s.submission_class_code_description ?? s.submission_class_code ?? null,
        notes: s.submission_public_notes ?? null,
        documents: Array.isArray(s.application_docs)
          ? s.application_docs.map((d) => ({
              id: d.id ?? null,
              type: d.type ?? null,
              date: formatDate(d.date),
              url: d.url ?? null,
              format: classifyDocumentFormat(d.url)
            }))
          : []
      });

      const origSubs = sortedSubs.filter((s) => s.submission_type === 'ORIG');
      // Only final approvals (status === 'AP') belong in original_approvals; TA/other statuses are separated
      const originalApprovals = origSubs
        .filter((s) => s.submission_status === 'AP')
        .map(formatSub);
      const otherOriginalSubmissions = origSubs
        .filter((s) => s.submission_status !== 'AP')
        .map(formatSub);

      const supplSubs = sortedSubs.filter((s) => s.submission_type !== 'ORIG');
      const supplements = includeSupplements
        ? supplSubs.slice(0, 20).map(formatSub)
        : [];

      // Prioritize original-submission review documents first so high-volume supplements never crowd them out,
      // and honor include_supplements strictly.
      const extractDocs = (subs: FdaSubmission[]) =>
        subs
          .flatMap((s) =>
            (Array.isArray(s.application_docs) ? s.application_docs : []).map((d) => ({
              submission: `${s.submission_type || ''}-${s.submission_number || ''}`,
              submission_status: s.submission_status ?? null,
              type: d.type ?? null,
              date: formatDate(d.date),
              url: d.url ?? null,
              format: classifyDocumentFormat(d.url)
            }))
          )
          .filter((d) => Boolean(d.url));

      const origDocs = extractDocs(origSubs);
      const supplDocs = includeSupplements ? extractDocs(supplSubs) : [];
      const reviewDocuments = [...origDocs, ...supplDocs].slice(0, 30);

      const products = (Array.isArray(rec.products) ? rec.products : []).map((p) => ({
        product_number: p.product_number ?? null,
        brand_name: p.brand_name ?? null,
        active_ingredients: p.active_ingredients ?? [],
        dosage_form: p.dosage_form ?? null,
        route: p.route ?? null,
        marketing_status: p.marketing_status ?? null,
        te_code: p.te_code ?? null
      }));

      return {
        application_number: rec.application_number ?? null,
        sponsor_name: rec.sponsor_name ?? null,
        brand_names: rec.openfda?.brand_name ?? Array.from(new Set(products.map((p) => p.brand_name).filter(Boolean))),
        generic_names: rec.openfda?.generic_name ?? [],
        original_approvals: originalApprovals,
        ...(otherOriginalSubmissions.length > 0 ? { other_original_submissions: otherOriginalSubmissions } : {}),
        total_submissions: rawSubmissions.length,
        ...(includeSupplements ? { recent_supplements: supplements } : {}),
        review_documents: reviewDocuments,
        products: products.slice(0, 20)
      };
    });

    return { data: {
        query: params.application_number || params.drug_name,
        total_matching_applications: response.total_results,
        returned_applications: applications.length,
        applications,
        provenance: {
          endpoint: '/drug/drugsfda.json',
          effective_query: response.effective_query,
          retrieved_at: new Date().toISOString()
        }
      } };
  }
}
