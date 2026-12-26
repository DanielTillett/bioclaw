<p align="center">
  <img src="assets/bioclaw-logo.png" alt="BioClaw" width="400">
</p>

<p align="center">
  A biomedical AI assistant with 41 MCP-powered research tools, 189 specialized domain skills, and 11 executable analytics scripts (47K lines Python) running securely in containers. Built on <a href="https://github.com/qwibitai/nanoclaw">NanoClaw</a>.
</p>

BioClaw bundles 41 [OpenPharma](https://github.com/openpharma-org) MCP servers directly into the container image — no cloning repos, no configuring paths. One image, zero setup.

## What's Included

**41 MCP servers** from [OpenPharma](https://github.com/openpharma-org):

| Category | Servers |
|----------|---------|
| **Drug & Regulatory** | [FDA](https://github.com/DanielTillett/fda-mcp), [EMA](https://github.com/DanielTillett/ema-mcp), [DrugBank](https://github.com/DanielTillett/drugbank-mcp-server), [ChEMBL](https://github.com/DanielTillett/chembl-mcp), [PubChem](https://github.com/DanielTillett/pubchem-mcp), [OpenTargets](https://github.com/DanielTillett/opentargets-mcp), [ClinicalTrials.gov](https://github.com/DanielTillett/ct-gov-mcp) |
| **Literature** | [PubMed](https://github.com/DanielTillett/pubmed-mcp), [bioRxiv](https://github.com/DanielTillett/biorxiv-mcp), [OpenAlex](https://github.com/DanielTillett/openalex-mcp-server), [NLM](https://github.com/DanielTillett/nlm-codes-mcp) |
| **Genomics & Variants** | [ClinVar](https://github.com/DanielTillett/clinvar-mcp-server), [COSMIC](https://github.com/DanielTillett/cosmic-mcp-server), [GWAS Catalog](https://github.com/DanielTillett/gwas-mcp-server), [gnomAD](https://github.com/DanielTillett/gnomad-mcp-server), [Ensembl](https://github.com/DanielTillett/ensembl-mcp-server), [GTEx](https://github.com/DanielTillett/gtex-mcp-server), [GEO](https://github.com/DanielTillett/geo-mcp-server), [JASPAR](https://github.com/DanielTillett/jaspar-mcp-server) |
| **Proteomics & Structure** | [UniProt](https://github.com/DanielTillett/uniprot-mcp-server), [AlphaFold](https://github.com/DanielTillett/alphafold-mcp-server), [PDB](https://github.com/DanielTillett/pdb-mcp-server), [STRING-db](https://github.com/DanielTillett/stringdb-mcp-server), [BindingDB](https://github.com/DanielTillett/bindingdb-mcp-server) |
| **NCBI** | [NCBI](https://github.com/DanielTillett/ncbi-mcp-server) (Gene, Protein, Nucleotide, OMIM) |
| **Financials** | [Financials](https://github.com/DanielTillett/financials-mcp) (Yahoo Finance, FRED economic data) |
| **SEC Filings** | [SEC EDGAR](https://github.com/DanielTillett/sec-mcp) (10-K, 10-Q, 8-K, XBRL) |
| **Patents** | [Patents](https://github.com/DanielTillett/patents-mcp) (USPTO patent search, applications) |
| **Pathways & Ontology** | [Reactome](https://github.com/DanielTillett/reactome-mcp-server), [KEGG](https://github.com/DanielTillett/kegg-mcp-server), [Gene Ontology](https://github.com/DanielTillett/geneontology-mcp-server), [HPO](https://github.com/DanielTillett/hpo-mcp-server), [Monarch](https://github.com/DanielTillett/monarch-mcp-server) |
| **Cancer & Dependencies** | [DepMap](https://github.com/DanielTillett/depmap-mcp-server), [cBioPortal](https://github.com/DanielTillett/cbioportal-mcp-server) |
| **Metabolomics** | [HMDB](https://github.com/DanielTillett/hmdb-mcp-server) |
| **Pharmacogenomics** | [ClinPGx](https://github.com/DanielTillett/clinpgx-mcp-server) |
| **Healthcare** | [Medicare](https://github.com/DanielTillett/medicare-mcp), [Medicaid](https://github.com/DanielTillett/medicaid-mcp-server), [CDC](https://github.com/DanielTillett/cdc-mcp), [EU Filings](https://github.com/DanielTillett/eu-filings-mcp-server) |

For Financials, clone the linked `financials-mcp` repository alongside BioClaw. With Node.js 26, run `npm ci && npm test` there. Set `FINANCIALS_MCP_SERVER_PATH` to the absolute checkout path in BioClaw’s `.env`. Set `FRED_API_KEY` for economic data. The market methods work without it. Rebuild the agent image for the new registration and sentiment library. Run `npm run test:financials` in BioClaw to test offline. Export the server path if you use a different checkout location.

For SEC Filings, clone `sec-mcp` alongside BioClaw and run `npm ci && npm test` there with Node.js 26. In BioClaw’s `.env`, set `SEC_MCP_SERVER_PATH` to the absolute checkout path and `SEC_USER_AGENT` to your organisation and contact email for EDGAR requests. Run `npm run test:sec` in BioClaw to check the connection with offline fixtures. See the [SEC access guidance](https://www.sec.gov/about/developer-resources) before making live requests.

For Patents, clone `patents-mcp` alongside BioClaw. Run `uv sync --locked && uv run --locked pytest` there with Python 3.15. Set `PATENTS_MCP_SERVER_PATH` to its absolute checkout path in BioClaw’s `.env` and rebuild the agent image. Run `npm run test:patents` here for offline integration checks. Public Search works without a key. Set `USPTO_API_KEY` for Open Data Portal access. Google Patents is optional and may incur BigQuery charges. Configure `PATENTS_GOOGLE_CLOUD_PROJECT` and provide Google application credentials inside the container before using it. Use `dry_run: true` to estimate scans. The default 10 GB cap blocked all seven queries in testing. See [Patents setup](https://github.com/DanielTillett/patents-mcp#setup).

For NCBI, clone the linked server alongside BioClaw. Run `npm ci && npm test` there with Node.js 26. Set `NCBI_MCP_SERVER_PATH` in BioClaw’s `.env` to the absolute checkout path. Optionally set `NCBI_EMAIL` for E-utilities requests. Run `npm run test:ncbi` in BioClaw to check the integration offline. The test uses the sibling checkout unless you export a different path. Rebuild the agent image to pick up the new tool registration.

For Healthcare, clone the four linked servers alongside BioClaw. With Node.js 26, run `npm ci && npm test` in each checkout and `npm run test:healthcare` in BioClaw. The tests use offline fixtures and the Medicare snapshots. Set `MEDICARE_MCP_SERVER_PATH`, `MEDICAID_MCP_SERVER_PATH`, `CDC_MCP_SERVER_PATH` and `EU_FILINGS_MCP_SERVER_PATH` in `.env` to the corresponding checkout directories. Keep the Medicare `data/asp` and `data/formulary` directories alongside `build`. Check the dates returned by each source before comparing figures.

For Pharmacogenomics, clone the linked ClinPGx server alongside BioClaw. With Node.js 26, run `npm ci && npm test` there and `npm run test:pharmacogenomics` in BioClaw. The tests run offline. Set `CLINPGX_MCP_SERVER_PATH` in `.env` to the server directory. Live queries use the [ClinPGx API](https://api.clinpgx.org/). Allele lookups also send the public gene symbol to [CPIC](https://api.cpicpgx.org/).

For Metabolomics, clone the linked HMDB server alongside BioClaw. With Node.js 26, run `npm ci && npm test` there and `npm run test:metabolomics` in BioClaw. Set `HMDB_MCP_SERVER_PATH` in `.env` to the server directory. The tests run offline. The optional recipe checks use NumPy and pandas. If HMDB asks for browser verification, the live lookup returns an error.

For Cancer & Dependencies, clone DepMap and cBioPortal alongside BioClaw. With Node.js 26, run `npm ci && npm test` in each server, then `npm run test:cancer` in BioClaw. The integration tests run offline. Set `DEPMAP_MCP_SERVER_PATH` and `CBIOPORTAL_MCP_SERVER_PATH` in `.env` for the agent. A DepMap verification page means the service is unavailable to that request.

For Pathways & Ontology, clone the five linked repositories alongside BioClaw. Use Node.js 26 and run `npm ci && npm test` in each server, then `npm run test:pathways` in BioClaw. The offline tests check MCP calls and guide examples. Configure the five server paths in `.env` for the agent. Check [KEGG access conditions](https://www.kegg.jp/kegg/rest/) before using the live service.

For Proteomics & Structure, clone the five servers alongside BioClaw. With Node.js 26, run `npm ci && npm test` in each server, then `npm run test:proteins` in BioClaw. The checks use offline fixtures. Use the corresponding `*_MCP_SERVER_PATH` variables for other layouts. AlphaFold reports source metadata only for confidence. PDB returns null for unavailable quality fields. BindingDB requires a UniProt accession for target queries.

For the Genomics & Variants suite, use Node.js 26 and clone the eight servers alongside BioClaw. Run `npm ci && npm test` in each, then `npm run test:genomics` in BioClaw. The checks use offline fixtures. For other layouts export the matching `*_MCP_SERVER_PATH` variables. COSMIC file downloads require your own account. Public lookups work without credentials.

For local Literature checks, clone the four linked servers alongside BioClaw and run `npm ci && npm test` in each with Node.js 26. Run `npm run test:literature` in BioClaw to check the built servers and skills offline. For other layouts export the matching server paths from `.env.example`.

## Agent Skills (157 domain + 32 tooling) + Recipes (110) + Scripts (47K lines)

The container agent has access to 157 specialized domain skills (including 11 with executable Python scripts), 14 superpowers workflow skills, 12 Apify scraping skills, 4 tool skills, 2 design pipeline skills, and 110 recipe/reference files:

| Domain | Skills |
|--------|--------|
| **Genomics & Variants** | variant-interpretation, variant-analysis, cancer-variant-interpreter, GWAS (SNP interpretation, fine-mapping, trait-to-gene, study explorer, drug discoverer), structural-variant-analysis, copy-number-analysis, rare-disease-diagnosis, comparative-genomics, regulatory-genomics, sequence-retrieval |
| **Transcriptomics** | rnaseq-deseq2, single-cell-analysis, spatial-transcriptomics, spatial-omics-analysis, ribo-seq-analysis, alternative-splicing, temporal-genomics, gene-enrichment |
| **Epigenomics** | atac-seq-analysis, chip-seq-analysis, chromatin-conformation, methylation-analysis, rna-modification-analysis, epigenomics |
| **Proteomics & Structure** | alphafold-structures, pdb-structures, protein-interactions, protein-structure-retrieval, stringdb-interactions, proteomics-analysis, antibody-engineering, protein-therapeutic-design, enzyme-engineering, biologic-quality |
| **Structure Prediction** | colabfold-predict, boltz-predict, chai-predict, protenix-predict, highfold-cyclic |
| **Protein Design** | rfdiffusion-design, rfdiffusion3-design, proteinmpnn-design, caliby-design, bindcraft-design, boltzgen-design, proteina-complexa-design, mosaic-hallucination, pepmlm-design |
| **Simulation & Dynamics** | molecular-dynamics, bioemu-ensemble |
| **Pathways & Annotation** | reactome-pathways, kegg-database, geneontology, hpo-phenotypes, uniprot-protein-data, ensembl-genomics, gtex-expression, gene-regulatory-networks |
| **Multi-Omics** | multi-omics-integration, multiomic-disease-characterization, metabolomics-analysis, toxicogenomics, systems-biology |
| **Drug Discovery** | drug-target-analyst, drug-target-validator, drug-repurposing-analyst, target-research, binder-discovery-specialist, medicinal-chemistry, formulation-science, network-pharmacologist, molecular-glue-discovery, neuroscience-drug-discovery, drug-research |
| **Commercialization & Financials** | pharma-market-access, pharma-launch-strategy, pharma-financial-analyst, pharma-deal-valuation, pharma-patent-analyst |
| **Executable Analytics** | company-pipeline-breakdown`*`, company-us-earnings`*`, company-swot-analysis`*`, drug-safety-intelligence`*`, drug-sales-forecasting`*`, indication-drug-pipeline-breakdown`*`, real-world-utilization`*`, regulatory-precedent-pathway`*`, target-landscape-analysis`*`, clinical-trial-landscape`*`, disease-burden-analysis`*` |
| **Pharmacology** | pharmacogenomics-specialist, clinical-pharmacology, drug-interaction-analyst, chemical-safety-toxicology, pharmacovigilance-specialist |
| **Precision Medicine** | biomarker-discovery, precision-medicine-stratifier, precision-oncology-advisor, immunotherapy-response-predictor, polygenic-risk-score |
| **Clinical** | clinical-trial-protocol-designer, clinical-trial-analyst, clinical-report-writer, clinical-decision-support, clinical-guidelines, prior-auth-reviewer |
| **Regulatory & Safety** | fda-consultant, iso-13485-consultant, mdr-745-consultant, capa-officer, qms-audit-expert, adverse-event-detection, gdpr-privacy-expert, risk-management-specialist, biologic-quality |
| **Population & Metagenomics** | phylogenetics, metagenomics-analyst, microbiome-analyst, genome-assembly, long-read-sequencing, immune-repertoire-analysis, flow-cytometry |
| **Immunology & Oncology** | immunology-analyst, infectious-disease-analyst, crispr-screen-analysis |
| **Healthcare IT** | fhir-developer, lab-data-standardization |
| **Research & Reasoning** | deep-research, literature-deep-research, systematic-literature-reviewer, hypothesis-generation, experimental-design, research-problem-selection, research-synthesis, research-grants, competitive-intelligence, statistical-modeling, scientific-writing, scientific-critical-thinking, scientific-visualization, peer-review, reproducibility-audit, exploratory-data-analysis, disease-research |
| **Thinking Frameworks** | first-principles, abductive-reasoning, adversarial-collaboration, socratic-inquiry, delphi-method, what-if-oracle, meta-cognition, red-team-science, systems-thinking |
| **Apify Scraping** | apify-ultimate-scraper, apify-actor-development, apify-actorization, apify-audience-analysis, apify-brand-reputation-monitoring, apify-competitor-intelligence, apify-content-analytics, apify-ecommerce, apify-influencer-discovery, apify-lead-generation, apify-market-research, apify-trend-analysis |
| **Superpowers (Dev Workflow)** | brainstorming, writing-plans, executing-plans, subagent-driven-development, dispatching-parallel-agents, test-driven-development, systematic-debugging, requesting-code-review, receiving-code-review, finishing-a-development-branch, using-git-worktrees, using-superpowers, verification-before-completion, writing-skills |
| **Tools** | agent-browser, pdf-reader, image-analysis, pipeline-engineering |

`*` = Executable Python scripts that call MCP servers directly. Run via CLI (e.g., `python3 scripts/get_company_pipeline_breakdown.py "Pfizer"`) or invoked by the agent in-container.

## Quick Start

```bash
git clone https://github.com/uh-joan/bioclaw.git
cd bioclaw
claude
```

Then run `/setup`. Claude Code handles dependencies, authentication, container setup and service configuration.

## Building the Container

```bash
# Build the MCP-bundled image (stages configured builds and compiles FDA)
./container/build-mcp-bundled.sh
```

Set in `.env`:
```bash
CONTAINER_IMAGE=nanoclaw-agent-mcp:latest
```

Both images build the [included FDA server](container/fda-mcp) from source. The bundled image also includes servers configured when you build it. See [Drug and Regulatory setup](docs/drug-regulatory.md) for the six external builds, the DrugBank data mount and local tests.

### Live MCP integration test

After building the bundled image with all 40 external servers, run `npm run test:live-mcp`. To test a particular local image, run `npm run test:live-mcp -- nanoclaw-agent-mcp:TAG`.

The test uses Docker and the real agent entrypoint. It checks registration, tool permissions and input schemas, then makes one read-only call per server and checks the returned data. It sends fixed public queries to external providers, which may count towards their rate limits. DrugBank uses a temporary synthetic database. The test uses no host credentials, Claude calls or messaging channels.

Run `npm run test:live-tools` for individual checks of all 189 advertised tools. The same optional image argument works for both commands. This longer test compares the tool list against its cases and checks each response separately. It samples one method per tool that offers several methods. Google Patents calls request dry runs and report missing Google Cloud configuration separately.

Run `npm run test:live-methods` to check 491 operations across 41 servers. This expands 31 tools into 333 named methods and retains 158 single-operation tools. It checks each tool and method against the running image. A missing method, duplicate case or invalid response fails the run.

The command takes the same optional image argument. It needs the DepMap, HMDB, SEC, Financials and EU Filings repositories alongside BioClaw for their test fixtures. Set `MCP_REPO_ROOT` to their parent directory if they are elsewhere.

The first container runs 92 checks with networking disabled. These cover synthetic DrugBank records, restricted providers, operations requiring credentials, fixed filing totals and unavailable ESG data. Each `SYNTHETIC` line gives the reason. Run `npm run test:live-tools` to check current provider access separately. The second container runs 399 checks without fixtures, including local calculations and public API calls. Some cases deliberately check an empty result. A successful run confirms the tested examples and does not establish live access to every service.

Exit code 0 means all probes passed. Code 2 means at least one probe was blocked by access or configuration and the others passed. Code 1 indicates a test failure. Code 124 indicates the 45-minute timeout expired before the run finished. An image missing a configured server fails the test.

### Dev Override

To iterate on a specific MCP server locally, set its path in `.env`:

```bash
# This overrides the bundled version (host mount takes priority)
# FDA is built into both images. Only set this to override it.
# FDA_MCP_SERVER_PATH=/path/to/my/fda-mcp
```

## Architecture

Built on [NanoClaw](https://github.com/qwibitai/nanoclaw) — a lightweight personal Claude assistant.

```
Channels --> SQLite --> Polling loop --> Container (Claude Agent SDK + 41 MCP servers) --> Response
```

Single Node.js process. Agents run in isolated Linux containers with all MCP servers available. The container entrypoint wires up bundled servers via symlinks, with host mounts taking priority for dev overrides.

Key additions over NanoClaw:
- `container/Dockerfile.mcp-bundled` — Dockerfile with all MCP servers baked in
- `container/build-mcp-bundled.sh` — Build script that stages and bundles MCP artifacts
- `container/skills/` — 189 skill sets with 110 recipe files + 11 executable script skills (97 Python scripts, 47K lines)

For the full NanoClaw architecture, see [docs/SPEC.md](docs/SPEC.md).

## Channels

Talk to your assistant from WhatsApp, Telegram, Discord, Slack, or Gmail. Add channels with skills:

```
/add-whatsapp
/add-telegram
/add-slack
/add-discord
/add-gmail
```

## Usage

```
@Nano search PubMed for recent CRISPR delivery papers and summarize the top 5
@Nano look up the drug interactions for pembrolizumab using DrugBank and ChEMBL
@Nano find ClinVar variants for BRCA1 classified as pathogenic
@Nano check FDA adverse events for ozempic in the last 6 months
@Nano get the protein structure for P53 from AlphaFold and describe the binding domains
@Nano every Monday at 8am, compile new bioRxiv preprints on single-cell RNA-seq
```

## Customizing

NanoClaw doesn't use configuration files. Tell Claude Code what you want:

- "Add a new MCP server for my internal API"
- "Change the trigger word to @Bio"
- "Store weekly literature summaries in the group folder"

Or run `/customize` for guided changes.

## Requirements

- macOS or Linux
- Node.js 26+
- [Claude Code](https://claude.ai/download)
- [Docker](https://docker.com/products/docker-desktop) (or [Apple Container](https://github.com/apple/container) on macOS)

## Upstream

BioClaw is a fork of [NanoClaw](https://github.com/qwibitai/nanoclaw). To pull upstream updates:

```
/update-nanoclaw
```

## License

MIT
