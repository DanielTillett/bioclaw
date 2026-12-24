---
name: alphafold-structures
description: Retrieve AlphaFold database records, prediction metadata, coverage and source file links for UniProt accessions.
---

# AlphaFold Structure Specialist

> **ColabFold recipes**: See [colabfold-recipes.md](colabfold-recipes.md) for fallback prediction when proteins are missing from AlphaFold DB, cross-validation of DB entries, and variant-vs-wildtype comparison.

Predicted protein structure data via the AlphaFold Protein Structure Database API (EBI).

## Report-First Workflow

1. **Create report file immediately**: `[protein]_alphafold_structure_report.md` with all section headers
2. **Add placeholders**: Mark each section `[Analyzing...]`
3. **Populate progressively**: Update sections as data is gathered from MCP tools and analysis
4. **Never show raw tool output**: Synthesize findings into report sections
5. **Final verification**: Ensure no `[Analyzing...]` placeholders remain

## When NOT to Use This Skill

- Experimental (X-ray/cryo-EM) structure retrieval and analysis -> use `pdb-structures`
- Protein sequence, function, and annotation lookups -> use `uniprot-protein-data`
- Protein-protein interaction networks -> use `protein-interactions` or `stringdb-interactions`
- Protein therapeutic design and scaffold engineering -> use `protein-therapeutic-design`
- Variant effect interpretation on protein structure -> use `variant-interpretation`

## Available AlphaFold MCP tools

Prediction metadata includes the reported global score and a link to the source confidence file when available. The server does not calculate region scores or assess model quality.

- `get_structure` -- Get predicted structure for a UniProt accession
- `download_structure` -- Download structure in PDB or mmCIF format
- `check_availability` -- Check if AlphaFold has a prediction for a protein
- `get_prediction_metadata` -- Get metadata (version, date, source) for a prediction
- `batch_structure_info` -- Get structure info for multiple UniProt accessions
- `batch_download` -- Download structures for multiple accessions
- `compare_structures` -- Compare reported model metadata
- `get_coverage_info` -- Get residue coverage information for a prediction
- `export_for_pymol` -- Generate PyMOL visualization commands
- `export_for_chimerax` -- Generate ChimeraX visualization commands

### Key Parameters

| Parameter | Used With | Description |
|-----------|-----------|-------------|
| `uniprotId` | Most methods | UniProt accession (e.g., P04637, Q9Y6K9) |
| `uniprotIds` | Batch methods | Array of UniProt accessions |
| `format` | `download_structure`, `batch_download` | pdb or cif (default: pdb) |

### pLDDT Confidence Score Ranges

- **Very high (>90)**: High confidence, suitable for atomic-level analysis
- **Confident (70-90)**: Good backbone prediction
- **Low (50-70)**: Caution needed, may be disordered
- **Very low (<50)**: Likely disordered or uncertain

### Example Calls

```
# Get structure for TP53
mcp__alphafold__get_structure(uniprotId: "P04637")

# Retrieve the reported global score and confidence file link
mcp__alphafold__get_prediction_metadata(uniprotId: "P04637")

# Compare two prediction records
mcp__alphafold__compare_structures(uniprotIds: ["P04637", "P38398"])

# Export for PyMOL visualization
mcp__alphafold__export_for_pymol(uniprotId: "P04637")

# Batch analysis
mcp__alphafold__batch_structure_info(uniprotIds: ["P04637", "P38398", "Q9Y6K9"])
```

---

## Common Workflows

### Protein Structure Assessment

Use `get_structure` for the record and `get_prediction_metadata` for reported confidence metadata.

### Multi-Protein Comparison

Compare model metadata across records.

1. `batch_structure_info` -- get info for all proteins
2. `compare_structures` -- compare metadata

### Structure Visualization Prep

Prepare structures for molecular viewers:

1. `download_structure` -- get PDB/mmCIF file
2. `export_for_pymol` or `export_for_chimerax` -- generate visualization scripts

---

## Cross-Reference with Other Skills

- Use UniProt tools to get UniProt accessions for gene names
- Use PDB tools for experimental (X-ray/cryo-EM) structures
- Use STRING tools for protein interaction context
- Use Ensembl tools for gene/transcript mapping
- Use `mcp__reactome__search_pathways` for pathway context of the protein

## Fallback: ColabFold for Missing Proteins

If a protein is **not available** in the AlphaFold Database (e.g., novel sequences, engineered variants, non-model organisms), use the `colabfold-predict` skill to run a de novo prediction:

1. `check_availability` — confirm protein is not in AlphaFold DB
2. Get the protein sequence from UniProt or the user
3. Hand off to `colabfold-predict` skill for structure prediction
4. ColabFold outputs PDB + pLDDT scores in the same format as AlphaFold DB

This is also the right path for **mutant structures** (point mutations not in the database) and **protein complexes** (AlphaFold DB only has monomers).

## Completeness Checklist

- [ ] Report file created with all section headers and placeholders populated
- [ ] UniProt accession confirmed for the target protein
- [ ] AlphaFold structure availability checked
- [ ] Per-residue pLDDT confidence scores retrieved and interpreted
- [ ] Confidence regions analyzed (very high / confident / low / very low)
- [ ] Structure quality validated with overall assessment
- [ ] Disordered or low-confidence regions identified and noted
- [ ] Comparison with experimental PDB structures performed (if available)
- [ ] Visualization commands generated (PyMOL or ChimeraX) if requested
