import { errorHandler } from '../errors/index.js';
import { FdaErrorType } from '../types/index.js';
import type { FdaRequestParams, FdaSearchType } from '../types/fda.js';
import { fieldValidator } from './field-definitions.js';

const filters = {
  receivedate: ['receivedate', 'literal'],
  transmissiondate: ['transmissiondate', 'literal'],
  receiptdate: ['receiptdate', 'literal'],
  patient_sex: ['patient.patientsex', 'literal'],
  patient_age_group: ['patient.patientagegroup', 'literal'],
  patient_onset_age: ['patient.patientonsetage', 'number'],
  patient_weight: ['patient.patientweight', 'number'],
  serious: ['serious', 'literal'],
  seriousness_death: ['seriousnessdeath', 'literal'],
  seriousness_hospitalization: ['seriousnesshospitalization', 'literal'],
  seriousness_life_threatening: ['seriousnesslifethreatening', 'literal'],
  seriousness_disabling: ['seriousnessdisabling', 'literal'],
  seriousness_congenital_anomali: ['seriousnesscongenitalanomali', 'literal'],
  seriousness_other: ['seriousnessother', 'literal'],
  drug_medicinal_product: ['patient.drug.medicinalproduct', 'text'],
  drug_characterization: ['patient.drug.drugcharacterization', 'literal'],
  drug_indication: ['patient.drug.drugindication', 'text'],
  drug_administration_route: ['patient.drug.drugadministrationroute', 'text'],
  drug_start_date: ['patient.drug.drugstartdate', 'literal'],
  drug_end_date: ['patient.drug.drugenddate', 'literal'],
  openfda_brand_name: ['patient.drug.openfda.brand_name', 'text'],
  openfda_generic_name: ['patient.drug.openfda.generic_name', 'text'],
  openfda_manufacturer_name: ['patient.drug.openfda.manufacturer_name', 'text'],
  openfda_pharm_class_epc: ['patient.drug.openfda.pharm_class_epc', 'text'],
  openfda_pharm_class_moa: ['patient.drug.openfda.pharm_class_moa', 'text'],
  openfda_pharm_class_pe: ['patient.drug.openfda.pharm_class_pe', 'text'],
  openfda_pharm_class_cs: ['patient.drug.openfda.pharm_class_cs', 'text'],
  reaction_meddra_pt: ['patient.reaction.reactionmeddrapt', 'text'],
  reaction_outcome: ['patient.reaction.reactionoutcome', 'literal'],
  occur_country: ['occurcountry', 'text'],
  primary_source_country: ['primarysourcecountry', 'text'],
  safety_report_id: ['safetyreportid', 'text'],
  report_type: ['reporttype', 'literal'],
  company_numb: ['companynumb', 'text'],
  fulfill_expedite_criteria: ['fulfillexpeditecriteria', 'literal'],
} as const satisfies Partial<Record<keyof FdaRequestParams, readonly [string, 'literal' | 'text' | 'number']>>;

export const FAERS_FILTER_KEYS = Object.keys(filters) as (keyof typeof filters)[];

export function getProvidedFaersFilters(params: FdaRequestParams) {
  return FAERS_FILTER_KEYS.filter(key => typeof params[key] === 'string' && params[key]?.trim());
}

const defaults = {
  general: fieldValidator.getValidFields('general').filter(name => !name.startsWith('submissions.')),
  label: ['openfda.brand_name', 'openfda.generic_name', 'openfda.substance_name'],
  adverse_events: ['patient.drug.medicinalproduct', 'patient.drug.openfda.brand_name', 'patient.drug.openfda.generic_name'],
  shortages: ['openfda.generic_name', 'openfda.brand_name', 'proprietary_name', 'generic_name'],
  substance: ['names.name', 'codes.code', 'approvalID'],
  device_registration: ['registration.name', 'products.openfda.device_name', 'proprietary_name'],
  device_pma: ['trade_name', 'generic_name', 'applicant'],
  device_510k: ['device_name', 'applicant', 'openfda.device_name'],
  device_udi: ['brand_name', 'device_description', 'company_name'],
  device_recalls: ['product_description', 'recalling_firm', 'openfda.device_name'],
  device_adverse_events: ['device.brand_name', 'device.generic_name', 'device.manufacturer_d_name'],
  device_classification: ['device_name', 'medical_specialty_description', 'product_code'],
};

function quoted(value: string) {
  return `"${value.replace(/["\\]/g, '\\$&')}"`;
}

function pattern(value: string) {
  return /[*?]/.test(value) ? value : quoted(value);
}

export function searchType(params: FdaRequestParams): FdaSearchType {
  return params.search_type ?? (params.method === 'lookup_device' ? 'device_registration' : 'general');
}

function termClause(params: FdaRequestParams, type: FdaSearchType) {
  const term = params.search_term?.trim() ?? '';
  if (!term || /[:[(]|\+(AND|OR)\+/.test(term)) return term;

  const field = params[`fields_for_${type}` as const];
  if (field) {
    if (!fieldValidator.validateField(field, type)) {
      throw errorHandler.createError(FdaErrorType.VALIDATION_ERROR,
        `Invalid field: ${field}. Please use one of the valid FDA ${type} fields.`, 'FDA_INVALID_FIELD',
        { invalidField: field, searchType: type, validFields: fieldValidator.getValidFields(type).slice(0, 10) });
    }
    return `${field}:${pattern(term)}`;
  }
  if (type === 'recalls') {
    const key = /^Class\s+(I{1,3}|[123])$/i.test(term) ? 'classification' : 'product_description';
    return `${key}:${quoted(term)}`;
  }
  const target = type === 'general' && params.method !== 'lookup_drug' ? 'device_registration' : type;
  const value = target === 'general' ? pattern(term) : quoted(term);
  return `(${defaults[target].map(name => `${name}:${value}`).join(' OR ')})`;
}

export function queryParams(params: FdaRequestParams) {
  const type = searchType(params);
  const clauses: string[] = [];
  const term = termClause(params, type);
  if (term) clauses.push(term);
  if (params.pharm_class && params.method === 'lookup_drug') {
    const prefix = type === 'adverse_events' ? 'patient.drug.' : '';
    clauses.push(`${prefix}openfda.pharm_class_epc:${quoted(params.pharm_class)}`);
  }
  if (params.field_exists) clauses.push(`_exists_:${params.field_exists}`);

  const provided = getProvidedFaersFilters(params);
  if (provided.length && type !== 'adverse_events') {
    throw errorHandler.createError(FdaErrorType.VALIDATION_ERROR,
      `Adverse event filter(s) [${provided.join(', ')}] are only supported when search_type is "adverse_events" (got "${type}").`,
      'FDA_UNSUPPORTED_FILTER', { unsupportedFilters: provided, searchType: type });
  }
  for (const key of provided) {
    const [field, mode] = filters[key];
    const value = params[key]!.trim();
    const literal = mode === 'literal' || (mode === 'number' && /^\[|^\d+(\.\d+)?$/.test(value));
    const formatted = literal ? value : mode === 'text' ? pattern(value) : quoted(value);
    clauses.push(`${field}:${formatted}`);
  }

  const query = new URLSearchParams();
  if (clauses.length) {
    const grouped = clauses.map(clause =>
      clauses.length > 1 && /\s+OR\s+/i.test(clause) ? `(${clause})` : clause);
    query.set('search', grouped.join(' AND '));
  }
  if (params.limit) query.set('limit', String(params.limit));
  if (params.skip && params.skip > 0) query.set('skip', String(params.skip));
  if (params.count) query.set('count', params.count);
  return query;
}
