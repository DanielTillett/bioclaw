// Each case supplies its own arguments and a required response field.
// A trailing [] also requires a non-empty list.
function drugIds(...expected) {
  return (r) =>
    r.results
      .map((row) => row.drugbank_id)
      .sort()
      .join(',') === expected.join(',');
}

function uspto(endpoint, verb = 'GET') {
  return (r, args) =>
    r.fixturePath === '/api/v1/' + endpoint &&
    r.fixtureVerb === verb &&
    (!args.q || r.fixtureQuery === args.q) &&
    (!args.limit || Number(r.fixtureLimit) === args.limit);
}

export const methods = {
  bindingdb: {
    get_ligands_by_target: [{ uniprot_id: 'P00176' }, 'affinities[]'],
    get_ki_by_target: [{ uniprot_id: 'P00176' }, 'affinities[]'],
    search_by_smiles: [
      { smiles: 'CCO', limit: 1 },
      (r) => r.total === 0 && r.affinities.length === 0 && !r.truncated,
    ],
  },
  biorxiv: {
    search_preprints: [
      {
        query: 'human',
        date_from: '2025-03-21',
        date_to: '2025-03-28',
        limit: 1,
      },
      'preprints[]',
    ],
    get_preprint_details: [{ doi: '10.1101/2020.01.24.919183' }, 'versions[]'],
    get_categories: [{}, 'biorxiv'],
    search_published_preprints: [
      { date_from: '2025-04-10', date_to: '2025-04-30', limit: 1 },
      'publications[]',
    ],
    search_by_funder: [
      {
        funder_ror_id: '01cwqze88',
        date_from: '2025-04-10',
        date_to: '2025-04-30',
        limit: 1,
      },
      'preprints[]',
    ],
    get_content_statistics: [{ interval: 'm' }, 'statistics[]'],
    get_usage_statistics: [{ interval: 'm' }, 'statistics[]'],
  },
  cbioportal: {
    list_studies: [{ pageSize: 2 }, 'studies[]'],
    get_study: [{ studyId: 'brca_tcga' }, 'cancerType'],
    get_molecular_profiles: [{ studyId: 'brca_tcga' }, '[]'],
    get_gene: [{ gene: 'TP53' }, 'entrezGeneId'],
    get_mutations: [{ studyId: 'brca_tcga', genes: ['TP53'] }, 'mutations[]'],
    get_copy_number: [
      { studyId: 'brca_tcga', genes: ['TP53'], cnaType: 'AMP' },
      'copyNumberAlterations[]',
    ],
    get_clinical_attributes: [{ studyId: 'brca_tcga' }, '[]'],
    get_sample_lists: [{ studyId: 'brca_tcga' }, '[]'],
    get_mutation_frequency: [
      { studyId: 'brca_tcga', genes: ['TP53'] },
      'frequencies[]',
    ],
    search_studies: [{ query: 'brca_tcga_pan_can_atlas_2018' }, 'studies[]'],
  },
  cdc: {
    get_places_data: [{ limit: 1 }, 'data[]'],
    get_brfss_data: [
      { dataset_type: 'obesity_state', state: 'TX', limit: 1 },
      'data[]',
    ],
    search_dataset: [
      { dataset_name: 'places_county_2025', limit: 1 },
      'data[]',
    ],
    get_available_measures: [
      { dataset_name: 'places_county_2025' },
      'measures[]',
    ],
    list_datasets: [{}, 'available_datasets[]'],
    get_yrbss_data: [{ limit: 1 }, 'data[]'],
    get_respiratory_surveillance: [{ state: 'CA', limit: 1 }, 'data[]'],
    get_vaccination_coverage: [
      { age_group: 'teen', state: 'NY', limit: 1 },
      'data[]',
    ],
    get_birth_statistics: [{ indicator: 'preterm', limit: 1 }, 'data[]'],
    get_environmental_health: [{ limit: 1 }, 'data[]'],
    get_tobacco_impact: [{ limit: 1 }, 'data[]'],
    get_oral_vision_health: [{ health_domain: 'oral', limit: 1 }, 'data[]'],
    get_injury_surveillance: [{ limit: 1 }, 'data[]'],
    get_tobacco_policy: [{ policy_type: 'smokefree_air', limit: 1 }, 'data[]'],
    get_infectious_disease: [{ disease: 'pneumococcal', limit: 1 }, 'data[]'],
    get_nndss_surveillance: [
      { nndss_disease: 'hepatitis', state: 'PA', limit: 1 },
      'data[]',
    ],
    get_covid_vaccination: [
      { vax_geography: 'county', state: 'CA', limit: 1 },
      'data[]',
    ],
    get_overdose_surveillance: [
      { drug_type: 'fentanyl', overdose_geography: 'national', limit: 1 },
      'data[]',
    ],
  },
  chembl: {
    compound_search: [{ query: 'aspirin', limit: 1 }, 'molecules[]'],
    target_search: [{ query: 'hemoglobin', limit: 1 }, 'targets[]'],
    get_bioactivity: [{ chembl_id: 'CHEMBL25', limit: 1 }, 'activities[]'],
    get_mechanism: [{ chembl_id: 'CHEMBL25' }, 'mechanisms[]'],
    drug_search: [
      { query: 'aspirin', search_type: 'molecule_name', limit: 1 },
      'results[]',
    ],
    get_admet: [{ chembl_id: 'CHEMBL25' }, 'properties'],
  },
  clinpgx: {
    get_gene: [{ gene: 'CYP2D6' }, 'results[]'],
    search_genes: [{ gene: 'CYP2D6', limit: 1 }, 'results[]'],
    get_chemical: [{ drug: 'codeine' }, 'results[]'],
    get_gene_drug_pairs: [{ drug: 'codeine', gene: 'CYP2D6' }, 'results[]'],
    get_guidelines: [{ gene: 'CYP2D6', source: 'CPIC' }, 'results[]'],
    get_alleles: [{ gene: 'CYP2D6', limit: 1 }, 'alleles[]'],
    get_clinical_annotations: [{ rsid: 'rs4244285', limit: 1 }, 'results[]'],
    get_drug_labels: [{ drug: 'codeine', gene: 'CYP2D6' }, 'results[]'],
    search_variants: [{ rsid: 'rs4244285' }, 'results[]'],
  },
  clinvar: {
    search_variants: [{ query: 'HBB', retmax: 1 }, 'ids[]'],
    get_variant_summary: [{ id: '5036826' }, 'variants[]'],
    search_by_gene: [{ gene: 'HBB', retmax: 1 }, 'ids[]'],
    search_by_condition: [{ condition: 'hemochromatosis', retmax: 1 }, 'ids[]'],
    search_by_significance: [
      { significance: 'pathogenic', retmax: 1 },
      'ids[]',
    ],
    get_variant_details: [{ id: '5036826' }, 'gene_symbols[]'],
    combined_search: [
      { gene: 'HBB', significance: 'pathogenic', retmax: 1 },
      'ids[]',
    ],
    get_gene_variants_summary: [{ gene: 'HBB', limit: 2 }, 'variants[]'],
  },
  cosmic: {
    search_by_gene: [{ gene: 'BRAF', limit: 1 }, 'mutation_type_summary[]'],
    get_mutation: [
      { mutation_id: 'COSM476' },
      (r, a) => r.gene && r.mutation_id === a.mutation_id,
    ],
    search_by_site: [
      { site: 'skin', gene: 'BRAF', limit: 1 },
      'top_mutated_genes[]',
    ],
    search_by_mutation_aa: [
      { mutation: 'V600E', gene: 'BRAF', limit: 1 },
      'mutations[]',
    ],
    search_by_mutation_cds: [
      { mutation: 'c.1799T>A', gene: 'BRAF', limit: 1 },
      'mutations[]',
    ],
    search_by_position: [
      { position: '7:140453136-140453136', limit: 1 },
      (r, a) =>
        r.searched_position === a.position &&
        r.total_found === 0 &&
        r.mutations.length === 0,
    ],
    search_free_text: [{ query: 'BRAF', limit: 1 }, 'mutations[]'],
    get_gene_mutation_profile: [{ gene: 'BRAF' }, 'mutation_types[]'],
    get_file_download_url: [
      { filepath: 'GRCh38/cosmic/v100/cancer_gene_census.csv' },
      (r) => r.download_url === 'https://example.invalid/fixture',
    ],
    list_fields: [{}, 'available_fields[]'],
  },
  ctgov: {
    search: [{ condition: 'migraine', pageSize: 1 }, 'text'],
    suggest: [{ input: 'migra', dictionary: 'Condition' }, 'text'],
    get: [{ nctId: 'NCT04280705' }, 'text'],
  },
  depmap: {
    list_datasets: [{}, 'datasets[]'],
    get_gene_dependency: [{ gene: 'TEST' }, 'lineage_breakdown[]'],
    get_gene_dependency_summary: [{ genes: ['TEST'] }, 'results[]'],
    get_gene_expression: [{ gene: 'TEST' }, 'highest_expression[]'],
    get_mutations: [{ gene: 'TEST' }, 'lineage_breakdown[]'],
    get_copy_number: [{ gene: 'TEST' }, 'highest_relative_copy_number[]'],
    get_drug_sensitivity: [{ drug: 'example' }, 'most_sensitive[]'],
    get_multi_gene_profile: [{ genes: ['BIG', 'TEST'] }, 'genes[]'],
    get_context_info: [{}, 'lineages[]'],
    get_biomarker_analysis: [
      { target_gene: 'TIED', biomarker_gene: 'TEST' },
      'most_dependent_mutated[]',
    ],
  },
  drugbank: {
    search_by_name: [{ query: 'Example1' }, drugIds('DB00001')],
    get_drug_details: [
      { drugbank_id: 'DB00001' },
      (r, a) =>
        r.drug.drugbank_id === a.drugbank_id && r.drug.name === 'Example1',
    ],
    search_by_indication: [{ query: 'example' }, drugIds('DB00001', 'DB00002')],
    search_by_target: [{ target: 'Example' }, drugIds('DB00001', 'DB00002')],
    get_drug_interactions: [{ drugbank_id: 'DB00001' }, 'interactions[]'],
    search_by_atc_code: [{ code: 'A01' }, drugIds('DB00001', 'DB00002')],
    get_pathways: [{ drugbank_id: 'DB00001' }, 'pathways[]'],
    search_by_structure: [{ smiles: 'CCO' }, drugIds('DB00001')],
    get_products: [{ drugbank_id: 'DB00001' }, 'products[]'],
    search_by_category: [
      { category: 'Example' },
      drugIds('DB00001', 'DB00002'),
    ],
    get_external_identifiers: [
      { drugbank_id: 'DB00001' },
      'external_identifiers[]',
    ],
    search_by_halflife: [
      { min_hours: 2, max_hours: 5 },
      drugIds('DB00001', 'DB00002'),
    ],
    get_similar_drugs: [{ drugbank_id: 'DB00001' }, drugIds('DB00002')],
    search_by_carrier: [{ carrier: 'Demo' }, drugIds('DB00001')],
    search_by_transporter: [{ transporter: 'Demo' }, drugIds('DB00001')],
    get_salts: [{ drugbank_id: 'DB00001' }, 'salts[]'],
  },
  ema: {
    search_medicines: [
      { active_substance: 'metformin', limit: 1 },
      'results[]',
    ],
    get_medicine_by_name: [{ name: 'Ozempic' }, 'medicine'],
    get_orphan_designations: [{ limit: 1 }, 'results[]'],
    get_supply_shortages: [{ limit: 1 }, 'results[]'],
    get_referrals: [{ limit: 1 }, 'results[]'],
    get_post_auth_procedures: [{ limit: 1 }, 'results[]'],
    get_dhpcs: [{ limit: 1 }, 'results[]'],
    get_psusas: [{ limit: 1 }, 'results[]'],
    get_pips: [{ limit: 1 }, 'results[]'],
    get_herbal_medicines: [{ limit: 1 }, 'results[]'],
    get_article58_medicines: [{ limit: 1 }, 'results[]'],
    search_epar_documents: [
      { medicine_name: 'Ozempic', limit: 1 },
      'results[]',
    ],
    search_all_documents: [{ medicine_name: 'Ozempic', limit: 1 }, 'results[]'],
    search_non_epar_documents: [
      { medicine_name: 'Ozempic', limit: 1 },
      'results[]',
    ],
  },
  eu_filings: {
    search_companies: [{ query: 'Siemens', limit: 1 }, 'companies[]'],
    get_company_by_lei: [
      { lei: 'W38RGI023J3WT1HWRP32' },
      (r, a) => r.lei === a.lei && r.name && r.country,
    ],
    get_company_filings: [{ entity_id: '2047', limit: 1 }, 'filings[]'],
    get_country_companies: [{ country: 'FR', limit: 1 }, 'companies[]'],
    get_entity_details: [
      { entity_id: '2047' },
      (r, a) => r.entity_id === a.entity_id && r.lei && r.name,
    ],
    get_filing_facts: [{ filing_id: '7' }, 'facts'],
    get_filing_validation: [{ filing_id: '7' }, 'validation_messages[]'],
    filter_filings: [
      { filings: [{ error_count: 0 }, { error_count: 1 }], max_errors: 0 },
      (r) => r.filings.length === 1 && r.filings[0].error_count === 0,
    ],
    get_dax40_companies: [{}, 'companies[]'],
    search_swiss_companies: [{ query: 'Nestle', limit: 1 }, 'companies[]'],
    get_swiss_company_info: [{ lei: 'KY37LUS27QQX7BB93L28' }, 'address'],
    get_six_listed_companies: [{}, 'companies[]'],
    search_uk_companies: [{ query: 'Tesco', limit: 1 }, 'companies[]'],
    get_uk_company_profile: [{ company_number: '00445790' }, 'name'],
    get_uk_company_filings: [
      { company_number: '00445790', limit: 1 },
      'filings[]',
    ],
    get_uk_company_accounts: [{ company_number: '00445790' }, 'accounts[]'],
    get_ftse100_companies: [{}, 'companies[]'],
    get_dimensional_facts: [
      {
        entity_id: '42',
        filing_id: '7',
        search_criteria: { concept: 'Revenue' },
      },
      'facts[]',
    ],
    build_fact_table: [
      { entity_id: '42', filing_id: '7', target_value: 100, tolerance: 0 },
      'table[]',
    ],
    search_facts_by_value: [
      { entity_id: '42', target_value: 100 },
      'matches[]',
    ],
    time_series_analysis: [
      { entity_id: '42', options: { concept: 'Revenue', periods: 1 } },
      'periods[]',
    ],
  },
  fda: {
    lookup_drug: [
      { search_term: 'aspirin', search_type: 'label', limit: 1 },
      'data',
    ],
    lookup_device: [{ search_term: 'pacemaker', limit: 1 }, 'data.results[]'],
    search_orange_book: [{ drug_name: 'Lipitor' }, 'data.brandProducts[]'],
    get_therapeutic_equivalents: [
      { drug_name: 'Lipitor' },
      'data.referenceListedDrug',
    ],
    get_patent_exclusivity: [{ nda_number: '020702' }, 'data.application'],
    analyze_patent_cliff: [
      { drug_name: 'Lipitor' },
      'data.patentCliffAnalysis',
    ],
    search_purple_book: [{ drug_name: 'Humira' }, 'data.referenceProducts[]'],
    get_biosimilar_interchangeability: [
      { reference_product: 'Humira' },
      'data.referenceProduct',
    ],
  },
  financials: {
    stock_summary: [{ symbol: 'AAPL' }, 'price'],
    stock_pricing: [{ symbol: 'AAPL' }, 'price'],
    stock_profile: [{ symbol: 'AAPL' }, 'industry'],
    stock_financials: [{ symbol: 'AAPL' }, 'financials'],
    stock_estimates: [{ symbol: 'AAPL' }, 'estimates[]'],
    stock_earnings_history: [{ symbol: 'AAPL' }, 'history[]'],
    stock_recommendations: [{ symbol: 'AAPL' }, 'ratings[]'],
    stock_esg: [{ symbol: 'AAPL' }, 'scores'],
    stock_dividends: [{ symbol: 'AAPL' }, 'history'],
    stock_technicals: [{ symbol: 'AAPL' }, 'adjustedClose'],
    stock_news: [{ symbol: 'AAPL' }, 'items[]'],
    stock_peers: [{ symbol: 'AAPL' }, 'rows[]'],
    stock_screener: [
      { symbol: '{"symbols":["AAPL","MSFT"],"minMarketCap":1}' },
      'results[]',
    ],
    stock_correlation: [{ symbol: 'AAPL,MSFT' }, 'dates[]'],
    stock_revenue_breakdown: [{ symbol: 'AAPL' }, 'breakdowns[]'],
    market_indices: [{}, 'rows[]'],
    economic_indicators: [{}, 'rows[]'],
    fred_series_search: [{ symbol: 'inflation' }, 'results[]'],
    fred_series_data: [{ symbol: 'UNRATE' }, 'observations[]'],
    fred_categories: [{ symbol: '0' }, 'categories[]'],
    fred_releases: [{}, 'dates[]'],
    fred_vintage_data: [{ symbol: 'UNRATE' }, 'comparisons[]'],
    fred_tags: [{ symbol: 'labor' }, 'tags[]'],
    fred_regional_data: [{ symbol: 'UNRATE' }, 'data[]'],
    fred_sources: [{}, 'sources[]'],
    fred_series_updates: [{}, 'series[]'],
    fred_series_relationships: [{ symbol: 'UNRATE' }, 'categories[]'],
    fred_maps_data: [{ symbol: 'UNRATE' }, 'data[]'],
  },
  geo: {
    search_datasets: [{ query: 'migraine', limit: 1 }, 'ids[]'],
    get_dataset_summary: [{ ids: ['200000100'] }, 'records[]'],
    search_profiles: [{ query: 'HBB', limit: 1 }, 'ids[]'],
    get_series_info: [{ accession: 'GSE100' }, 'results[]'],
    get_sample_info: [{ accession: 'GSM100' }, 'results[]'],
    get_platform_info: [{ accession: 'GPL570' }, 'results[]'],
    search_by_gene: [{ gene: 'HBB', limit: 2 }, 'ids[]'],
    get_download_links: [{ accession: 'GSE100' }, 'urls'],
  },
  gnomad: {
    get_variant: [{ variant_id: '11-5227002-T-A' }, 'rsids[]'],
    get_gene_variants: [{ gene: 'HBB' }, 'variants[]'],
    get_gene_constraint: [{ gene: 'HBB' }, 'constraint'],
    get_population_frequencies: [
      { variant_id: '11-5227002-T-A' },
      'exome.populations[]',
    ],
    search_variants_by_region: [
      { chrom: '11', start: 5226900, stop: 5227000 },
      'variants[]',
    ],
    get_structural_variants: [{ gene: 'HBB' }, 'structural_variants[]'],
    get_gene_info: [{ gene: 'HBB' }, 'mane_select_transcript'],
    batch_gene_constraint: [{ genes: ['HBB', 'HBA1'] }, 'results[]'],
    filter_rare_variants: [{ gene: 'HBB', max_af: 0.001 }, 'variants[]'],
  },
  gwas: {
    search_associations: [
      { query: 'type 2 diabetes mellitus', size: 1 },
      'associations[]',
    ],
    get_variant: [{ rs_id: 'rs7903146' }, 'mappedGenes[]'],
    get_variant_associations: [
      { rs_id: 'rs7903146', size: 1 },
      'associations[]',
    ],
    search_by_trait: [
      { trait: 'type 2 diabetes mellitus', size: 1 },
      'matchingTraits[]',
    ],
    get_study: [{ study_id: 'GCST006867' }, 'genotypingTechnologies[]'],
    search_studies: [
      { size: 1, disease_trait: 'Type 2 diabetes' },
      'studies[]',
    ],
    get_gene_associations: [{ gene: 'TCF7L2', size: 1 }, 'associations[]'],
    get_region_associations: [
      { chromosome: '10', start: 112998500, end: 112998700, size: 1 },
      'truncatedVariants[]',
    ],
    get_trait_associations: [
      { efo_id: 'MONDO_0005148', size: 1 },
      'associations[]',
    ],
    search_genes: [{ size: 1, gene: 'TCF7L2' }, 'entrezGeneIds[]'],
  },
  hmdb: {
    get_metabolite: [{ hmdb_id: 'HMDB00001' }, 'biofluid_locations[]'],
    search_metabolites: [{ query: 'example', limit: 1, page: 2 }, 'results[]'],
    get_metabolite_properties: [
      { hmdb_id: 'HMDB00001' },
      'experimental_properties[]',
    ],
    get_metabolite_spectra: [{ hmdb_id: 'HMDB00001' }, 'spectra[]'],
    get_metabolite_pathways: [
      { hmdb_id: 'HMDB00001' },
      (r) => r.pathways[0].name === 'Example',
    ],
    get_metabolite_diseases: [{ hmdb_id: 'HMDB00001' }, 'diseases[]'],
    get_metabolite_concentrations: [
      { hmdb_id: 'HMDB00001' },
      'normal_concentrations[]',
    ],
    search_by_mass: [{ mass: 1045.5345 }, 'results[]'],
  },
  jaspar: {
    search_matrices: [{ tf_name: 'CTCF', limit: 1 }, 'results[]'],
    get_matrix: [{ matrix_id: 'MA0139.1' }, 'species[]'],
    get_pwm: [{ matrix_id: 'MA0139.1' }, 'pwm'],
    scan_sequence: [
      { matrix_id: 'MA0139.1', sequence: 'ACGTACGTACGTACGTACGTACGT' },
      (r, a) =>
        r.sequence_length === a.sequence.length &&
        r.total_hits === 0 &&
        r.hits.length === 0 &&
        r.motif_length > 0,
    ],
    variant_impact: [
      {
        matrix_id: 'MA0139.1',
        ref_sequence: 'ACGTACGTACGTACGTACGTACGT',
        alt_sequence: 'ACGTACGTACGTACGTACGTAGGT',
      },
      (r) =>
        r.effect &&
        r.ref_hits === 0 &&
        r.alt_hits === 0 &&
        r.score_difference === 0,
    ],
    list_collections: [{}, 'collections[]'],
    list_species: [{ limit: 1 }, 'species[]'],
  },
  medicaid: {
    get_nadac_pricing: [{ drug_name: 'aspirin', limit: 1 }, 'data[]'],
    compare_drug_pricing: [
      {
        drug_names: ['ASPIRIN'],
        limit: 1,
        start_date: '2026-01-01',
        end_date: '2026-03-31',
      },
      'data[]',
    ],
    get_enrollment_trends: [{ state: 'WA', limit: 1 }, 'data[]'],
    compare_state_enrollment: [
      { states: ['AL', 'AK'], month: '2026-06' },
      (r, a) => a.states.every((state) => r.data[state]?.length > 0),
    ],
    get_drug_rebate_info: [{ limit: 1 }, 'data[]'],
    search_state_formulary: [
      { state: 'CA', ingredient: 'aspirin', limit: 1 },
      'results[]',
    ],
    get_drug_utilization: [{ state: 'CA', year: 2024, limit: 1 }, 'data[]'],
    get_federal_upper_limits: [{ limit: 1 }, 'data[]'],
    list_available_datasets: [{}, 'data[]'],
    search_datasets: [{ dataset_id: 'nadac', limit: 1 }, 'data[]'],
  },
  medicare: {
    search_providers: [
      { geo_level: 'State', geo_code: 'CA', size: 1 },
      'providers[]',
    ],
    search_prescribers: [{ size: 1 }, 'prescribers[]'],
    search_hospitals: [{ size: 1 }, 'hospitals[]'],
    search_spending: [
      { spending_type: 'part_b', spending_drug_name: 'Keytruda', size: 1 },
      'drugs[]',
    ],
    search_formulary: [
      { ndc_code: '00002-1433-80', size: 1 },
      'formulary_entries[]',
    ],
    get_hospital_star_rating: [{ size: 1 }, 'hospitals[]'],
    get_readmission_rates: [{ size: 1 }, 'readmissions[]'],
    get_hospital_infections: [{ size: 1 }, 'infections[]'],
    get_mortality_rates: [{ size: 1 }, 'mortality[]'],
    search_hospitals_by_quality: [
      { quality_state: 'NY', min_star_rating: 5, size: 2 },
      'hospitals[]',
    ],
    compare_hospitals: [
      { hospital_ids: ['010001', '010005'] },
      (r, a) =>
        a.hospital_ids.every((id) =>
          r.hospitals.some(
            (h) =>
              h.facility_id === id &&
              h.facility_name &&
              [h.readmissions, h.mortality, h.infections].some(
                (list) => list?.length > 0,
              ),
          ),
        ),
    ],
    get_vbp_scores: [{ size: 1 }, 'vbp_scores[]'],
    get_hcahps_scores: [{ size: 1 }, 'hcahps_scores[]'],
    get_asp_pricing: [
      { hcpcs_code_asp: '90371' },
      (r, a) =>
        r.found === true &&
        r.hcpcs_code === a.hcpcs_code_asp &&
        r.payment_limit > 0,
    ],
    get_asp_trend: [
      {
        hcpcs_code_asp: '90371',
        start_quarter: '2025Q2',
        end_quarter: '2025Q4',
      },
      (r) =>
        r.missing_quarters.length === 0 &&
        r.trend_data.map((t) => t.quarter).join(',') ===
          '2025Q2,2025Q3,2025Q4' &&
        r.trend_data.every((t) => t.payment_limit > 0),
    ],
    compare_asp_pricing: [
      { hcpcs_codes: ['90371', 'J9271'] },
      (r, a) =>
        a.hcpcs_codes.every((code) =>
          r.comparisons.some(
            (row) => row.hcpcs_code === code && row.payment_limit > 0,
          ),
        ),
    ],
    get_formulary_trend: [
      { start_month: '202607', end_month: '202608', rxcui: '1551300' },
      (r) =>
        r.missing_months.length === 0 &&
        r.trend_data.map((t) => t.month).join(',') === '202607,202608' &&
        r.trend_data.every((t) => t.formularies_with_coverage > 0),
    ],
  },
  monarch: {
    search: [{ query: 'migraine', limit: 1 }, 'items[]'],
    get_entity: [{ id: 'MONDO:0005148' }, 'xref[]'],
    get_associations: [{ id: 'MONDO:0005148', limit: 1 }, 'items[]'],
    get_disease_genes: [{ disease_id: 'MONDO:0005148' }, 'genes[]'],
    get_gene_diseases: [{ gene_id: 'HGNC:1100' }, 'diseases[]'],
    get_gene_phenotypes: [{ gene_id: 'HGNC:1100' }, 'phenotypes[]'],
    get_disease_phenotypes: [{ disease_id: 'MONDO:0005148' }, 'phenotypes[]'],
    get_phenotype_genes: [{ hpo_id: 'HP:0001250' }, 'genes[]'],
    phenotype_gene_search: [{ hpo_ids: ['HP:0001250'] }, 'top_candidates[]'],
  },
  ncbi: {
    search_gene: [
      { query: 'HBB[gene] AND human[orgn]', limit: 1 },
      'results[]',
    ],
    get_gene: [{ gene_id: '3043' }, 'mim[]'],
    search_protein: [
      { query: 'hemoglobin[title] AND human[orgn]', limit: 1 },
      'results[]',
    ],
    get_protein: [{ protein_id: 'NP_000509.1' }, 'properties'],
    search_nucleotide: [
      { query: 'HBB[gene] AND human[orgn]', limit: 1 },
      'results[]',
    ],
    get_gene_links: [{ gene_id: '3043', link_db: 'pubmed' }, 'linksets[]'],
    search_omim: [{ query: 'migraine', limit: 1 }, 'results[]'],
  },
  nlm: {
    'icd-10-cm': [{ terms: 'migraine', maxList: 1 }, 'results[]'],
    'icd-11': [{ terms: 'migraine', maxList: 1 }, 'results[]'],
    'hcpcs-LII': [{ terms: 'wheelchair', maxList: 1 }, 'results[]'],
    'npi-organizations': [{ terms: 'hospital', maxList: 1 }, 'results[]'],
    'npi-individuals': [
      { terms: 'Example', maxList: 1 },
      (r) => r.totalCount === 0 && r.results.length === 0,
    ],
    'hpo-vocabulary': [{ terms: 'seizure', maxList: 1 }, '[]'],
    conditions: [{ terms: 'migraine', maxList: 1 }, '[]'],
    'rx-terms': [{ terms: 'aspirin', maxList: 1 }, 'results[]'],
    'loinc-questions': [{ terms: 'glucose', maxList: 1 }, 'results[]'],
    'ncbi-genes': [{ terms: 'HBB', maxList: 1 }, 'results[]'],
    'major-surgeries-implants': [{ terms: 'knee', maxList: 1 }, 'results[]'],
  },
  openalex: {
    search_works: [{ query: 'migraine', max_results: 1 }, 'results[]'],
    get_work: [{ id: 'W2741809807' }, 'authorships[]'],
    search_authors: [{ query: 'Darwin', max_results: 1 }, 'results[]'],
    get_author: [{ id: 'A5023888391' }, 'last_known_institutions[]'],
    search_institutions: [{ query: 'Oxford', max_results: 1 }, 'results[]'],
    get_institution: [{ id: 'I63966007' }, 'topics[]'],
    search_topics: [{ query: 'genetics', max_results: 1 }, 'results[]'],
    get_works_by_author: [
      { authorId: 'A5023888391', max_results: 1 },
      'results[]',
    ],
    get_works_by_institution: [
      { institutionId: 'I63966007', max_results: 1 },
      'results[]',
    ],
    get_cited_by: [{ workId: 'W2741809807', max_results: 1 }, 'results[]'],
  },
  opentargets: {
    search_targets: [{ query: 'HBB', size: 1 }, 'data.search.hits[]'],
    search_diseases: [{ query: 'migraine', size: 1 }, 'data.search.hits[]'],
    get_target_disease_associations: [
      { targetId: 'ENSG00000244734', size: 1 },
      (r, a) =>
        r.data.target.id === a.targetId &&
        r.data.target.associatedDiseases.rows.length > 0,
    ],
    get_disease_targets_summary: [
      { diseaseId: 'MONDO_0005277', size: 1 },
      'targets[]',
    ],
    get_target_details: [{ id: 'ENSG00000244734' }, 'data.target.id'],
    get_disease_details: [{ id: 'MONDO_0005277' }, 'data.disease.id'],
  },
  patents: {
    ppubs_search_patents: [{ query: '("6103599").pn.', limit: 1 }, 'patents[]'],
    ppubs_search_applications: [{ query: 'bicycle', limit: 1 }, 'patents[]'],
    ppubs_get_full_document: [
      { guid: 'US-6103599-A', source_type: 'USPAT' },
      'assigneeName[]',
    ],
    ppubs_get_patent_by_number: [
      { patent_number: 'US-6103599-A' },
      'assigneeName[]',
    ],
    ppubs_download_patent_pdf: [{ patent_number: 'US-6103599-A' }, 'content'],
    get_app: [{ app_num: '12345678' }, uspto('patent/applications/12345678')],
    get_app_metadata: [
      { app_num: '12345678' },
      uspto('patent/applications/12345678/meta-data'),
    ],
    get_app_adjustment: [
      { app_num: '12345678' },
      uspto('patent/applications/12345678/adjustment'),
    ],
    get_app_assignment: [
      { app_num: '12345678' },
      uspto('patent/applications/12345678/assignment'),
    ],
    get_app_attorney: [
      { app_num: '12345678' },
      uspto('patent/applications/12345678/attorney'),
    ],
    get_app_continuity: [
      { app_num: '12345678' },
      uspto('patent/applications/12345678/continuity'),
    ],
    get_app_foreign_priority: [
      { app_num: '12345678' },
      uspto('patent/applications/12345678/foreign-priority'),
    ],
    get_app_transactions: [
      { app_num: '12345678' },
      uspto('patent/applications/12345678/transactions'),
    ],
    get_app_documents: [
      { app_num: '12345678' },
      uspto('patent/applications/12345678/documents'),
    ],
    get_app_associated_documents: [
      { app_num: '12345678' },
      uspto('patent/applications/12345678/associated-documents'),
    ],
    search_applications: [
      { q: 'bicycle', limit: 1 },
      uspto('patent/applications/search'),
    ],
    search_applications_post: [
      { q: 'bicycle', limit: 1 },
      uspto('patent/applications/search', 'POST'),
    ],
    download_applications: [
      { q: 'bicycle', limit: 1 },
      uspto('patent/applications/search/download'),
    ],
    download_applications_post: [
      { q: 'bicycle', limit: 1 },
      uspto('patent/applications/search/download', 'POST'),
    ],
    get_status_codes: [
      { q: 'bicycle', limit: 1 },
      uspto('patent/status-codes'),
    ],
    get_status_codes_post: [
      { q: 'bicycle', limit: 1 },
      uspto('patent/status-codes', 'POST'),
    ],
    search_datasets: [
      { q: 'bicycle', limit: 1 },
      uspto('datasets/products/search'),
    ],
    get_dataset_product: [
      { product_id: 'AB-CD', limit: 1 },
      uspto('datasets/products/AB-CD'),
    ],
  },
  pubchem: {
    search_compounds: [{ query: 'aspirin', max_records: 1 }, 'details'],
    get_compound_info: [{ cid: 2244 }, 'PC_Compounds[]'],
    search_by_smiles: [{ smiles: 'CCO', max_records: 1 }, 'details'],
    get_compound_synonyms: [{ cid: 2244 }, 'InformationList'],
    search_similar_compounds: [
      { smiles: 'CCO', max_records: 2 },
      'IdentifierList.CID[]',
    ],
    get_3d_conformers: [{ cid: 2244 }, 'properties'],
    analyze_stereochemistry: [{ cid: 2244 }, 'stereochemistry'],
    get_compound_properties: [
      { cid: 2244, properties: ['MolecularFormula'] },
      'PropertyTable',
    ],
    get_assay_info: [{ aid: 1 }, 'PC_AssayContainer[]'],
    get_safety_data: [{ cid: 2244 }, 'Record'],
    batch_compound_lookup: [
      { cids: [2244, 1983], operation: 'property' },
      (r, a) =>
        a.cids.every((cid) =>
          r.batch_results.some(
            (item) =>
              item.cid === cid &&
              item.success === true &&
              item.data.PropertyTable.Properties.some(
                (row) => row.CID === cid && row.MolecularWeight > 0,
              ),
          ),
        ),
    ],
    get_patent_ids: [{ cid: 2244 }, 'patent_ids[]'],
  },
  pubmed: {
    search_keywords: [{ keywords: 'migraine', num_results: 1 }, '[]'],
    search_advanced: [{ term: 'migraine', num_results: 1 }, '[]'],
    get_article_metadata: [{ pmid: '31452104' }, 'authors[]'],
    get_article_pdf: [{ pmid: '35012345' }, 'pdf_url'],
  },
  sec: {
    search_companies: [{ query: 'abc' }, 'companies[]'],
    get_company_cik: [
      { ticker: 'ABC' },
      (r) => r.found && r.cik === '0000000123',
    ],
    get_company_submissions: [{ cik_or_ticker: '123' }, 'recentFilings[]'],
    get_company_facts: [{ cik_or_ticker: '123' }, 'facts'],
    get_company_concept: [
      { cik_or_ticker: '123', taxonomy: 'us-gaap', tag: 'Revenues' },
      'units',
    ],
    get_frames_data: [
      { taxonomy: 'us-gaap', tag: 'Assets', unit: 'USD', frame: 'CY2024Q4I' },
      'companies[]',
    ],
    filter_filings: [
      {
        filings: [
          { form: '10-Q', filingDate: '2025-01-01' },
          { form: '10-K', filingDate: '2024-10-01' },
        ],
        form_type: '10-Q',
      },
      (r) => r.filings.length === 1 && r.filings[0].form === '10-Q',
    ],
    get_dimensional_facts: [
      {
        accession_number: '0000000123-25-000002',
        cik_or_ticker: '123',
        search_criteria: { concept: 'Loss' },
      },
      'matchingFacts[]',
    ],
    search_facts_by_value: [
      {
        cik_or_ticker: '123',
        target_value: 0,
        tolerance: 0,
      },
      (r) => r.matchingFacts.some((f) => f.concept === 'Cost'),
    ],
    build_fact_table: [
      {
        cik_or_ticker: '123',
        target_value: 400000000,
        tolerance: 700000000,
        options: { filters: { formType: '10-K', concept: 'Revenues' } },
      },
      (r) => r.table.some((row) => row.value === 1e9),
    ],
    time_series_dimensional_analysis: [{ cik_or_ticker: '123' }, 'analysis'],
  },
};
