# Connect MCP servers

Start with the included [FDA server](drug-regulatory.md). Add other servers as you need them. The [searchable directory](index.html) works offline after you download and open it in a browser.

## Add one server

For example, to add PubMed, run these commands from the BioClaw checkout. The first command creates a sibling directory. Skip it if you already have that checkout.

```sh
git clone https://github.com/DanielTillett/pubmed-mcp.git ../pubmed-mcp
(cd ../pubmed-mcp && npm ci && npm test)
(cd ../pubmed-mcp && pwd)
```

Copy the absolute directory path from the last command into BioClaw’s `.env`. For example, use `PUBMED_MCP_SERVER_PATH=/absolute/path/to/pubmed-mcp`. Point to the checkout, without `/build`. Restart the service to load the setting. See [troubleshooting](DEBUG_CHECKLIST.md) if the tool does not appear.

The standard image mounts configured builds at runtime. The bundled image uses its own copy unless you supply a host override. To test the bundled copy, leave the corresponding path unset at runtime.

## Build the bundled image

1. Prepare each external server that you want to include. Use the commands in the [checkout table](#checkout-paths). Keep the Medicare data directories beside its build.
2. Add each absolute checkout path to the project’s `.env`, using the names in [the configuration example](../.env.example). The build reads this file directly.
3. Run `./container/build-mcp-bundled.sh` from BioClaw. Check the list of staged and skipped servers. A successful build can omit servers with missing paths or builds.
4. Set `CONTAINER_IMAGE=nanoclaw-agent-mcp:latest` in `.env`. If you supplied a tag to the build script, use that tag in place of `latest`. Restart BioClaw.
5. Use the [integration checks](testing.md) for a complete image. A partial image will fail the full inventory check.

The bundled image contains code and selected data files. Keep credentials and licensed DrugBank data outside the image. Rebuild it after changing a bundled server. To return to the standard image, run `./container/build.sh`, set `CONTAINER_IMAGE=nanoclaw-agent:latest` and restart the service.

## Choose a suite

Each link opens the standalone repository. The test command runs from BioClaw and checks the whole suite. Install its dependencies and build each member first.

| Suite | Servers | Offline check |
| --- | --- | --- |
| Drug and regulatory | [FDA](https://github.com/DanielTillett/fda-mcp), [EMA](https://github.com/DanielTillett/ema-mcp), [DrugBank](https://github.com/DanielTillett/drugbank-mcp-server), [ChEMBL](https://github.com/DanielTillett/chembl-mcp), [PubChem](https://github.com/DanielTillett/pubchem-mcp), [Open Targets](https://github.com/DanielTillett/opentargets-mcp), [ClinicalTrials.gov](https://github.com/DanielTillett/ct-gov-mcp) | `npm run test:drug-regulatory` |
| Literature | [PubMed](https://github.com/DanielTillett/pubmed-mcp), [bioRxiv](https://github.com/DanielTillett/biorxiv-mcp), [OpenAlex](https://github.com/DanielTillett/openalex-mcp-server), [NLM Clinical Tables](https://github.com/DanielTillett/nlm-codes-mcp) | `npm run test:literature` |
| Genomics and variants | [ClinVar](https://github.com/DanielTillett/clinvar-mcp-server), [COSMIC](https://github.com/DanielTillett/cosmic-mcp-server), [GWAS Catalog](https://github.com/DanielTillett/gwas-mcp-server), [gnomAD](https://github.com/DanielTillett/gnomad-mcp-server), [Ensembl](https://github.com/DanielTillett/ensembl-mcp-server), [GTEx](https://github.com/DanielTillett/gtex-mcp-server), [GEO](https://github.com/DanielTillett/geo-mcp-server), [JASPAR](https://github.com/DanielTillett/jaspar-mcp-server) | `npm run test:genomics` |
| Proteins and structures | [UniProt](https://github.com/DanielTillett/uniprot-mcp-server), [AlphaFold](https://github.com/DanielTillett/alphafold-mcp-server), [Protein Data Bank](https://github.com/DanielTillett/pdb-mcp-server), [STRING](https://github.com/DanielTillett/stringdb-mcp-server), [BindingDB](https://github.com/DanielTillett/bindingdb-mcp-server) | `npm run test:proteins` |
| Pathways and networks | [Reactome](https://github.com/DanielTillett/reactome-mcp-server), [KEGG](https://github.com/DanielTillett/kegg-mcp-server), [Gene Ontology](https://github.com/DanielTillett/geneontology-mcp-server), [Human Phenotype Ontology](https://github.com/DanielTillett/hpo-mcp-server), [Monarch Initiative](https://github.com/DanielTillett/monarch-mcp-server) | `npm run test:pathways` |
| Cancer and dependencies | [DepMap](https://github.com/DanielTillett/depmap-mcp-server), [cBioPortal](https://github.com/DanielTillett/cbioportal-mcp-server) | `npm run test:cancer` |
| Metabolomics | [HMDB](https://github.com/DanielTillett/hmdb-mcp-server) | `npm run test:metabolomics` |
| Pharmacogenomics | [ClinPGx](https://github.com/DanielTillett/clinpgx-mcp-server) | `npm run test:pharmacogenomics` |
| Healthcare | [Medicare](https://github.com/DanielTillett/medicare-mcp), [Medicaid](https://github.com/DanielTillett/medicaid-mcp-server), [CDC](https://github.com/DanielTillett/cdc-mcp), [EU Filings](https://github.com/DanielTillett/eu-filings-mcp-server) | `npm run test:healthcare` |
| NCBI | [NCBI](https://github.com/DanielTillett/ncbi-mcp-server) | `npm run test:ncbi` |
| Financials | [Financials](https://github.com/DanielTillett/financials-mcp) | `npm run test:financials` |
| SEC filings | [SEC EDGAR](https://github.com/DanielTillett/sec-mcp) | `npm run test:sec` |
| Patents | [Patents](https://github.com/DanielTillett/patents-mcp) | `npm run test:patents` |

## Checkout paths

Use Node.js 26 or later for the JavaScript and TypeScript checkouts. The Patents server uses Python 3.15 and uv. Commands in this table run inside each server checkout. Where the command includes `npm test`, the server’s test script also builds its code.

| Checkout | BioClaw setting | Preparation |
| --- | --- | --- |
| [alphafold-mcp-server](https://github.com/DanielTillett/alphafold-mcp-server) | `ALPHAFOLD_MCP_SERVER_PATH` | `npm ci && npm test` |
| [bindingdb-mcp-server](https://github.com/DanielTillett/bindingdb-mcp-server) | `BINDINGDB_MCP_SERVER_PATH` | `npm ci && npm test` |
| [biorxiv-mcp](https://github.com/DanielTillett/biorxiv-mcp) | `BIORXIV_MCP_SERVER_PATH` | `npm ci && npm test` |
| [cbioportal-mcp-server](https://github.com/DanielTillett/cbioportal-mcp-server) | `CBIOPORTAL_MCP_SERVER_PATH` | `npm ci && npm test` |
| [cdc-mcp](https://github.com/DanielTillett/cdc-mcp) | `CDC_MCP_SERVER_PATH` | `npm ci && npm test` |
| [chembl-mcp](https://github.com/DanielTillett/chembl-mcp) | `CHEMBL_MCP_SERVER_PATH` | `npm ci && npm run build` |
| [clinpgx-mcp-server](https://github.com/DanielTillett/clinpgx-mcp-server) | `CLINPGX_MCP_SERVER_PATH` | `npm ci && npm test` |
| [clinvar-mcp-server](https://github.com/DanielTillett/clinvar-mcp-server) | `CLINVAR_MCP_SERVER_PATH` | `npm ci && npm test` |
| [cosmic-mcp-server](https://github.com/DanielTillett/cosmic-mcp-server) | `COSMIC_MCP_SERVER_PATH` | `npm ci && npm test` |
| [ct-gov-mcp](https://github.com/DanielTillett/ct-gov-mcp) | `CTGOV_MCP_SERVER_PATH` | `npm ci && npm run build` |
| [depmap-mcp-server](https://github.com/DanielTillett/depmap-mcp-server) | `DEPMAP_MCP_SERVER_PATH` | `npm ci && npm test` |
| [drugbank-mcp-server](https://github.com/DanielTillett/drugbank-mcp-server) | `DRUGBANK_MCP_SERVER_PATH` | `npm ci && npm run build:code` |
| [ema-mcp](https://github.com/DanielTillett/ema-mcp) | `EMA_MCP_SERVER_PATH` | `npm ci && npm test` |
| [ensembl-mcp-server](https://github.com/DanielTillett/ensembl-mcp-server) | `ENSEMBL_MCP_SERVER_PATH` | `npm ci && npm test` |
| [eu-filings-mcp-server](https://github.com/DanielTillett/eu-filings-mcp-server) | `EU_FILINGS_MCP_SERVER_PATH` | `npm ci && npm test` |
| [fda-mcp](https://github.com/DanielTillett/fda-mcp) | `FDA_MCP_SERVER_PATH` | Included in both images |
| [financials-mcp](https://github.com/DanielTillett/financials-mcp) | `FINANCIALS_MCP_SERVER_PATH` | `npm ci && npm test` |
| [geneontology-mcp-server](https://github.com/DanielTillett/geneontology-mcp-server) | `GENEONTOLOGY_MCP_SERVER_PATH` | `npm ci && npm test` |
| [geo-mcp-server](https://github.com/DanielTillett/geo-mcp-server) | `GEO_MCP_SERVER_PATH` | `npm ci && npm test` |
| [gnomad-mcp-server](https://github.com/DanielTillett/gnomad-mcp-server) | `GNOMAD_MCP_SERVER_PATH` | `npm ci && npm test` |
| [gtex-mcp-server](https://github.com/DanielTillett/gtex-mcp-server) | `GTEX_MCP_SERVER_PATH` | `npm ci && npm test` |
| [gwas-mcp-server](https://github.com/DanielTillett/gwas-mcp-server) | `GWAS_MCP_SERVER_PATH` | `npm ci && npm test` |
| [hmdb-mcp-server](https://github.com/DanielTillett/hmdb-mcp-server) | `HMDB_MCP_SERVER_PATH` | `npm ci && npm test` |
| [hpo-mcp-server](https://github.com/DanielTillett/hpo-mcp-server) | `HPO_MCP_SERVER_PATH` | `npm ci && npm test` |
| [jaspar-mcp-server](https://github.com/DanielTillett/jaspar-mcp-server) | `JASPAR_MCP_SERVER_PATH` | `npm ci && npm test` |
| [kegg-mcp-server](https://github.com/DanielTillett/kegg-mcp-server) | `KEGG_MCP_SERVER_PATH` | `npm ci && npm test` |
| [medicaid-mcp-server](https://github.com/DanielTillett/medicaid-mcp-server) | `MEDICAID_MCP_SERVER_PATH` | `npm ci && npm test` |
| [medicare-mcp](https://github.com/DanielTillett/medicare-mcp) | `MEDICARE_MCP_SERVER_PATH` | `npm ci && npm test` |
| [monarch-mcp-server](https://github.com/DanielTillett/monarch-mcp-server) | `MONARCH_MCP_SERVER_PATH` | `npm ci && npm test` |
| [ncbi-mcp-server](https://github.com/DanielTillett/ncbi-mcp-server) | `NCBI_MCP_SERVER_PATH` | `npm ci && npm test` |
| [nlm-codes-mcp](https://github.com/DanielTillett/nlm-codes-mcp) | `NLM_MCP_SERVER_PATH` | `npm ci && npm test` |
| [openalex-mcp-server](https://github.com/DanielTillett/openalex-mcp-server) | `OPENALEX_MCP_SERVER_PATH` | `npm ci && npm test` |
| [opentargets-mcp](https://github.com/DanielTillett/opentargets-mcp) | `OPENTARGETS_MCP_SERVER_PATH` | `npm ci && npm run build` |
| [patents-mcp](https://github.com/DanielTillett/patents-mcp) | `PATENTS_MCP_SERVER_PATH` | `uv sync --locked && uv run --locked pytest` |
| [pdb-mcp-server](https://github.com/DanielTillett/pdb-mcp-server) | `PDB_MCP_SERVER_PATH` | `npm ci && npm test` |
| [pubchem-mcp](https://github.com/DanielTillett/pubchem-mcp) | `PUBCHEM_MCP_SERVER_PATH` | `npm ci && npm test` |
| [pubmed-mcp](https://github.com/DanielTillett/pubmed-mcp) | `PUBMED_MCP_SERVER_PATH` | `npm ci && npm test` |
| [reactome-mcp-server](https://github.com/DanielTillett/reactome-mcp-server) | `REACTOME_MCP_SERVER_PATH` | `npm ci && npm test` |
| [sec-mcp](https://github.com/DanielTillett/sec-mcp) | `SEC_MCP_SERVER_PATH` | `npm ci && npm test` |
| [stringdb-mcp-server](https://github.com/DanielTillett/stringdb-mcp-server) | `STRINGDB_MCP_SERVER_PATH` | `npm ci && npm test` |
| [uniprot-mcp-server](https://github.com/DanielTillett/uniprot-mcp-server) | `UNIPROT_MCP_SERVER_PATH` | `npm ci && npm test` |

## Access and data

| Service | What to check |
| --- | --- |
| DrugBank | [Prepare the local database](drug-regulatory.md). The image contains no licensed records. |
| NCBI, ClinVar and GEO | Use `NCBI_EMAIL` for an optional E-utilities contact. |
| OpenAlex | Set `OPENALEX_API_KEY` or `OPENALEX_MAILTO` as needed. |
| COSMIC | Public searches work without credentials. Downloads require `COSMIC_EMAIL` and `COSMIC_PASSWORD`. |
| ClinPGx | Allele queries also send the gene symbol to CPIC. |
| KEGG | Review the [KEGG access conditions](https://www.kegg.jp/kegg/rest/) before running live requests. |
| Medicare | Keep `data/asp` and `data/formulary` beside `build`. Check reporting periods before comparing snapshots. |
| EU Filings | ESEF filing lists allow two retries within 55 seconds. The standalone server needs `UK_COMPANIES_HOUSE_API_KEY` for UK calls. |
| Financials | Supply `FRED_API_KEY` for authenticated FRED requests. |
| SEC | Set `SEC_USER_AGENT` to your organisation and a monitored email address. |
| Patents | Public Search needs no key. Set `USPTO_API_KEY` for the Open Data Portal. Google BigQuery can incur charges. See [provider settings](https://github.com/DanielTillett/patents-mcp#provider-settings) before you set `PATENTS_GOOGLE_CLOUD_PROJECT`, `PATENTS_GOOGLE_APPLICATION_CREDENTIALS` or `PATENTS_BIGQUERY_MAX_BYTES_BILLED`. |

A host credential file is available to a container only if you arrange access. A path setting alone does not copy it. Keep credentials out of Git and use public search terms for the first check.
