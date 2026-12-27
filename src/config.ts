import os from 'os';
import path from 'path';
import { readEnvFile } from './env.js';

const providers =
  'FDA CTGOV PUBMED DRUGBANK EMA OPENTARGETS CHEMBL NLM CDC PUBCHEM BIORXIV MEDICARE MEDICAID EU_FILINGS ENSEMBL UNIPROT STRINGDB REACTOME KEGG ALPHAFOLD PDB HPO GTEX GENEONTOLOGY DEPMAP GNOMAD CBIOPORTAL BINDINGDB GEO CLINPGX MONARCH JASPAR CLINVAR COSMIC GWAS HMDB OPENALEX NCBI FINANCIALS SEC PATENTS'.split(
    ' ',
  );
const file = readEnvFile([
  'ASSISTANT_NAME',
  'ASSISTANT_HAS_OWN_NUMBER',
  'CONTAINER_IMAGE',
  'DRUGBANK_DATA_PATH',
  ...providers.map((name) => name + '_MCP_SERVER_PATH'),
]);
function setting(key: string, fallback = '') {
  return process.env[key] || file[key] || fallback;
}
function positive(key: string, fallback: number) {
  const value = Number(process.env[key]);
  return Number.isSafeInteger(value) && value > 0 ? value : fallback;
}

export const ASSISTANT_NAME = setting('ASSISTANT_NAME', 'Andy');
export const ASSISTANT_HAS_OWN_NUMBER =
  setting('ASSISTANT_HAS_OWN_NUMBER') === 'true';
export const TRIGGER_PATTERN = new RegExp(
  '^@' + ASSISTANT_NAME.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '\\b',
  'i',
);
export const TIMEZONE =
  process.env.TZ || Intl.DateTimeFormat().resolvedOptions().timeZone;
export const POLL_INTERVAL = 2000;
export const SCHEDULER_POLL_INTERVAL = 60000;
export const IPC_POLL_INTERVAL = 1000;

const settingsDir = path.join(
  process.env.HOME || os.homedir(),
  '.config',
  'nanoclaw',
);
export const MOUNT_ALLOWLIST_PATH = path.join(
  settingsDir,
  'mount-allowlist.json',
);
export const SENDER_ALLOWLIST_PATH = path.join(
  settingsDir,
  'sender-allowlist.json',
);
export const STORE_DIR = path.resolve('store');
export const DATA_DIR = path.resolve('data');
export const GROUPS_DIR = path.resolve('groups');

export const CONTAINER_IMAGE = setting(
  'CONTAINER_IMAGE',
  'nanoclaw-agent:latest',
);
export const CONTAINER_TIMEOUT = positive('CONTAINER_TIMEOUT', 1800000);
export const CONTAINER_MAX_OUTPUT_SIZE = positive(
  'CONTAINER_MAX_OUTPUT_SIZE',
  10 * 1024 * 1024,
);
export const IDLE_TIMEOUT = positive('IDLE_TIMEOUT', 1800000);
export const MAX_CONCURRENT_CONTAINERS = Math.max(
  1,
  parseInt(process.env.MAX_CONCURRENT_CONTAINERS || '', 10) || 5,
);
export const DRUGBANK_DATA_PATH = setting('DRUGBANK_DATA_PATH');

export const {
  FDA_MCP_SERVER_PATH,
  CTGOV_MCP_SERVER_PATH,
  PUBMED_MCP_SERVER_PATH,
  DRUGBANK_MCP_SERVER_PATH,
  EMA_MCP_SERVER_PATH,
  OPENTARGETS_MCP_SERVER_PATH,
  CHEMBL_MCP_SERVER_PATH,
  NLM_MCP_SERVER_PATH,
  CDC_MCP_SERVER_PATH,
  PUBCHEM_MCP_SERVER_PATH,
  BIORXIV_MCP_SERVER_PATH,
  MEDICARE_MCP_SERVER_PATH,
  MEDICAID_MCP_SERVER_PATH,
  EU_FILINGS_MCP_SERVER_PATH,
  ENSEMBL_MCP_SERVER_PATH,
  UNIPROT_MCP_SERVER_PATH,
  STRINGDB_MCP_SERVER_PATH,
  REACTOME_MCP_SERVER_PATH,
  KEGG_MCP_SERVER_PATH,
  ALPHAFOLD_MCP_SERVER_PATH,
  PDB_MCP_SERVER_PATH,
  HPO_MCP_SERVER_PATH,
  GTEX_MCP_SERVER_PATH,
  GENEONTOLOGY_MCP_SERVER_PATH,
  DEPMAP_MCP_SERVER_PATH,
  GNOMAD_MCP_SERVER_PATH,
  CBIOPORTAL_MCP_SERVER_PATH,
  BINDINGDB_MCP_SERVER_PATH,
  GEO_MCP_SERVER_PATH,
  CLINPGX_MCP_SERVER_PATH,
  MONARCH_MCP_SERVER_PATH,
  JASPAR_MCP_SERVER_PATH,
  CLINVAR_MCP_SERVER_PATH,
  COSMIC_MCP_SERVER_PATH,
  GWAS_MCP_SERVER_PATH,
  HMDB_MCP_SERVER_PATH,
  OPENALEX_MCP_SERVER_PATH,
  NCBI_MCP_SERVER_PATH,
  FINANCIALS_MCP_SERVER_PATH,
  SEC_MCP_SERVER_PATH,
  PATENTS_MCP_SERVER_PATH,
} = Object.fromEntries(
  providers.map((name) => {
    const key = name + '_MCP_SERVER_PATH';
    return [key, setting(key)];
  }),
);
