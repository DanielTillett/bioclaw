// Run via test-live-mcp.sh in an isolated bundled image.
import { methods } from './live-method-cases.mjs';
import { extra } from './live-tool-cases.mjs';
import { setTimeout as pause } from 'node:timers/promises';
import { registerHooks } from 'node:module';
import { readFileSync, writeFileSync } from 'node:fs';

const phase = process.env.MCP_METHOD_PHASE;
const offline = phase === 'offline';

if (import.meta.main) {
  const { DatabaseSync } = await import('node:sqlite');
  const db = new DatabaseSync('/opt/drugbank-data/drugbank.db');
  if (phase) db.exec(readFileSync('/tmp/check/live-drugbank.sql', 'utf8'));
  else
    db.exec(`CREATE TABLE drugs (
    drugbank_id TEXT PRIMARY KEY, name TEXT, drug_interactions TEXT, products TEXT, pathways TEXT
  );
  INSERT INTO drugs VALUES ('DB00001','BioClaw Synthetic Fixture','[]','[]','[]');`);
  db.close();
} else if (process.argv[1] === '/tmp/dist/index.js') {
  // Capture the runner's actual command lines, environment and permissions.
  // Only the model call is replaced. Servers and MCP transports are real.
  registerHooks({
    resolve(name, context, next) {
      if (name === '@anthropic-ai/claude-agent-sdk')
        return { shortCircuit: true, url: import.meta.url };
      return next(name, context);
    },
  });
}

const probes = {
  alphafold: [
    'get_prediction_metadata',
    { uniprotId: 'P69905' },
    (r) => r.uniprotAccession === 'P69905',
  ],
  bindingdb: [
    'bindingdb_data',
    { method: 'get_ligands_by_target', uniprot_id: 'P00176' },
    (r) => r.affinities[0].monomerid,
  ],
  biorxiv: [
    'biorxiv_info',
    { method: 'get_content_statistics', server: 'biorxiv', interval: 'm' },
    (r) => r.statistics[0].month,
  ],
  cbioportal: [
    'cbioportal_data',
    { method: 'list_studies', pageSize: 2 },
    (r) => r.studies.length === 2 && r.studies[0].studyId,
  ],
  cdc: [
    'cdc_health_data',
    { method: 'get_places_data', limit: 1 },
    (r) => r.data.length === 1 && r.data[0].year,
  ],
  chembl: [
    'chembl_info',
    { method: 'compound_search', query: 'aspirin', limit: 1 },
    (r) => r.molecules[0].molecule_chembl_id,
  ],
  clinpgx: [
    'clinpgx_data',
    { method: 'get_gene', gene: 'CYP2D6' },
    (r) => r.results[0].symbol === 'CYP2D6',
  ],
  clinvar: [
    'clinvar_data',
    { method: 'search_by_condition', condition: 'hemochromatosis', retmax: 1 },
    (r) => r.ids.length === 1 && r.ids[0],
  ],
  cosmic: [
    'cosmic_data',
    { method: 'search_by_gene', gene: 'BRAF', limit: 1 },
    (r) => r.mutations[0].gene === 'BRAF',
  ],
  ctgov: [
    'ct_gov_studies',
    { method: 'get', nctId: 'NCT04280705' },
    (r) => r.includes('NCT04280705'),
  ],
  depmap: ['depmap_data', { method: 'list_datasets' }, (r) => r.datasets[0].id],
  drugbank: [
    'drugbank_info',
    { method: 'get_drug_details', drugbank_id: 'DB00001' },
    (r) => r.drug.name === 'BioClaw Synthetic Fixture',
  ],
  ema: [
    'ema_info',
    { method: 'search_medicines', active_substance: 'metformin', limit: 1 },
    (r) => r.results[0].name_of_medicine,
  ],
  ensembl: [
    'lookup_gene',
    { gene_id: 'ENSG00000139618' },
    (r) => r.id === 'ENSG00000139618',
  ],
  eu_filings: [
    'eu-filings',
    { method: 'search_companies', query: 'Siemens', limit: 1 },
    (r) => r.companies[0].lei,
  ],
  fda: [
    'get_approval_history',
    { drug_name: 'aspirin', limit: 1 },
    (r) => r.success && r.data.applications[0].application_number,
  ],
  financials: [
    'financial-intelligence',
    { method: 'stock_pricing', symbol: 'AAPL' },
    (r) => r.symbol === 'AAPL' && r.price > 0,
  ],
  geneontology: [
    'get_go_term',
    { id: 'GO:0008150' },
    (r) => r.id === 'GO:0008150' && r.name,
  ],
  geo: [
    'geo_data',
    { method: 'get_series_info', accession: 'GSE100' },
    (r) => r.results[0].accession === 'GSE100',
  ],
  gnomad: [
    'gnomad_data',
    { method: 'get_gene_constraint', gene: 'HBB' },
    (r) => r.symbol === 'HBB' && r.constraint,
  ],
  gtex: ['get_tissue_info', {}, (r) => r.includes('Adipose')],
  gwas: [
    'gwas_data',
    { method: 'get_variant', rs_id: 'rs7903146' },
    (r) => r.rsId === 'rs7903146',
  ],
  hmdb: [
    'hmdb_data',
    { method: 'get_metabolite', hmdb_id: 'HMDB0000122' },
    (r) => r.hmdb_id === 'HMDB0000122',
  ],
  hpo: [
    'get_hpo_term',
    { id: 'HP:0001250' },
    (r) => r.includes('HP:0001250') && r.includes('Seizure'),
  ],
  jaspar: [
    'jaspar_data',
    { method: 'search_matrices', tf_name: 'CTCF', limit: 1 },
    (r) => r.results[0].name === 'CTCF',
  ],
  kegg: [
    'list_organisms',
    { limit: 2 },
    (r) => r.returned_count === 2 && r.organisms.T01001.startsWith('hsa\t'),
  ],
  medicaid: [
    'medicaid_info',
    { method: 'get_enrollment_trends', state: 'WA', limit: 1 },
    (r) => r.data[0].state === 'WA',
  ],
  medicare: [
    'medicare_info',
    { method: 'search_hospitals', size: 1 },
    (r) => r.hospitals[0].ccn,
  ],
  monarch: [
    'monarch_data',
    { method: 'get_entity', id: 'MONDO:0005148' },
    (r) => r.id === 'MONDO:0005148',
  ],
  ncbi: [
    'ncbi_data',
    { method: 'get_gene', gene_id: '3043' },
    (r) => r.name === 'HBB',
  ],
  nlm: [
    'nlm_ct_codes',
    { method: 'icd-10-cm', terms: 'migraine', maxList: 1 },
    (r) => r.results[0].code.startsWith('G43'),
  ],
  openalex: [
    'openalex_data',
    { method: 'get_work', id: 'W2741809807' },
    (r) => r.id.endsWith('/W2741809807') && r.title,
  ],
  opentargets: [
    'opentargets_info',
    { method: 'search_diseases', query: 'migraine', size: 1 },
    (r) => r.data.search.hits[0].id,
  ],
  patents: [
    'uspto_patents',
    { method: 'ppubs_search_patents', query: '("6103599").pn.', limit: 1 },
    (r) =>
      String(r.patents[0].publicationReferenceDocumentNumber) === '6103599',
  ],
  pdb: [
    'get_structure_quality',
    { pdb_id: '4HHB' },
    (r) => r.pdb_id.toUpperCase() === '4HHB' && r.resolution > 0,
  ],
  pubchem: [
    'pubchem',
    { method: 'get_compound_info', cid: 2244 },
    (r) => r.PC_Compounds[0].id.id.cid === 2244,
  ],
  pubmed: [
    'pubmed_articles',
    { method: 'get_article_metadata', pmid: '31452104' },
    (r) => r.pmid === '31452104' && r.title,
  ],
  reactome: [
    'get_pathway_details',
    { id: 'R-HSA-109581' },
    (r) => r.basicInfo.displayName === 'Apoptosis',
  ],
  sec: [
    'sec-edgar',
    { method: 'get_company_cik', ticker: 'AAPL' },
    (r) => r.cik === '0000320193',
  ],
  stringdb: [
    'search_proteins',
    { query: 'HBA1', species: '9606', limit: 1 },
    (r) => r.proteins[0].string_id,
  ],
  uniprot: [
    'search_by_gene',
    { gene: 'HBA1', organism: 'Homo sapiens', size: 1 },
    (r) => r.results[0].primaryAccession,
  ],
};

const all = !!phase || process.env.CHECK_ALL_TOOLS === '1';

function operation([name, args]) {
  return args.method ? `${name}.${args.method}` : name;
}

function fixture(server, [name, args]) {
  const method = args.method;
  switch (server) {
    case 'depmap':
    case 'hmdb':
    case 'sec':
    case 'drugbank':
      return true;
    case 'patents':
      return name.startsWith('google_') || !method.startsWith('ppubs_');
    case 'cosmic':
      return method === 'get_file_download_url';
    case 'financials':
      return (
        method === 'stock_esg' ||
        method === 'economic_indicators' ||
        (method.startsWith('fred_') && method !== 'fred_series_search')
      );
    case 'eu_filings':
      return (
        method.includes('_uk_') ||
        [
          'get_filing_facts',
          'get_dimensional_facts',
          'build_fact_table',
          'search_facts_by_value',
          'time_series_analysis',
        ].includes(method)
      );
    default:
      return false;
  }
}

function fixtureReason(server, method) {
  if (server === 'drugbank') return 'synthetic SQLite only';
  if (server === 'depmap') return 'portal verification';
  if (server === 'hmdb' || server === 'sec')
    return 'provider access restricted';
  if (server === 'eu_filings' && !method.includes('_uk_'))
    return 'fixed filing and known totals';
  if (method === 'stock_esg') return 'ESG data unavailable';
  return 'credentials excluded';
}

function fixtureConfig(server, config) {
  const env = { ...config.env };
  const dir = '/tmp/check/mcp-fixtures';
  const args = [...config.args];
  if (server === 'patents') {
    env.PYTHONPATH = `${dir}:${env.PYTHONPATH ?? ''}`;
    env.GOOGLE_CLOUD_PROJECT = 'synthetic';
    env.USPTO_API_KEY = 'fixture-only';
  } else if (server !== 'drugbank') {
    const suffix = ['cosmic', 'hmdb', 'depmap'].includes(server)
      ? 'mjs'
      : 'cjs';
    const imports = ['--import', `${dir}/${server}.${suffix}`];
    if (server === 'eu_filings') {
      env.UK_COMPANIES_HOUSE_API_KEY = 'fixture-only';
      imports.push('--import', `${dir}/uk.cjs`);
    }
    if (server === 'cosmic') {
      env.COSMIC_EMAIL = 'test@example.invalid';
      env.COSMIC_PASSWORD = 'fixture-only';
    }
    if (server === 'financials') env.FRED_API_KEY = 'fixture-only';
    if (server === 'sec') env.SEC_USER_AGENT = 'fixture-only';
    args.unshift(...imports);
  }
  return { ...config, env, args };
}

function matches(data, path, args) {
  if (data?.found === false || data?.data?.success === false) return false;
  if (path === 'text') {
    if (typeof data !== 'string') return false;
    if (args.method === 'get') return data.includes(args.nctId);
    if (args.method === 'suggest')
      return data.toLowerCase().includes(args.input);
    return data.includes('Clinical Trials Search') && /NCT\d{8}/.test(data);
  }
  if (typeof path === 'function') return path(data, args);
  const list = path.endsWith('[]');
  const key = list ? path.slice(0, -2) : path;
  const field = key ? key.split('.').reduce((v, k) => v?.[k], data) : data;
  if (list) return Array.isArray(field) && field.length > 0;
  if (field && typeof field === 'object') return Object.keys(field).length > 0;
  return Boolean(field);
}

function cases(server) {
  const tests = [probes[server], ...(all ? (extra[server] ?? []) : [])];
  if (!phase) return tests;
  return tests.flatMap(([name, args, accept]) => {
    if (!args.method) {
      if (server === 'patents' && name.startsWith('google_'))
        return [
          [name, args, (r) => accept(r, args) && r.estimated_bytes === 12345],
        ];
      return [[name, args, accept]];
    }
    return Object.entries(methods[server]).map(([method, [params, path]]) => [
      name,
      method === args.method && !offline ? args : { method, ...params },
      (r, input) =>
        matches(r, path, input) &&
        (offline || method !== args.method || accept(r, input)),
    ]);
  });
}

function toolTimeout(server, method) {
  if (server === 'patents' && method?.startsWith('ppubs_')) {
    // PDF downloads use a separate endpoint without a Public Search session.
    return method === 'ppubs_download_patent_pdf' ? 120000 : 300000;
  }
  if (
    server === 'eu_filings' &&
    [
      'get_country_companies',
      'get_company_filings',
      'get_entity_details',
      'get_filing_validation',
    ].includes(method)
  )
    return 120000;
  if (['pubchem', 'ema', 'cdc', 'ensembl'].includes(server)) return 120000;
  if (server === 'eu_filings') return 75000;
  return 45000;
}

async function invoke(client, server, schema, [name, args, accept]) {
  if (
    !schema?.validate(args).valid ||
    Object.keys(args).some((k) => !Object.hasOwn(schema.properties, k))
  )
    throw Error('missing tool or invalid input');
  const result = await client.callTool({ name, arguments: args }, undefined, {
    timeout: toolTimeout(server, args.method),
  });
  const text = result.content.map((part) => part.text).join('\n');
  if (result.isError) {
    if (
      server === 'depmap' &&
      text.includes(
        'DepMap returned an HTML page instead of data. Portal verification',
      )
    )
      return 'verification page';
    if (server === 'hmdb' && text.includes('HMDB returned HTTP 403'))
      return 'HTTP 403';
    if (
      server === 'sec' &&
      text.includes(
        'SEC request failed (403) at https://www.sec.gov/files/company_tickers.json',
      )
    )
      return 'HTTP 403';
    if (
      server === 'patents' &&
      name.startsWith('google_') &&
      text.includes(
        'Configure GOOGLE_CLOUD_PROJECT and Google application credentials',
      )
    )
      return 'Google Cloud not configured';
    throw Error(text.slice(0, 180));
  }
  const data = /^\s*["[{]/.test(text) ? JSON.parse(text) : text;
  if (data?.error || data?.success === false || !accept(data, args))
    throw Error('unexpected response');
}

async function check(server, config, allowedTools, record) {
  const { Client } = await import('@modelcontextprotocol/sdk/client/index.js');
  const { StdioClientTransport } =
    await import('@modelcontextprotocol/sdk/client/stdio.js');
  const { AjvJsonSchemaValidator } =
    await import('@modelcontextprotocol/sdk/validation/ajv');
  if (!config) throw Error('missing from runner');
  if (!allowedTools.includes(`mcp__${server}__*`))
    throw Error('missing tool permission');
  if (offline && cases(server).some((test) => fixture(server, test)))
    config = fixtureConfig(server, config);
  const client = new Client({ name: 'bioclaw-integration', version: '1.0.0' });
  const transport = new StdioClientTransport({
    ...config,
    cwd: '/workspace/group',
    stderr: 'pipe',
  });
  transport.stderr.resume();
  try {
    await client.connect(transport, { timeout: 15000 });
    const schemas = new Map();
    const validator = new AjvJsonSchemaValidator();
    let cursor;
    do {
      const page = await client.listTools({ cursor }, { timeout: 15000 });
      for (const tool of page.tools) {
        const key = `mcp__${server}__${tool.name}`;
        if (schemas.has(tool.name) || !/^[\w-]{1,64}$/.test(key))
          throw Error(`duplicate or invalid tool ${key}`);
        schemas.set(tool.name, {
          validate: validator.getValidator(tool.inputSchema),
          properties: tool.inputSchema.properties ?? {},
        });
      }
      cursor = page.nextCursor;
    } while (cursor);
    const tests = cases(server);
    if (all) {
      const keys = tests.map(phase ? operation : ([name]) => name);
      const names = new Set(keys);
      if (names.size !== keys.length) throw Error('duplicate probes');
      for (const [name, schema] of schemas) {
        const values = phase && schema.properties.method?.enum;
        for (const key of values ? values.map((m) => `${name}.${m}`) : [name])
          if (!names.has(key)) throw Error(`no probe for ${key}`);
      }
    }
    for (const test of tests) {
      if (phase && fixture(server, test) !== offline) continue;
      const name = phase ? operation(test) : test[0];
      try {
        const reason = await invoke(client, server, schemas.get(test[0]), test);
        if (reason && offline) throw Error(reason);
        if (reason) {
          record(
            server === 'patents' ? 'UNCONFIGURED' : 'BLOCKED',
            server,
            name,
            reason,
          );
        } else {
          record(
            offline || server === 'drugbank' ? 'SYNTHETIC' : 'PASS',
            server,
            name,
            offline ? fixtureReason(server, test[1].method) : '',
          );
        }
      } catch (error) {
        record('FAIL', server, name, error.message);
      }
      if (!offline && tests.length > 1)
        await pause(server === 'pubchem' ? 2500 : 420);
    }
    return schemas.size;
  } finally {
    await client.close();
  }
}

// The runner calls query once. Exit before its message polling loop.
export async function* query({ options }) {
  yield { type: 'system', subtype: 'init', session_id: 'integration' };
  const pending = Object.keys(probes);
  const expected = options.allowedTools
    .filter((tool) => tool.startsWith('mcp__') && tool !== 'mcp__nanoclaw__*')
    .map((tool) => tool.split('__')[1]);
  for (const server of expected) {
    if (!Object.hasOwn(probes, server))
      throw Error(`missing probe for ${server}`);
  }
  const counts = {
    PASS: 0,
    SYNTHETIC: 0,
    BLOCKED: 0,
    UNCONFIGURED: 0,
    FAIL: 0,
  };
  let tools = 0;
  function record(status, server, name, detail) {
    counts[status]++;
    console.log(status, server, name, detail);
  }
  async function worker() {
    while (pending.length) {
      const server = pending.shift();
      try {
        const advertised = await check(
          server,
          options.mcpServers[server],
          options.allowedTools,
          record,
        );
        tools += advertised;
      } catch (error) {
        for (const test of cases(server))
          if (!phase || fixture(server, test) === offline)
            record(
              'FAIL',
              server,
              phase ? operation(test) : test[0],
              error.message,
            );
      }
    }
  }
  await Promise.all(Array.from({ length: 5 }, worker));
  const checked = Object.values(counts).reduce((sum, n) => sum + n, 0);
  const tests = Object.keys(probes).flatMap((server) =>
    cases(server).map((test) => ({ server, test })),
  );
  const expectedCount = phase
    ? tests.filter(({ server, test }) => fixture(server, test) === offline)
        .length
    : 189;
  const mismatch =
    all &&
    (tools !== 189 ||
      checked !== expectedCount ||
      (phase && tests.length !== 491));
  if (mismatch)
    console.error(
      `Expected 189 advertised tools and ${expectedCount} results for this run`,
    );
  console.log(
    `${counts.PASS} passed, ${counts.SYNTHETIC} synthetic, ${counts.BLOCKED} blocked, ${counts.UNCONFIGURED} unconfigured, ${counts.FAIL} failed, ${tools} tools`,
  );
  if (offline)
    console.log(
      'Synthetic checks use local fixtures. Provider access is not tested in this phase.',
    );
  writeFileSync('/tmp/check/complete', '');
  process.exit(
    counts.FAIL || mismatch ? 1 : counts.BLOCKED || counts.UNCONFIGURED ? 2 : 0,
  );
}
