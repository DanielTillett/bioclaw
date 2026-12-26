// Additional cases for the complete tool inventory. Each tuple is a tool,
// public arguments and a check on the decoded MCP result.
const batch = (rows) => rows.length === 2 && rows.every((row) => row.success);
const pdb = (text) => text.includes('HEADER') && text.includes('ATOM  ');
const search = (r, a) =>
  r.results.length > 0 &&
  r.results.length <= a.size &&
  r.results.every((x) => x.primaryAccession);
const estimate = (r) =>
  r.success && r.dry_run && Number.isFinite(r.estimated_bytes);

export const extra = {
  alphafold: [
    [
      'get_structure',
      { uniprotId: 'P69905' },
      (r) => r.modelEntityId === 'AF-P69905-F1',
    ],
    [
      'download_structure',
      { uniprotId: 'P69905' },
      (r) => pdb(r) && r.includes('P69905'),
    ],
    [
      'check_availability',
      { uniprotId: 'P69905' },
      (r) => r.available && r.structureCount > 0,
    ],
    [
      'batch_structure_info',
      { uniprotIds: ['P69905', 'P68871'] },
      (r) => batch(r.batchResults),
    ],
    [
      'batch_download',
      { uniprotIds: ['P69905', 'P68871'] },
      (r) =>
        batch(r.batchDownloads) &&
        r.batchDownloads.every((x) => pdb(x.content)),
    ],
    [
      'compare_structures',
      { uniprotIds: ['P69905', 'P68871'] },
      (r) =>
        r.structureComparison.length === 2 &&
        r.structureComparison.every((x) => x.entryId),
    ],
    [
      'get_coverage_info',
      { uniprotId: 'P69905' },
      (r) => r.uniprotId === 'P69905' && r.coverage.percentage > 0,
    ],
    [
      'export_for_pymol',
      { uniprotId: 'P69905' },
      (r) => r.pymolScript.includes('P69905') && r.structureUrl,
    ],
    [
      'export_for_chimerax',
      { uniprotId: 'P69905' },
      (r) => r.chimeraScript.includes('P69905') && r.structureUrl,
    ],
  ],
  ensembl: [
    [
      'get_assembly_info',
      { species: 'homo_sapiens' },
      (r) => r.assembly_name.startsWith('GRCh'),
    ],
    [
      'get_transcripts',
      { gene_id: 'ENSG00000244734' },
      (r, a) => r.gene_id === a.gene_id && r.transcripts.length > 0,
    ],
    [
      'get_gene_tree',
      { gene_id: 'ENSG00000244734' },
      (r) => r.id && r.tree && r.type === 'gene tree',
    ],
    [
      'get_xrefs',
      { gene_id: 'ENSG00000244734' },
      (r) => r[0].dbname && r[0].display_id,
    ],
    [
      'search_genes',
      { query: 'HBB', limit: 2 },
      (r) => r.some((x) => x.id === 'ENSG00000244734') && r.length <= 2,
    ],
    [
      'get_sequence',
      { region: '11:5226900-5226905' },
      (r) => r.startsWith('>') && r.split('\n')[1].length === 6,
    ],
    [
      'get_cds_sequence',
      { transcript_id: 'ENST00000335295' },
      (r, a) => r.startsWith('>' + a.transcript_id) && r.includes('\n'),
    ],
    [
      'translate_sequence',
      { sequence: 'ATGGCTTAA' },
      (r) => r.protein_sequence === 'MA*',
    ],
    [
      'get_homologs',
      { gene_id: 'ENSG00000139618', target_species: 'mus_musculus' },
      (r, a) => r.data[0].id === a.gene_id && r.data[0].homologies.length > 0,
    ],
    [
      'get_variants',
      { region: '11:5226900-5227000' },
      (r) => r[0].feature_type === 'variation',
    ],
    [
      'get_variant_consequences',
      { variants: ['rs7903146'] },
      (r, a) => r[0].id === a.variants[0] && r[0].most_severe_consequence,
    ],
    [
      'get_regulatory_features',
      { region: '17:7668000-7688000' },
      (r) => r[0].id && r[0].start > 0,
    ],
    [
      'get_motif_features',
      { region: '17:7668000-7688000' },
      (r) => r[0].start > 0 && Number.isFinite(r[0].score),
    ],
    [
      'map_coordinates',
      {
        region: '11:5226900-5227000',
        source_assembly: 'GRCh38',
        target_assembly: 'GRCh37',
      },
      (r, a) => r.mappings[0].mapped.assembly === a.target_assembly,
    ],
    [
      'list_species',
      {},
      (r) => r.species.some((x) => x.name === 'homo_sapiens'),
    ],
    [
      'get_karyotype',
      {},
      (r) => r.karyotype.length > 0 && r.chromosomes.length > 0,
    ],
    [
      'batch_gene_lookup',
      { gene_ids: ['ENSG00000244734', 'ENSG00000139618'] },
      (r, a) => a.gene_ids.every((id) => r[id].id === id),
    ],
    [
      'batch_sequence_fetch',
      { regions: ['11:5226900-5226905', '11:5226920-5226925'] },
      (r) =>
        batch(r.batch_results) &&
        r.batch_results.every((x) => x.data.startsWith('>')),
    ],
  ],
  fda: [
    [
      'resolve_drug',
      { query: 'aspirin', include_orange_purple_book: false },
      (r) => r.success && r.data.matched && r.data.canonical,
    ],
    [
      'fda_info',
      {
        method: 'lookup_drug',
        search_term: 'aspirin',
        search_type: 'label',
        limit: 1,
      },
      (r) => r.success && r.data.results.length === 1,
    ],
    [
      'get_label_sections',
      { drug_name: 'aspirin', limit: 1 },
      (r) => r.success && r.data.labels.length === 1,
    ],
    [
      'compare_labels',
      { drugs: ['aspirin', 'ibuprofen'] },
      (r) => r.success && r.data.drug_profiles.length === 2,
    ],
    [
      'summarise_adverse_events',
      { drug_name: 'aspirin', top_reactions_limit: 2 },
      (r) => r.success && r.data.cohort.total_reports > 0,
    ],
  ],
  geneontology: [
    [
      'search_go_terms',
      { query: 'cellular process', size: 1 },
      (r) => r.returnedResults === 1 && r.results[0].id,
    ],
    [
      'validate_go_id',
      { id: 'GO:0008150' },
      (r) => r.valid_format && r.exists && r.normalized_id === 'GO:0008150',
    ],
    ['get_ontology_stats', {}, (r) => r.all_ontology_terms > 0 && r.version],
  ],
  gtex: [
    [
      'get_gene_expression',
      { gencodeId: 'ENSG00000141510.16' },
      (r) => r.includes('TP53 (ENSG00000141510.16)'),
    ],
    [
      'get_median_gene_expression',
      { gencodeId: 'ENSG00000141510.16' },
      (r) => r.includes('TP53 (ENSG00000141510.16)'),
    ],
    [
      'get_top_expressed_genes',
      { tissueSiteDetailId: 'Whole_Blood' },
      (r) => r.includes('Top Expressed Genes in Whole Blood'),
    ],
    [
      'get_tissue_specific_genes',
      { tissueSiteDetailId: 'Whole_Blood' },
      (r) => r.includes('Candidate Tissue-Specific Genes'),
    ],
    [
      'get_clustered_expression',
      { gencodeIds: ['ENSG00000141510.16', 'ENSG00000139618.14'] },
      (r) => r.includes('BRCA2'),
    ],
    [
      'calculate_expression_correlation',
      { gencodeIds: ['ENSG00000141510.16', 'ENSG00000139618.14'] },
      (r) => r.includes('r = '),
    ],
    [
      'get_differential_expression',
      {
        gencodeId: 'ENSG00000141510.16',
        comparisonGroups: ['Whole_Blood', 'Liver'],
      },
      (r) => r.includes('Whole_Blood vs Liver'),
    ],
    [
      'get_eqtl_genes',
      { tissueSiteDetailId: 'Whole_Blood', pageSize: 2 },
      (r) => r.includes('2 eGenes'),
    ],
    [
      'get_single_tissue_eqtls',
      { gencodeId: 'ENSG00000238009.6', tissueSiteDetailId: 'Whole_Blood' },
      (r) => r.includes('Single Tissue eQTLs ('),
    ],
    [
      'calculate_dynamic_eqtl',
      {
        gencodeId: 'ENSG00000141510.16',
        snpId: 'rs1042522',
        tissueSiteDetailIds: ['Whole_Blood'],
      },
      (r) => r.includes('Reported error:'),
    ],
    [
      'get_multi_tissue_eqtls',
      { gencodeId: 'ENSG00000141510.16' },
      (r) => r.includes('gene-variant combinations'),
    ],
    [
      'get_sqtl_results',
      { tissueSiteDetailId: 'Whole_Blood', pageSize: 2 },
      (r) => r.includes('2 sGenes'),
    ],
    [
      'analyze_ld_structure',
      { chr: 'chr17', position: 7676154 },
      (r) => r.includes('chr17_7676154_G_C_b38'),
    ],
    [
      'search_genes',
      { query: 'TP53', pageSize: 2 },
      (r) =>
        r.includes('Found 2 genes') && /\*\*\w*TP53\w*\*\* \(ENSG\d+/.test(r),
    ],
    [
      'get_variants',
      { chr: 'chr17', start: 7676130, end: 7676180 },
      (r) => r.includes('chr17_7676154_G_C_b38'),
    ],
    ['get_subject_phenotypes', {}, (r) => r.includes('Subject Information (')],
    [
      'validate_gene_id',
      { geneId: 'ENSG00000141510.16' },
      (r) => r.includes('Valid Gene IDs (1)'),
    ],
    [
      'validate_variant_id',
      { variantId: 'chr17_7676154_G_C_b38' },
      (r) => r.includes('Valid Variant IDs (1)'),
    ],
    ['get_dataset_info', {}, (r) => r.includes('gtex_v8')],
    [
      'search_transcripts',
      { gencodeId: 'ENSG00000141510.16' },
      (r) => r.includes('Transcripts for TP53'),
    ],
    [
      'get_gene_info',
      { geneSymbol: 'TP53' },
      (r) => r.includes('TP53 (ENSG00000141510.16)'),
    ],
    [
      'get_sample_info',
      { tissueSiteDetailId: 'Whole_Blood' },
      (r) => r.includes('Whole Blood'),
    ],
  ],
  hpo: [
    [
      'search_hpo_terms',
      { query: 'migraine', max: 2 },
      (r) => r.includes('HP:0002076'),
    ],
    [
      'get_hpo_ancestors',
      { id: 'HP:0001250', max: 2 },
      (r, a) =>
        r.includes(a.id) && r.includes('showing') && r.includes('• HP:'),
    ],
    [
      'get_hpo_parents',
      { id: 'HP:0001250', max: 2 },
      (r, a) =>
        r.includes(a.id) && r.includes('showing') && r.includes('• HP:'),
    ],
    [
      'get_hpo_children',
      { id: 'HP:0001250', max: 2 },
      (r, a) =>
        r.includes(a.id) && r.includes('showing') && r.includes('• HP:'),
    ],
    [
      'get_hpo_descendants',
      { id: 'HP:0001250', max: 2 },
      (r, a) =>
        r.includes(a.id) && r.includes('showing') && r.includes('• HP:'),
    ],
    [
      'validate_hpo_id',
      { id: 'HP:0001250' },
      (r) => r.includes('Term exists: Seizure'),
    ],
    [
      'get_hpo_term_path',
      { id: 'HP:0001250' },
      (r, a) => r.includes('HP:0000001') && r.includes(a.id),
    ],
    [
      'get_hpo_term_stats',
      { id: 'HP:0001250' },
      (r) => r.includes('Statistics for HP:0001250'),
    ],
    [
      'get_all_hpo_terms',
      { max: 2 },
      (r) => r.includes('showing 1-2') && r.includes('HP:'),
    ],
    [
      'compare_hpo_terms',
      { term1: 'HP:0001250', term2: 'HP:0002076' },
      (r, a) =>
        r.includes('Comparison of HPO Terms') &&
        r.includes(a.term1) &&
        r.includes(a.term2) &&
        r.includes('Common Ancestors'),
    ],
    [
      'batch_get_hpo_terms',
      { ids: ['HP:0001250', 'HP:0002076'] },
      (r) => r.includes('2/2 terms retrieved'),
    ],
  ],
  kegg: [
    [
      'get_database_info',
      { database: 'pathway' },
      (r) => r.info.includes('pathway'),
    ],
    [
      'search_pathways',
      { query: 'glycolysis', max_results: 2 },
      (r, a) =>
        r.returned_count > 0 &&
        r.returned_count <= a.max_results &&
        Object.keys(r.pathways).length > 0,
    ],
    [
      'search_genes',
      { query: 'HBB', max_results: 2, organism_code: 'hsa' },
      (r, a) =>
        r.returned_count > 0 &&
        r.returned_count <= a.max_results &&
        Object.keys(r.genes).length > 0,
    ],
    [
      'search_compounds',
      { query: 'glucose', max_results: 2 },
      (r, a) =>
        r.returned_count > 0 &&
        r.returned_count <= a.max_results &&
        Object.keys(r.compounds).length > 0,
    ],
    [
      'search_reactions',
      { query: 'ATP', max_results: 2 },
      (r, a) =>
        r.returned_count > 0 &&
        r.returned_count <= a.max_results &&
        Object.keys(r.reactions).length > 0,
    ],
    [
      'search_enzymes',
      { query: 'lactase', max_results: 2 },
      (r, a) =>
        r.returned_count > 0 &&
        r.returned_count <= a.max_results &&
        Object.keys(r.enzymes).length > 0,
    ],
    [
      'search_diseases',
      { query: 'diabetes', max_results: 2 },
      (r, a) =>
        r.returned_count > 0 &&
        r.returned_count <= a.max_results &&
        Object.keys(r.diseases).length > 0,
    ],
    [
      'search_drugs',
      { query: 'aspirin', max_results: 2 },
      (r, a) =>
        r.returned_count > 0 &&
        r.returned_count <= a.max_results &&
        Object.keys(r.drugs).length > 0,
    ],
    [
      'search_modules',
      { query: 'glycolysis', max_results: 2 },
      (r, a) =>
        r.returned_count > 0 &&
        r.returned_count <= a.max_results &&
        Object.keys(r.modules).length > 0,
    ],
    [
      'search_ko_entries',
      { query: 'hemoglobin', max_results: 2 },
      (r, a) =>
        r.returned_count > 0 &&
        r.returned_count <= a.max_results &&
        Object.keys(r.ko_entries).length > 0,
    ],
    [
      'search_glycans',
      { query: 'glucose', max_results: 2 },
      (r, a) =>
        r.returned_count > 0 &&
        r.returned_count <= a.max_results &&
        Object.keys(r.glycans).length > 0,
    ],
    [
      'search_brite',
      { query: 'pathway', max_results: 2 },
      (r, a) =>
        r.returned_count > 0 &&
        r.returned_count <= a.max_results &&
        Object.keys(r.brite_entries).length > 0,
    ],
    [
      'get_pathway_info',
      { pathway_id: 'hsa00010' },
      (r) => r.entry === 'hsa00010' && r.name,
    ],
    ['get_pathway_genes', { pathway_id: 'hsa00010' }, (r) => r.gene_count > 0],
    [
      'get_compound_info',
      { compound_id: 'C00031' },
      (r) => r.entry === 'C00031' && r.name,
    ],
    [
      'get_reaction_info',
      { reaction_id: 'R00001' },
      (r) => r.entry === 'R00001' && r.name,
    ],
    [
      'get_enzyme_info',
      { ec_number: '1.1.1.1' },
      (r) => r.entry === 'ec:1.1.1.1' && r.name,
    ],
    [
      'get_disease_info',
      { disease_id: 'H00001' },
      (r) => r.entry === 'H00001' && r.name,
    ],
    [
      'get_drug_info',
      { drug_id: 'D00109' },
      (r) => r.entry === 'D00109' && r.name,
    ],
    [
      'get_drug_interactions',
      { drug_ids: ['D00109'] },
      (r) => r.interaction_count > 0,
    ],
    [
      'get_module_info',
      { module_id: 'M00001' },
      (r) => r.entry === 'M00001' && r.name,
    ],
    ['get_ko_info', { ko_id: 'K00844' }, (r) => r.entry === 'K00844' && r.name],
    [
      'get_glycan_info',
      { glycan_id: 'G00001' },
      (r) => r.entry === 'G00001' && r.name,
    ],
    [
      'get_brite_info',
      { brite_id: 'br08901' },
      (r, a) => r.name === a.brite_id && r.children.length > 0,
    ],
    [
      'get_pathway_compounds',
      { pathway_id: 'map00010' },
      (r) => r.compound_count > 0,
    ],
    [
      'get_pathway_reactions',
      { pathway_id: 'map00010' },
      (r) => r.reaction_count > 0,
    ],
    [
      'get_compound_reactions',
      { compound_id: 'C00031' },
      (r) => r.reaction_count > 0,
    ],
    [
      'get_gene_info',
      { gene_id: 'hsa:3043', include_sequences: false },
      (r) => r.entry === '3043' && r.name,
    ],
    [
      'get_gene_orthologs',
      { gene_id: 'hsa:3043', target_organisms: ['mmu'] },
      (r) => r.ortholog_count > 0,
    ],
    [
      'batch_entry_lookup',
      { entry_ids: ['C00031', 'C00001'] },
      (r) => r.successful === 2 && r.failed === 0,
    ],
    [
      'convert_identifiers',
      { source_db: 'hsa', target_db: 'ncbi-geneid', identifiers: ['3043'] },
      (r) => r.conversion_count === 1,
    ],
    [
      'find_related_entries',
      {
        source_db: 'pathway',
        target_db: 'compound',
        source_entries: ['map00010'],
      },
      (r) => r.link_count > 0,
    ],
  ],
  patents: [
    ['google_search_patents', { query: 'bicycle', dry_run: true }, estimate],
    [
      'google_search_by_inventor',
      { inventor_name: 'Example', dry_run: true },
      estimate,
    ],
    [
      'google_search_by_assignee',
      { assignee_name: 'Example', dry_run: true },
      estimate,
    ],
    ['google_search_by_cpc', { cpc_code: 'B62K', dry_run: true }, estimate],
    [
      'google_get_patent',
      { publication_number: 'US-6103599-A', dry_run: true },
      estimate,
    ],
    [
      'google_get_patent_claims',
      { publication_number: 'US-6103599-A', dry_run: true },
      estimate,
    ],
    [
      'google_get_patent_description',
      { publication_number: 'US-6103599-A', dry_run: true },
      estimate,
    ],
  ],
  pdb: [
    [
      'search_structures',
      { query: 'hemoglobin', limit: 1 },
      (r) => r.total_count > 0 && r.result_set.length === 1,
    ],
    [
      'download_structure',
      { pdb_id: '4HHB', format: 'pdb' },
      (r) => pdb(r) && r.includes('4HHB'),
    ],
    ['get_structure_info', { pdb_id: '4HHB' }, (r) => r.entry.id === '4HHB'],
    [
      'search_by_uniprot',
      { uniprot_id: 'P69905', limit: 2 },
      (r) =>
        r.result_set.length === 2 && r.result_set.every((x) => x.identifier),
    ],
  ],
  reactome: [
    [
      'search_pathways',
      { query: 'metabolism', size: 1 },
      (r) => r.results.length === 1 && r.results[0].id,
    ],
    [
      'find_pathways_by_gene',
      { gene: 'HBB' },
      (r, a) => r.pathways.length > 0 && r.gene === a.gene,
    ],
    [
      'find_pathways_by_disease',
      { disease: 'diabetes', size: 2 },
      (r, a) => r.pathways.length === 2 && r.disease === a.disease,
    ],
    [
      'get_pathway_hierarchy',
      { id: 'R-HSA-109581' },
      (r, a) => r.pathwayId === a.id && r.children.length > 0,
    ],
    [
      'get_pathway_participants',
      { id: 'R-HSA-109581' },
      (r, a) => r.pathwayId === a.id && r.participants.length > 0,
    ],
    [
      'get_pathway_reactions',
      { id: 'R-HSA-109581' },
      (r, a) => r.pathwayId === a.id && r.reactions.length > 0,
    ],
    [
      'get_protein_interactions',
      { pathwayId: 'R-HSA-109581' },
      (r, a) => r.pathwayId === a.pathwayId && r.proteins.length > 0,
    ],
  ],
  stringdb: [
    [
      'get_protein_annotations',
      { protein_ids: ['HBA1', 'HBA2'], species: '9606' },
      (r) => r.proteins.length === 2,
    ],
    [
      'get_protein_interactions',
      { protein_id: 'HBA1', limit: 2, species: '9606' },
      (r) => r.interactions.length === 2,
    ],
    [
      'get_interaction_network',
      { protein_ids: ['HBA1', 'HBB', 'HBA2'], species: '9606' },
      (r) => r.nodes.length >= 3 && r.edges.length > 0,
    ],
    [
      'get_functional_enrichment',
      { protein_ids: ['HBA1', 'HBB', 'HBA2'], species: '9606' },
      (r) => r.total_terms > 0 && Object.keys(r.enrichments).length > 0,
    ],
    [
      'find_homologs',
      { protein_id: 'HBA1', target_species: ['10090'], species: '9606' },
      (r) => r.total_homologs > 0 && r.homologs_by_species['10090'],
    ],
  ],
  uniprot: [
    [
      'get_protein_info',
      { accession: 'P69905' },
      (r, a) => r.primaryAccession === a.accession,
    ],
    [
      'get_protein_sequence',
      { accession: 'P69905' },
      (r) => r.startsWith('>sp|P69905|'),
    ],
    [
      'get_protein_features',
      { accession: 'P69905' },
      (r, a) => r.accession === a.accession && r.features.length > 0,
    ],
    ['get_protein_homologs', { accession: 'P69905', size: 2 }, search],
    ['get_protein_orthologs', { accession: 'P69905', size: 2 }, search],
    [
      'get_phylogenetic_info',
      { accession: 'P69905' },
      (r, a) => r.accession === a.accession && r.taxonomicLineage.length > 0,
    ],
    [
      'get_protein_structure',
      { accession: 'P69905' },
      (r, a) => r.accession === a.accession && r.pdbReferences.length > 0,
    ],
    [
      'get_protein_domains_detailed',
      { accession: 'P69905' },
      (r, a) => r.accession === a.accession && r.domains.length > 0,
    ],
    [
      'get_protein_variants',
      { accession: 'P69905' },
      (r, a) => r.accession === a.accession && r.naturalVariants.length > 0,
    ],
    [
      'analyze_sequence_composition',
      { accession: 'P69905' },
      (r, a) => r.accession === a.accession && r.sequenceLength === 142,
    ],
    [
      'get_protein_pathways',
      { accession: 'P69905' },
      (r, a) => r.accession === a.accession && r.reactomeReferences.length > 0,
    ],
    [
      'get_protein_interactions',
      { accession: 'P69905' },
      (r, a) => r.accession === a.accession && r.stringReferences.length > 0,
    ],
    [
      'get_external_references',
      { accession: 'P69905' },
      (r, a) => r.accession === a.accession && r.allReferences.length > 0,
    ],
    [
      'get_literature_references',
      { accession: 'P69905' },
      (r, a) => r.accession === a.accession && r.references.length > 0,
    ],
    [
      'get_annotation_confidence',
      { accession: 'P69905' },
      (r, a) => r.annotationScore > 0 && r.accession === a.accession,
    ],
    [
      'validate_accession',
      { accession: 'P69905' },
      (r, a) => r.isValid && r.exists && r.primaryAccession === a.accession,
    ],
    [
      'get_taxonomy_info',
      { accession: 'P69905' },
      (r) => r.taxonomyId === 9606 && r.scientificName,
    ],
    ['search_proteins', { query: 'hemoglobin', size: 2 }, search],
    [
      'compare_proteins',
      { accessions: ['P69905', 'P68871'] },
      (r) =>
        r.comparison.length === 2 && r.comparison.every((x) => x.accession),
    ],
    ['search_by_function', { goTerm: 'GO:0015671', size: 2 }, search],
    ['search_by_localization', { localization: 'Nucleus', size: 2 }, search],
    [
      'batch_protein_lookup',
      { accessions: ['P69905', 'P68871'] },
      (r) => batch(r.batchResults),
    ],
    [
      'advanced_search',
      { query: 'hemoglobin', minLength: 100, maxLength: 160, size: 2 },
      (r) =>
        r.results.length === 2 &&
        r.results.every(
          (x) => x.sequence.length >= 100 && x.sequence.length <= 160,
        ),
    ],
    [
      'search_by_taxonomy',
      { taxonomyId: 9606, size: 2 },
      (r) =>
        r.results.length === 2 &&
        r.results.every((x) => x.organism.taxonId === 9606),
    ],
    [
      'export_protein_data',
      { accession: 'P69905', format: 'gff' },
      (r, a) => r.startsWith('##gff-version 3') && r.includes(a.accession),
    ],
  ],
};
